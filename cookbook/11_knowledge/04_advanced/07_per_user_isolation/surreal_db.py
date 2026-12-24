"""Compare private and shared depot notes in SurrealDB, then ask as Alice."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

ALICE = "Alice will visit the depot on Tuesday."
BOB = "Bob will visit the depot on Thursday."
SHARED = "All visitors must use the west entrance at the depot."

SURREAL_URL = "ws://localhost:8000/rpc"
SURREAL_USER = "root"
SURREAL_PASSWORD = "root"
SURREAL_NAMESPACE = "agno"
SURREAL_DATABASE = "demo"


async def show_access(knowledge: Knowledge) -> None:
    await knowledge.ainsert(name="Alice's visit", text_content=ALICE, user_id="alice")
    await knowledge.ainsert(name="Bob's visit", text_content=BOB, user_id="bob")
    # Omitting the owner makes this note visible to every user.
    await knowledge.ainsert(name="Depot entrance", text_content=SHARED)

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
    from agno.vectordb.surrealdb import SurrealDb
    from surrealdb import AsyncSurreal, Surreal

    demo_name = f"demo_{uuid4().hex[:24]}"
    print(f"Using {demo_name} for this run.")
    # Knowledge checks the schema synchronously. Sign in again for async queries.
    client = Surreal(SURREAL_URL)
    try:
        client.signin({"username": SURREAL_USER, "password": SURREAL_PASSWORD})
        client.use(SURREAL_NAMESPACE, SURREAL_DATABASE)

        async_client = AsyncSurreal(SURREAL_URL)

        vector_db = SurrealDb(
            client=client, async_client=async_client, collection=demo_name
        )
        knowledge = Knowledge(vector_db=vector_db)

        async def run() -> None:
            try:
                await async_client.signin(
                    {"username": SURREAL_USER, "password": SURREAL_PASSWORD}
                )
                await async_client.use(SURREAL_NAMESPACE, SURREAL_DATABASE)
                await show_access(knowledge)
            finally:
                await async_client.close()

        try:
            asyncio.run(run())
        finally:
            vector_db.drop()
    finally:
        client.close()


if __name__ == "__main__":
    main()
