"""Use metadata to narrow a recipe search with dictionaries and filter expressions."""

from uuid import uuid4

from agno.agent import Agent
from agno.filters import AND, EQ, GT, IN, NOT, OR, FilterExpr
from agno.knowledge.knowledge import Knowledge
from agno.vectordb.pgvector import PgVector

if __name__ == "__main__":
    # PgVector supports both dictionary filters and the filter expression language.
    vector_db = PgVector(
        table_name=f"recipes_{uuid4().hex[:24]}",
        db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
    )
    if vector_db.exists():
        raise SystemExit(
            "The generated table already exists. Run again to choose a new name."
        )
    print("Development table:", vector_db.table_name)
    knowledge = Knowledge(vector_db=vector_db)
    try:
        knowledge.insert_many(
            [
                {
                    "name": "Green curry",
                    "text_content": "Green curry uses Thai basil.",
                    "metadata": {
                        "cuisine": "thai",
                        "course": "main",
                        "difficulty": "3",
                    },
                },
                {
                    "name": "Dal",
                    "text_content": "Dal uses lentils.",
                    "metadata": {
                        "cuisine": "indian",
                        "course": "main",
                        "difficulty": "2",
                    },
                },
                {
                    "name": "Mango rice",
                    "text_content": "Sticky rice is served with mango.",
                    "metadata": {
                        "cuisine": "thai",
                        "course": "dessert",
                        "difficulty": "2",
                    },
                },
            ]
        )
        if vector_db.get_count() != 3:
            raise SystemExit(
                "Expected three recipes. Check the database and OPENAI_API_KEY."
            )
        searches: list[tuple[str, dict[str, str] | list[FilterExpr]]] = [
            ("Thai recipes", {"cuisine": "thai"}),
            (
                "Main courses",
                [AND(EQ("course", "main"), IN("cuisine", ["thai", "indian"]))],
            ),
            (
                "Indian food or dessert",
                [OR(EQ("cuisine", "indian"), EQ("course", "dessert"))],
            ),
            ("Difficulty above 2", [GT("difficulty", 2)]),
            ("Exclude desserts", [NOT(EQ("course", "dessert"))]),
        ]
        for label, filters in searches:
            results = knowledge.search("recipes", filters=filters)
            print(f"{label} — {[doc.name for doc in results]}")

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            instructions="""\
Search the recipes before answering.
List only ingredients that appear in the retrieved recipe.""",
            knowledge_filters={"course": "dessert"},
        )
        answer = agent.run("Which ingredients do I need for dessert?")
        answer.raise_for_status()
        if not answer.references:
            raise SystemExit("No dessert retrieved.")
        print(answer.content)
    finally:
        vector_db.drop()
