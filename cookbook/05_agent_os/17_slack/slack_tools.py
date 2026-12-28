"""
Search Slack and Work with Files
================================

Combine channel history, thread expansion, workspace search, and file
download/upload in one focused SlackTools Agent.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/slack_tools.py
Try in Slack: Share a sample file, request a summary upload, then review the confirmation
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history, channels:read, channels:history, groups:read, groups:history, files:read, files:write, search:read.public, search:read.files, search:read.users
"""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

FILE_LIMIT = 5 * 1024 * 1024


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.slack import SlackTools

    db = SqliteDb(
        id="slack-tools-db",
        db_file="tmp/slack_tools.db",
    )

    workspace_tools = SlackTools(
        requires_confirmation_tools=["upload_file"],
        max_file_size=FILE_LIMIT,
        enable_send_message=False,
        enable_send_message_thread=False,
        enable_list_channels=True,
        enable_get_channel_history=True,
        enable_upload_file=True,
        enable_download_file=True,
        enable_search_workspace=True,
        enable_get_thread=True,
        enable_list_users=False,
        enable_get_user_info=False,
        enable_get_channel_info=True,
    )

    workspace_analyst = Agent(
        id="slack-workspace-analyst",
        name="Slack Workspace Analyst",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[workspace_tools],
        instructions="""\
Use Slack as the source of truth for workspace questions.
Use search_workspace to find relevant discussions.
Use get_channel_history for a known channel and get_thread to expand important replies.
Download shared files when analysis needs their contents.
Offer an upload only when asked. Use the current channel and wait for approval.
Summarize decisions, owners, action items, and unresolved questions.
""",
        add_history_to_context=True,
        num_history_runs=5,
    )

    agent_os = AgentOS(
        id="slack-tools-os",
        description="AgentOS serving a Slack-native workspace and file analyst.",
        agents=[workspace_analyst],
        interfaces=[Slack(agent=workspace_analyst, max_file_size=FILE_LIMIT)],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
