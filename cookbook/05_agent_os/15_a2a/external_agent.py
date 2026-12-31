"""Serve a read-only Codex agent or call it and fetch its task with --demo."""

import asyncio
from argparse import ArgumentParser

from agno.client.a2a import A2AClient
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI

AGENT_URL = "http://127.0.0.1:7779/a2a/agents/codex-assistant"


def create_app() -> FastAPI:
    from agno.agents.codex import CodexAgent

    db = SqliteDb(
        id="a2a-external-db",
        db_file="tmp/a2a_external.db",
    )

    codex_assistant = CodexAgent(
        id="codex-assistant",
        name="Codex Assistant",
        description="A Codex-powered coding assistant served through A2A.",
        model="gpt-5.6-luna",
        sandbox_mode="read-only",
        cwd=".",
    )

    agent_os = AgentOS(
        id="a2a-external-os",
        description="AgentOS exposing an external Codex Agent through A2A.",
        agents=[codex_assistant],
        db=db,
        a2a_interface=True,
    )
    return agent_os.get_app()


async def run_demo() -> None:
    """Discover and call the Codex Agent through its entity-scoped A2A URL."""
    client = A2AClient(AGENT_URL, timeout=180)
    card = await client.aget_agent_card()
    if card is None:
        raise RuntimeError(f"No Agent card found at {AGENT_URL}")

    result = await client.send_message(
        "In one sentence, what does a Python list comprehension do?"
    )
    if not result.is_completed:
        raise RuntimeError(f"Agent task ended with status {result.status}")

    print(f"Agent card: {card.name}")
    print(f"Agent endpoint: {card.url}")
    print(f"Task ID: {result.task_id}")
    print(f"Response: {result.content}")

    stored_task = await client.aget_task(result.task_id)
    print(f"Stored task status: {stored_task.status}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Call the running server")
    if parser.parse_args().demo:
        asyncio.run(run_demo())
    else:
        import uvicorn

        uvicorn.run(create_app(), host="127.0.0.1", port=7779)
