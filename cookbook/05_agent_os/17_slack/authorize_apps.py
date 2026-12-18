"""
Let Another Slack App Talk to a Protected Bot
=============================================

Use two Slack apps in one workspace: a coordinator asks a protected reviewer for
reviews.

- The reviewer answers only the apps in allowed_apps, each as its service
  account, with that account's scopes. Any other app is not run.
- service_account=True checks every run through the reviewer against its own
  service account too, slack-<its Slack app ID, lowercase>, whoever asks.
- People still run as their own user in the user directory (authorize_senders).

Prerequisites: COORDINATOR_SLACK_TOKEN, COORDINATOR_SLACK_SIGNING_SECRET, COORDINATOR_SLACK_APP_ID, REVIEWER_SLACK_TOKEN, REVIEWER_SLACK_SIGNING_SECRET, REVIEWER_SLACK_USER_ID, OPENAI_API_KEY
COORDINATOR_SLACK_APP_ID is the coordinator's app ID (A...; its app settings page); REVIEWER_SLACK_USER_ID is the reviewer bot user's Slack member ID (U...; its profile > Copy member ID)
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/authorize_apps.py
Try in Slack: run the two requests printed at startup, then ask the coordinator for a review. Revoke either account with DELETE /service-accounts/<id> to see the reviewer refuse.
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history (per app); users:read, users:read.email (reviewer)
"""

import os

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.auth import create_dev_token
from agno.os.authz import READ, RUN, Authorization, Role, UserDirectory
from agno.os.interfaces.slack import Slack
from agno.tools.slack import SlackTools

PORT = 7777
# JWT Secret (use environment variable in production)
JWT_SECRET = os.getenv("JWT_VERIFICATION_KEY", "your-secret-key-at-least-256-bits-long")


def required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"{name} is required for this example")
    return value


# ---------------------------------------------------------------------------
# Create the Coordinator and the Reviewer
# ---------------------------------------------------------------------------

coordinator_token = required_env("COORDINATOR_SLACK_TOKEN")
coordinator_secret = required_env("COORDINATOR_SLACK_SIGNING_SECRET")
# The coordinator's Slack app ID (A...; its app settings page)
coordinator_app_id = required_env("COORDINATOR_SLACK_APP_ID")
reviewer_token = required_env("REVIEWER_SLACK_TOKEN")
reviewer_secret = required_env("REVIEWER_SLACK_SIGNING_SECRET")
# The reviewer bot user's Slack member ID (U...; its profile > Copy member ID)
reviewer_user_id = required_env("REVIEWER_SLACK_USER_ID")

os.makedirs("tmp", exist_ok=True)
db = SqliteDb(db_file="tmp/slack_authorize_apps.db")
model = OpenAIResponses(id="gpt-5.6-luna")

coordinator = Agent(
    id="slack-apps-coordinator",
    name="Slack Review Coordinator",
    model=model,
    db=db,
    tools=[
        SlackTools(
            token=coordinator_token,
            enable_send_message=True,
            enable_send_message_thread=True,
            enable_list_channels=False,
            enable_get_channel_history=False,
            enable_upload_file=False,
            enable_download_file=False,
        )
    ],
    instructions=[
        "Answer normal questions directly.",
        "For a review, use send_message_thread in the current Slack thread.",
        f"Address the Reviewer with the real Slack mention <@{reviewer_user_id}>.",
        "Include a self-contained review request after the mention.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
    markdown=True,
)

reviewer = Agent(
    id="slack-apps-reviewer",
    name="Slack Review Assistant",
    model=model,
    db=db,
    instructions=[
        "Answer review questions from people and from the coordinator briefly.",
        "Answer the human-readable thread without mentioning the coordinator again.",
    ],
    add_history_to_context=True,
    num_history_runs=3,
    markdown=True,
)

# ---------------------------------------------------------------------------
# Create AgentOS with Both Apps on Slack
# ---------------------------------------------------------------------------

member = Role("member", scopes=READ + RUN)

agent_os = AgentOS(
    id="slack-apps-os",
    description="AgentOS serving a coordinator app and a reviewer that checks other apps.",
    db=db,
    agents=[coordinator, reviewer],
    authorization=Authorization(
        roles=[member], verification_keys=[JWT_SECRET], algorithm="HS256"
    ),
    # A new user, from a token or from Slack, starts as a member
    user_directory=UserDirectory(default_role=member),
    interfaces=[
        Slack(
            agent=coordinator,
            prefix="/coordinator",
            token=coordinator_token,
            signing_secret=coordinator_secret,
            respond_to_other_apps=False,
        ),
        Slack(
            agent=reviewer,
            prefix="/reviewer",
            token=reviewer_token,
            signing_secret=reviewer_secret,
            authorize_senders=True,
            resolve_user_identity=True,
            respond_to_other_apps=True,
            # The coordinator runs as this service account; any other app is not run
            allowed_apps={coordinator_app_id: "coordinator-bot"},
            # Every run is also checked against the reviewer's own account, slack-<its app ID, lowercase>
            service_account=True,
        ),
    ],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run AgentOS
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    admin_token = create_dev_token(
        "admin@example.com", secret=JWT_SECRET, scopes=["agent_os:admin"]
    )
    print("Create both service accounts, with the reviewer's app ID in lowercase:")
    for name in ("coordinator-bot", "slack-<reviewer app id>"):
        print(
            f"  curl -X POST localhost:{PORT}/service-accounts "
            f'-H "Authorization: Bearer {admin_token}" -H "Content-Type: application/json" '
            f'-d \'{{"name": "{name}", "scopes": [{{"scope": "agents:{reviewer.id}:run"}}]}}\''
        )
    agent_os.serve(app=app, port=PORT)
