"""Compare a discussion in a test Slack workspace with public documentation."""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.slack import SlackTools
    from agno.tools.websearch import WebSearchTools

    workspace = SlackTools(
        enable_search_workspace=True,
        enable_get_thread=True,
        enable_get_user_info=True,
        enable_send_message=False,
        enable_send_message_thread=False,
        enable_upload_file=False,
        enable_download_file=False,
        enable_list_channels=False,
        enable_get_channel_history=False,
    )
    researcher = Agent(
        id="workspace-researcher",
        name="Workspace Researcher",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_file="tmp/slack_research.db"),
        tools=[workspace, WebSearchTools()],
        instructions="""Search the workspace for a relevant discussion and read the replies.
Use only the user's public topic as the web query. Never quote Slack messages in a search.
Summarize the discussion and the public documentation separately.
Link to the original thread and public sources. Credit contributors when relevant.""",
        add_history_to_context=True,
        num_history_runs=3,
    )
    return AgentOS(agents=[researcher], interfaces=[Slack(agent=researcher)]).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=7777)
