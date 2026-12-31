"""Compare private and shared depot notes in Pinecone, then ask as Alice."""

import asyncio
from os import getenv
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

ALICE = "Alice will visit the depot on Tuesday."
BOB = "Bob will visit the depot on Thursday."
SHARED = "All visitors must use the west entrance at the depot."

INDEX_NAME = "per-user-isolation-demo"


async def show_access(knowledge: Knowledge) -> None:
    await knowledge.ainsert(name="Alice's visit", text_content=ALICE, user_id="alice")
    await knowledge.ainsert(name="Bob's visit", text_content=BOB, user_id="bob")
    # Omitting the owner makes this note visible to every user.
    await knowledge.ainsert(name="Depot entrance", text_content=SHARED)
    # Pinecone upserts are eventually consistent; let them settle.
    await asyncio.sleep(5)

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
    from agno.vectordb.pineconedb import PineconeDb

    demo_name = f"demo_{uuid4().hex[:24]}"
    print(f"Using {demo_name} for this run.")
    api_key = getenv("PINECONE_API_KEY")
    if not api_key:
        raise SystemExit("Set PINECONE_API_KEY for a development project.")
    vector_db = PineconeDb(
        name=INDEX_NAME,
        namespace=demo_name,
        dimension=1536,
        metric="cosine",
        spec={"serverless": {"cloud": "aws", "region": "us-east-1"}},
        api_key=api_key,
    )
    knowledge = Knowledge(vector_db=vector_db)

    try:
        asyncio.run(show_access(knowledge))
    finally:
        if not vector_db.delete(namespace=demo_name):
            print(f"Could not clean up Pinecone namespace {demo_name}.")


if __name__ == "__main__":
    main()
