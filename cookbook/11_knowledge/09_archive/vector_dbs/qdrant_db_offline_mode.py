"""
Qdrant Hybrid Search for Offline Mode
================================================

Demonstrates how to use Qdrant hybrid search in offline/air-gapped environments.

Prerequisites:
- Ollama must be downloaded and running: https://ollama.com/download
- Run ollama pull llama3.2
- Run `uv pip install sentence-transformers ollama openai qdrant-client fastembed` to install dependencies.
"""

from pathlib import Path

from agno.agent import Agent
from agno.knowledge.embedder.sentence_transformer import SentenceTransformerEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.models.ollama import Ollama
from agno.vectordb.qdrant import Qdrant
from agno.vectordb.search import SearchType

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
MODEL_CACHE_DIR = Path("tmp/qdrant_models")


def main() -> None:
    # First run needs an internet connection for both embedding models.
    print(f"Caching the BM25 model in {MODEL_CACHE_DIR}.")
    embedder = SentenceTransformerEmbedder()
    Qdrant(
        collection="cache_setup",
        location=":memory:",
        embedder=embedder,
        search_type=SearchType.hybrid,
        fastembed_kwargs={"cache_dir": str(MODEL_CACHE_DIR)},
    )

    if (
        input("Disconnect from the internet. Ready to continue? [y/N] ").strip().lower()
        != "y"
    ):
        print("The models are cached. Run the script again when ready.")
        return

    # Keep documents in memory. The model cache stays available for later runs.
    vector_db = Qdrant(
        collection="offline_demo",
        location=":memory:",
        embedder=embedder,
        search_type=SearchType.hybrid,
        fastembed_kwargs={"cache_dir": str(MODEL_CACHE_DIR), "local_files_only": True},
    )
    try:
        knowledge = Knowledge(vector_db=vector_db)
        documents = [
            "Agno is an open-source framework for building agentic AI applications.",
            "Hybrid search combines semantic search with keyword matching.",
            "Air-gapped systems are isolated networks without internet access.",
            "BM25 is a ranking function used in information retrieval.",
            "Qdrant supports hybrid search with dense and sparse vectors.",
        ]

        for doc in documents:
            knowledge.insert(text_content=doc)

        agent = Agent(
            model=Ollama(id="llama3.2", host="http://localhost:11434"),
            knowledge=knowledge,
            search_knowledge=True,
            instructions="Use the knowledge base to answer questions accurately.",
        )

        agent.print_response("What is hybrid search?", stream=True)
    finally:
        vector_db.close()


if __name__ == "__main__":
    main()
