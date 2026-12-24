"""Expose a persistent assistant over A2A on port 7779.

Start this file, then run agent_card.py to discover the assistant.
For a conversation, set OPENAI_API_KEY before startup and run client.py.
"""

import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    assistant = Agent(
        id="a2a-assistant",
        name="A2A Assistant",
        description="A concise assistant that remembers facts across A2A turns.",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(id="a2a-basic-db", db_file="tmp/a2a_basic.db"),
        instructions="""\
Use the conversation history when asked about an earlier message.
When asked for a project code, return it exactly as given.""",
        add_history_to_context=True,
        num_history_runs=3,
    )

    # This enables A2A for every component registered with this server.
    agent_os = AgentOS(
        id="a2a-basic-os",
        agents=[assistant],
        a2a_interface=True,
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7779)
