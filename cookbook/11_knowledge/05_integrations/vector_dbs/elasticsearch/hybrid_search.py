"""Find a soup by menu code and description, then recall the previous question."""

from contextlib import ExitStack
from uuid import uuid4

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.knowledge.knowledge import Knowledge
    from agno.vectordb.elasticsearch import Elasticsearch
    from agno.vectordb.search import SearchType

    vector_db = Elasticsearch(
        index_name=f"menu-{uuid4().hex}",
        url="http://127.0.0.1:9200",
        search_type=SearchType.hybrid,
    )
    with ExitStack() as cleanup:
        cleanup.callback(vector_db.close)
        if vector_db.exists():
            raise RuntimeError("This index already exists. Run again for a fresh name.")
        print(f"Temporary index: {vector_db.index_name}")
        knowledge = Knowledge(vector_db=vector_db, max_results=1)
        cleanup.callback(vector_db.drop)

        knowledge.insert_many(
            [
                {
                    "name": "Tom kha gai",
                    "text_content": "TK17 combines chicken, galangal and coconut milk.",
                },
                {
                    "name": "Tom yum",
                    "text_content": "TY29 combines shrimp and lemongrass in clear broth.",
                },
            ]
        )
        if vector_db.count() < 2:
            raise RuntimeError(
                "Both menu items must be indexed. Check the ingestion log."
            )

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            db=SqliteDb(db_url="sqlite:///:memory:"),
            session_id="menu-order",
            read_chat_history=True,
            instructions="""\
Search using the exact menu code and dish description. Cite the matching item.
Use chat history to answer questions about our conversation.""",
        )
        agent.print_response(
            "Which ingredient makes the chicken soup TK17 creamy?", stream=True
        )
        agent.print_response("What was my previous question?", stream=True)
