"""Ask LM Studio a question about a Thai cookbook.

Start PostgreSQL with ./cookbook/scripts/run_pgvector.sh. Running this
downloads a recipe PDF and stores its embeddings in the lmstudio_recipes table.
The default OpenAI embedder needs OPENAI_API_KEY and may incur charges.
"""

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.models.lmstudio import LMStudio
from agno.vectordb.pgvector import PgVector

if __name__ == "__main__":
    knowledge = Knowledge(
        vector_db=PgVector(
            table_name="lmstudio_recipes",
            db_url="postgresql+psycopg://ai:ai@localhost:5532/ai",
        )
    )
    knowledge.insert(url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf")

    agent = Agent(model=LMStudio(id="qwen2.5-7b-instruct-1m"), knowledge=knowledge)
    agent.print_response("How do I make Thai curry from the cookbook?", stream=True)
