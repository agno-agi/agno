"""Ask Ollama a question about a Thai cookbook.

Start PostgreSQL with ./cookbook/scripts/run_pgvector.sh. Running this
downloads a recipe PDF and stores its embeddings in the ollama_recipes table.
"""

from agno.agent import Agent
from agno.knowledge.embedder.ollama import OllamaEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.models.ollama import Ollama
from agno.vectordb.pgvector import PgVector

if __name__ == "__main__":
    knowledge = Knowledge(
        vector_db=PgVector(
            table_name="ollama_recipes",
            db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
            embedder=OllamaEmbedder(id="llama3.2", dimensions=3072),
        )
    )
    knowledge.insert(url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf")

    agent = Agent(model=Ollama(id="llama3.2"), knowledge=knowledge)
    agent.print_response("How do I make Thai curry from the cookbook?", stream=True)
