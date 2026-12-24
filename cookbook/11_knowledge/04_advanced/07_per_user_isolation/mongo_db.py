"""Compare private and shared depot notes in MongoDB, then ask as Alice."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

ALICE = "Alice will visit the depot on Tuesday."
BOB = "Bob will visit the depot on Thursday."
SHARED = "All visitors must use the west entrance at the depot."

MONGO_URI = "mongodb://localhost:27017/?directConnection=true"
DB_NAME = "agno_demo"


async def show_access(knowledge: Knowledge) -> None:
    await knowledge.ainsert(name="Alice's visit", text_content=ALICE, user_id="alice")
    await knowledge.ainsert(name="Bob's visit", text_content=BOB, user_id="bob")
    # Omitting the owner makes this note visible to every user.
    await knowledge.ainsert(name="Depot entrance", text_content=SHARED)
    # $vectorSearch reads a background index, so a fresh write is not searchable yet.
    await asyncio.sleep(10)

    # An unscoped search is for trusted callers only.
    views = {
        "alice": {ALICE, SHARED},
        "bob": {BOB, SHARED},
        None: {ALICE, BOB, SHARED},
    }
    for user_id, expected in views.items():
        docs = await knowledge.asearch(query="depot visits", user_id=user_id)
        notes = {doc.content for doc in docs}
        if notes != expected:
            raise RuntimeError(
                f"Unexpected notes for {user_id!r}. Check indexing and ownership."
            )
        print(f"\n{user_id or 'Unscoped'} sees {len(notes)} notes")
        for note in sorted(notes):
            print(f"  {note}")

    agent = Agent(
        model="openai:gpt-6.1-terra",
        user_id="alice",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the depot notes before answering.
Use only the retrieved information and say which details are unavailable.
""",
    )
    response = await agent.arun("Which entrance should I use? When is Bob visiting?")
    sources = [
        item.get("content") if isinstance(item, dict) else None
        for group in response.references or []
        for item in group.references or []
    ]
    if not sources:
        raise RuntimeError(
            "The agent returned no sources. Check ingestion and the search call."
        )
    if any(source not in views["alice"] for source in sources):
        raise RuntimeError("The agent retrieved a source outside Alice's view.")
    print("\nSources for Alice's answer")
    for source in sources:
        print(f"  {source}")
    print(response.content)


def main() -> None:
    from agno.vectordb.mongodb import MongoDb

    demo_name = f"demo_{uuid4().hex[:24]}"
    print(f"Using {demo_name} for this run.")
    vector_db = MongoDb(
        database=DB_NAME,
        collection_name=demo_name,
        db_url=MONGO_URI,
        # Atlas-Local builds the vector index in the background; give it room.
        wait_until_index_ready_in_seconds=300,
    )
    knowledge = Knowledge(vector_db=vector_db)

    try:
        asyncio.run(show_access(knowledge))
    finally:
        vector_db.drop()


if __name__ == "__main__":
    main()
