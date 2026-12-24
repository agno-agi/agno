"""
Claude Agent SDK with session persistence.

Demonstrates multi-turn conversations where chat history is persisted
to Agno's DB. Runs share one session with its messages, so you
can resume conversations and see history in the AgentOS UI.

Requirements:
    pip install claude-agent-sdk sqlalchemy "psycopg[binary]"
    ./cookbook/scripts/run_pgvector.sh

Usage:
    python cookbook/06_coding_agents/claude-agent-sdk/claude_session.py
"""

from agno.agents.claude import ClaudeAgent
from agno.db.postgres import PostgresDb

if __name__ == "__main__":
    db_url = "postgresql+psycopg://ai:ai@localhost:5532/ai"
    pg_db = PostgresDb(db_url=db_url)

    agent = ClaudeAgent(
        name="Claude Chat",
        model="claude-sonnet-5-5",
        allowed_tools=[],
        db=pg_db,
    )

    SESSION_ID = "demo-session-1"

    # Turn 1
    agent.print_response(
        "My shop offers free shipping on orders of $100 or more. Summarize the policy.",
        stream=True,
        session_id=SESSION_ID,
    )

    # Turn 2 — same session
    agent.print_response(
        "Does an order of exactly $100 qualify?",
        stream=True,
        session_id=SESSION_ID,
    )

    print(f"\n--- Session {SESSION_ID} persisted to Postgres ---")
