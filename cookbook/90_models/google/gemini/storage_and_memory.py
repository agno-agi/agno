"""Combine Gemini recipe search with chat history and user preferences.

Install sqlalchemy and lancedb. This uses Gemini for chat and embeddings.
The temporary databases last for this run. Memory can make extra calls.
"""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.knowledge.embedder.google import GeminiEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.models.google import Gemini

if __name__ == "__main__":
    from agno.vectordb.lancedb import LanceDb

    with (
        TemporaryDirectory() as directory,
        closing(
            SqliteDb(db_file=f"{directory}/chat.db", memory_table="agent_memory")
        ) as db,
    ):
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=f"{directory}/index",
                table_name="recipes",
                embedder=GeminiEmbedder(),
            ),
        )

        knowledge.insert(
            name="Moonlight curry",
            text_content=(
                "Simmer the Moonlight curry for 11 minutes. Turn off the heat "
                "before adding lime zest. Serve with jasmine rice."
            ),
        )

        if knowledge.vector_db.get_count() < 1:
            raise RuntimeError("Check the embedding configuration. The index is empty.")

        agent = Agent(
            model=Gemini(id="gemini-3.7-flash"),
            knowledge=knowledge,
            db=db,
            user_id="sam",
            session_id="dinner",
            update_memory_on_run=True,
            enable_session_summaries=True,
            search_knowledge=True,
            read_chat_history=True,
            add_history_to_context=True,
            num_history_runs=6,
            instructions="Search the recipe notes for cooking instructions.",
        )

        response = agent.run(
            "I prefer brown rice. Find the Moonlight curry recipe and list the steps."
        )
        response.raise_for_status()
        print(response.content)

        response = agent.run(
            "What rice does the recipe suggest? How does that compare with my preference?"
        )
        response.raise_for_status()
        print(response.content)

        for memory in agent.get_user_memories() or []:
            print(f"Saved memory: {memory.memory}")
