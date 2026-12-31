"""Combine a saved preference with a workshop schedule to recommend a session."""

from agno.agent import Agent
from agno.db.schemas import UserMemory
from agno.tools.knowledge import KnowledgeTools
from agno.tools.memory import MemoryTools
from agno.tools.reasoning import ReasoningTools

if __name__ == "__main__":
    from agno.db.sqlite import SqliteDb
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.qdrant import Qdrant

    db = SqliteDb(db_url="sqlite:///:memory:")
    db.upsert_user_memory(
        UserMemory(user_id="guest", memory="I prefer hands-on workshops after lunch.")
    )
    store = Qdrant(
        collection="sessions",
        location=":memory:",
        embedder=OpenAIEmbedder(id="text-embedding-3-small"),
    )
    schedule = Knowledge(vector_db=store)
    schedule.insert(
        name="Friday workshops",
        text_content="At 10 am there is a pottery demonstration. At 2 pm there is a hands-on weaving class.",
    )
    if not store.get_count():
        raise SystemExit(
            "The workshop index is empty. Check OPENAI_API_KEY and the embedding request."
        )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            ReasoningTools(),
            KnowledgeTools(
                knowledge=schedule,
                include_tools=["search_knowledge"],
                add_instructions=False,
            ),
            MemoryTools(
                db=db,
                include_tools=["get_memories"],
                add_instructions=False,
            ),
        ],
        instructions="""\
Read my preferences with get_memories and find the sessions with search_knowledge.
Compare the options and recommend one, explaining which preferences it meets.
""",
    )
    agent.print_response(
        "Which Friday session should I attend?", user_id="guest", stream=True
    )
