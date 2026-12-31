"""Look up a travel policy in a persistent local handbook."""

from pathlib import Path

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.vectordb.chroma import ChromaDb
    from agno.vectordb.search import SearchType

    folder = Path("tmp/knowledge_tutorial/handbook")
    store = ChromaDb(
        collection="company_handbook",
        path=str(folder),
        persistent_client=True,
        search_type=SearchType.hybrid,
        embedder=OpenAIEmbedder(id="text-embedding-3-small"),
    )
    knowledge = Knowledge(name="Company handbook", vector_db=store)
    knowledge.insert(
        name="Travel policy",
        text_content=(
            "Domestic travel under $2,000 requires manager approval. "
            "International travel and travel costing $2,000 or more require VP approval."
        ),
        skip_if_exists=True,
    )
    if not store.get_count():
        raise SystemExit("No policy indexed. Check OPENAI_API_KEY.")
    print(f"Handbook chunks in {folder}: {store.get_count()}")

    agent = Agent(
        name="Policy Agent",
        model="openai:gpt-6.1-terra",
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the handbook for policy questions.
Answer using only the retrieved text. Say when a rule is missing.""",
    )
    answer = agent.run("When does travel need VP approval?")
    answer.raise_for_status()
    if not answer.references or not answer.references[0].references:
        raise SystemExit("No policy retrieved.")
    print("Search query:", answer.references[0].query)
    print(answer.content)
