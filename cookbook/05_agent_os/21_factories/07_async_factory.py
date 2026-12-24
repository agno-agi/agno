"""Compare immediate configuration with a lookup of the caller's previous sessions."""

import asyncio

from agno.agent import Agent, AgentFactory
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.os import AgentOS

db = SqliteDb(id="async-factory-db", db_file="tmp/21_factories_async.db")


def build_sync_agent(ctx: RequestContext) -> Agent:
    """Build an Agent through a synchronous factory callable."""
    user = ctx.user_id or "anonymous"
    return Agent(
        model="openai:gpt-6.1-terra",
        instructions=f"Greet {user} and give them a short introduction to the help desk.",
    )


async def build_async_agent(ctx: RequestContext) -> Agent:
    """Build an Agent through an asynchronous factory callable."""
    user = ctx.user_id or "anonymous"
    # The SQLite adapter is synchronous. Run its lookup off the event loop.
    previous = await asyncio.to_thread(
        db.get_sessions, user_id=user, limit=1, include_runs=False
    )
    greeting = "Welcome back" if previous else "Welcome"
    return Agent(
        model="openai:gpt-6.1-terra",
        instructions=f"Start with '{greeting}, {user}' and offer help with their request.",
    )


sync_factory = AgentFactory(
    id="sync-factory-agent",
    name="Sync Factory Agent",
    description="Uses a synchronous factory callable.",
    db=db,
    factory=build_sync_agent,
)
async_factory = AgentFactory(
    id="async-factory-agent",
    name="Async Factory Agent",
    description="Uses an asynchronous factory callable.",
    db=db,
    factory=build_async_agent,
)

agent_os = AgentOS(
    id="async-factory-os",
    description="AgentOS resolving synchronous and asynchronous factories.",
    agents=[sync_factory, async_factory],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
