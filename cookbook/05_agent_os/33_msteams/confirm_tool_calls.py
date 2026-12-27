"""
Approve Tool Calls from a Teams Card
====================================

An IT helpdesk Agent whose tools pause the run for the requester. The chat gets
one Adaptive Card per pause: Approve or Reject a password reset, choose the
access level of a request, or paste the output of a command run outside
AgentOS. After Submit the run continues in the same chat.

Prerequisites: OPENAI_API_KEY and the MICROSOFT_APP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/33_msteams/confirm_tool_calls.py
Try in Teams: "Reset the password for alex@example.com", "I need access to the
billing dashboard", or "Check the disk space on build-01."
"""

from typing import Literal

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.os.interfaces.msteams import MSTeams
from agno.tools import tool


@tool(requires_confirmation=True)
def reset_password(email: str) -> str:
    """Reset a user's password after the requester approves it."""
    return f"Sent a password reset link to {email}."


@tool(requires_user_input=True, user_input_fields=["level", "justification"])
def request_access(
    system: str,
    level: Literal["read", "write", "admin"],
    justification: str,
) -> str:
    """File an access request; the requester picks the level and gives the reason on the card."""
    return f"Filed a {level} access request for {system}: {justification}"


@tool(external_execution=True)
def run_powershell(command: str) -> str:
    """A PowerShell command the requester runs outside AgentOS, pasting its output on the card."""
    return command


# ---------------------------------------------------------------------------
# Create the Teams AgentOS
# ---------------------------------------------------------------------------

# Cards continue the stored run, so the Agent needs a database
db = SqliteDb(
    id="msteams-confirm-db",
    db_file="tmp/msteams_confirm.db",
)

helpdesk = Agent(
    id="msteams-helpdesk",
    name="Teams Helpdesk",
    model=OpenAIResponses(id="gpt-5.5"),
    db=db,
    tools=[reset_password, request_access, run_powershell],
    instructions=[
        "You are an IT helpdesk on Microsoft Teams. Keep replies short.",
        "Call reset_password for password resets and request_access for access requests.",
        "For machine checks, call run_powershell with the complete command, then explain its output.",
        "Do not ask for confirmation or missing details in chat; the card collects them.",
    ],
    markdown=True,
)

agent_os = AgentOS(
    id="msteams-confirm-os",
    description="AgentOS answering paused tool calls with Microsoft Teams cards.",
    db=db,
    agents=[helpdesk],
    interfaces=[MSTeams(agent=helpdesk)],
)
app = agent_os.get_app()

# ---------------------------------------------------------------------------
# Run the Teams Server
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agent_os.serve(app=app)
