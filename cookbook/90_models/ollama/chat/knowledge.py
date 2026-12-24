"""Ask Ollama about a recipe stored in a temporary LanceDB index.

Install lancedb and pull llama3.2 for both chat and embeddings.
Leave OLLAMA_API_KEY unset to run locally.
"""

from os import getenv
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    if getenv("OLLAMA_API_KEY"):
        raise SystemExit("Unset OLLAMA_API_KEY for this local example.")

    from agno.agent import Agent
    from agno.knowledge.embedder.ollama import OllamaEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.ollama import Ollama
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=f"{directory}/index",
                table_name="recipes",
                embedder=OllamaEmbedder(
                    host="http://localhost:11434", id="llama3.2", dimensions=3072
                ),
            ),
        )

        knowledge.insert(
            name="Moonlight curry",
            text_content=(
                "Simmer the Moonlight curry for 11 minutes. Turn off the heat "
                "before adding lime zest. Serve with jasmine rice."
            ),
        )
        if knowledge.vector_db.get_count() < 1:
            raise RuntimeError(
                "Check the embedding configuration. The index is incomplete."
            )

        agent = Agent(
            model=Ollama(host="http://localhost:11434", id="llama3.2"),
            knowledge=knowledge,
            search_knowledge=True,
            instructions="""\
Search the recipe notes before answering.
If a detail is missing, say so instead of guessing.
""",
        )

        agent.print_response(
            "How long should I simmer the Moonlight curry and when do I add the lime zest?",
            stream=True,
        )
