"""Compare agent defaults, saved session metadata and request overrides."""

import asyncio

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.session.agent import AgentSession


async def main() -> None:
    db = InMemoryDb()
    db.upsert_session(
        AgentSession(
            session_id="returning",
            agent_id="support",
            metadata={"tier": "premium", "theme": "dark"},
        )
    )
    agent = Agent(
        id="support",
        model="openai:gpt-6.1-terra",
        db=db,
        metadata={"tier": "free", "channel": "web"},
    )

    new = await agent.arun("Write a short greeting.", session_id="new")
    new.raise_for_status()
    print("Agent defaults:", new.metadata)

    returning = agent.run("Welcome me back.", session_id="returning")
    returning.raise_for_status()
    print("Saved session:", returning.metadata)

    override = await agent.arun(
        "Write a two-word greeting.",
        session_id="returning",
        metadata={"tier": "enterprise", "request_id": "req-123"},
    )
    override.raise_for_status()
    print("Request override:", override.metadata)


if __name__ == "__main__":
    asyncio.run(main())
