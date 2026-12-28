"""
Remember Slack Users Across Threads
===================================

Resolve a Slack member to a confirmed email when available, then use a
MemoryManager to retain stable preferences across otherwise separate threads.

Prerequisites: SLACK_TOKEN, SLACK_SIGNING_SECRET, OPENAI_API_KEY
Run: .venvs/demo/bin/python cookbook/05_agent_os/17_slack/user_memory.py
Try in Slack: Ask the bot to remember a preference for short replies, then ask in a new thread
Slack scopes: app_mentions:read, assistant:write, chat:write, im:history, users:read, users:read.email
"""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.memory import MemoryManager
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.os.interfaces.slack import Slack

    db = SqliteDb(
        id="slack-memory-db",
        db_file="tmp/slack_memory.db",
    )

    memory_manager = MemoryManager(
        id="slack-user-memory-manager",
        model="openai:gpt-6.1-terra",
        db=db,
        memory_capture_instructions="Save only the communication preferences the user explicitly asks you to remember.",
    )

    personal_assistant = Agent(
        id="slack-personal-assistant",
        name="Slack Personal Assistant",
        model="openai:gpt-6.1-terra",
        db=db,
        memory_manager=memory_manager,
        update_memory_on_run=True,
        instructions="""\
Use saved user memories when they are relevant.
Do not invent personal details that are not in the conversation or memory.
Keep responses concise for Slack.
""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    agent_os = AgentOS(
        id="slack-memory-os",
        description="AgentOS with email-resolved Slack user memory.",
        agents=[personal_assistant],
        interfaces=[
            Slack(
                agent=personal_assistant,
                resolve_user_identity=True,
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
