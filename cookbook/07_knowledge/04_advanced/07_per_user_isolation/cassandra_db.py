"""Compare private and shared depot notes in Cassandra, then ask as Alice."""

import asyncio
from uuid import uuid4

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

ALICE = "Alice will visit the depot on Tuesday."
BOB = "Bob will visit the depot on Thursday."
SHARED = "All visitors must use the west entrance at the depot."

CASSANDRA_HOST = "localhost"
CASSANDRA_PORT = 9042
KEYSPACE = "per_user_demo"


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
    import cassio
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.vectordb.cassandra import Cassandra
    from cassandra.cluster import Cluster

    demo_name = f"demo_{uuid4().hex[:24]}"
    print(f"Using {demo_name} for this run.")
    # The keyspace has to exist before cassio can attach to it.
    cluster = Cluster([CASSANDRA_HOST], port=CASSANDRA_PORT)
    try:
        session = cluster.connect()
        session.execute(
            f"CREATE KEYSPACE IF NOT EXISTS {KEYSPACE} "
            "WITH replication = {'class': 'SimpleStrategy', 'replication_factor': 1}"
        )
        cassio.init(session=session, keyspace=KEYSPACE)

        # The Cassandra backend fixes its vector column at 1024 dimensions.
        vector_db = Cassandra(
            table_name=demo_name,
            keyspace=KEYSPACE,
            session=session,
            embedder=OpenAIEmbedder(id="text-embedding-3-small", dimensions=1024),
        )
        knowledge = Knowledge(vector_db=vector_db)

        try:
            asyncio.run(show_access(knowledge))
        finally:
            vector_db.drop()
    finally:
        cluster.shutdown()


if __name__ == "__main__":
    main()
