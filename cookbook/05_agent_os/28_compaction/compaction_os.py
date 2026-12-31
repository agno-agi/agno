"""Compare automatic and manual compaction on two agents sharing one database."""

from os import getenv

from agno.agent import Agent
from agno.os import AgentOS
from fastapi import FastAPI


def app() -> FastAPI:
    from agno.compaction import Compaction

    if db_url := getenv("COMPACTION_DB_URL"):
        from agno.db.postgres import PostgresDb

        db = PostgresDb(id="compaction-db", db_url=db_url)
    else:
        from agno.db.sqlite import SqliteDb

        db = SqliteDb(id="compaction-db", db_file="tmp/compaction.db")
    instructions = """\
Answer the research question in detail. Use concrete examples.
Build on earlier turns when answering a follow-up.
"""

    research_agent = Agent(
        id="compaction-agent",
        name="Research Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
        compaction=Compaction(
            model="openai:gpt-5.4",
            compact_at_tokens=25_000,
            uncompacted_runs=1,
            search_compacted_messages=True,
        ),
        instructions=instructions,
    )

    # Disable the automatic trigger so the client can choose when to compact.
    manual_agent = Agent(
        id="manual-compaction-agent",
        name="Manual Compaction Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        add_history_to_context=True,
        compaction=Compaction(
            model="openai:gpt-5.4",
            compact_at_tokens=None,
            uncompacted_runs=1,
            search_compacted_messages=True,
        ),
        instructions=instructions,
    )

    agent_os = AgentOS(
        id="compaction-os",
        description="Compare automatic and manual conversation compaction.",
        db=db,
        agents=[research_agent, manual_agent],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
