"""Save two Claude turns under one PostgreSQL session ID.

Install the Claude SDK and psycopg, then start a development database
with ./cookbook/scripts/run_pgvector.sh. Each launch starts a new session.
"""

from uuid import uuid4

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb

if __name__ == "__main__":
    db_url = "postgresql+psycopg://ai:ai@localhost:5532/ai"
    pg_db = PostgresDb(db_url=db_url)

    agent = ClaudeAgent(
        name="Claude Chat",
        model="claude-sonnet-5-5",
        tools=[],
        setting_sources=[],
        strict_mcp_config=True,
        db=pg_db,
    )

    session_id = f"shipping-{uuid4()}"
    agent.print_response(
        "My shop offers free shipping on orders of $100 or more. Summarize the policy.",
        stream=True,
        session_id=session_id,
    )
    agent.print_response(
        "Does an order of exactly $100 qualify?",
        stream=True,
        session_id=session_id,
    )

    print(f"Session ID: {session_id}")
