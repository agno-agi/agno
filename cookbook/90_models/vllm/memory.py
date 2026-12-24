"""Save user preferences and inspect a session summary with vLLM.

Start PostgreSQL with ./cookbook/scripts/run_pgvector.sh. Memories and the
session summary persist across runs for the sample user.
"""

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.vllm import VLLM
from rich.pretty import pprint

if __name__ == "__main__":
    agent = Agent(
        model=VLLM(id="microsoft/Phi-3-mini-128k-instruct"),
        db=PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai"),
        user_id="vllm-john",
        session_id="vllm-concert",
        update_memory_on_run=True,
        enable_session_summaries=True,
    )

    agent.print_response("My name is John Billings.", stream=True)
    agent.print_response("I live in New York City.", stream=True)
    agent.print_response("I like going to jazz concerts.", stream=True)
    agent.print_response("What do you remember about me?", stream=True)

    print("Saved memories")
    pprint(agent.get_user_memories())
    summary = agent.get_session_summary()
    if summary:
        print("Session summary")
        pprint(summary)
