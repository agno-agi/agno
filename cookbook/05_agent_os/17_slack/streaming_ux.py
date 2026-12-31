"""
Configure Slack Streaming UX
=============================

Stream a reply into Slack with loading messages, suggested prompts, plan-mode
task cards for tool calls, and the Stop button.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/streaming_ux.py
Try in Slack: Ask "Write a detailed report comparing pip, uv and Poetry, with sources", then press Stop while it streams
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history
"""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack
    from agno.tools.websearch import WebSearchTools

    db = SqliteDb(
        id="slack-streaming-db",
        db_file="tmp/slack_streaming.db",
    )

    researcher = Agent(
        id="slack-streaming-researcher",
        name="Slack Streaming Researcher",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[WebSearchTools()],
        instructions="""Research current questions with web search.
Use more than one source when the answer benefits from comparison.
When asked for a detailed report, write one section per topic with source links.""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="slack-streaming-os",
        description="AgentOS demonstrating Slack streaming presentation controls.",
        agents=[researcher],
        interfaces=[
            Slack(
                agent=researcher,
                streaming=True,
                task_display_mode="plan",
                loading_text="Researching...",
                loading_messages=[
                    "Searching current sources...",
                    "Comparing the evidence...",
                    "Preparing a concise answer...",
                ],
                suggested_prompts=[
                    {
                        "title": "Technology brief",
                        "message": "Compare pip and uv in three sentences with sources.",
                    },
                    {
                        "title": "Detailed report",
                        "message": "Write a detailed report comparing pip, uv and Poetry, with sources.",
                    },
                ],
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
