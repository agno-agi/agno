"""Ask Gemini to search a short introduction to Agno in Chroma."""

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge

if __name__ == "__main__":
    from agno.knowledge.embedder.google import GeminiEmbedder
    from agno.models.google import Gemini
    from agno.vectordb.chroma import ChromaDb
    from agno.vectordb.search import SearchType

    store = ChromaDb(
        collection="agno_intro",
        search_type=SearchType.hybrid,
        embedder=GeminiEmbedder(id="gemini-embedding-001"),
    )
    knowledge = Knowledge(vector_db=store)
    knowledge.insert(
        name="Introduction",
        text_content="Agno is a Python framework for building agents, teams and workflows. AgentOS serves them as an API.",
    )
    if not store.get_count():
        raise SystemExit("No content indexed. Check GOOGLE_API_KEY.")

    agent = Agent(
        model=Gemini(id="gemini-3.5-flash"),
        knowledge=knowledge,
        search_knowledge=True,
        instructions="""\
Search the introduction before answering.
Explain Agno and AgentOS in one sentence each.""",
    )
    agent.print_response("What is Agno and what does AgentOS do?", stream=True)
