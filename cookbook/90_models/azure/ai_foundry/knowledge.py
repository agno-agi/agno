"""Ask Azure AI Foundry about a recipe stored in a temporary LanceDB index.

Install lancedb. Configure the Azure OpenAI embedder for text-embedding-3-small.
Both the model and embedding calls may incur charges.
"""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.models.azure import AzureAIFoundry
from agno.vectordb.lancedb import LanceDb

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=f"{directory}/index",
                table_name="recipes",
                embedder=AzureOpenAIEmbedder(),
            ),
        )

        knowledge.insert(
            name="Moonlight curry",
            text_content=(
                "Simmer the Moonlight curry for 11 minutes. Turn off the heat "
                "before adding lime zest. Serve with jasmine rice."
            ),
        )

        agent = Agent(
            model=AzureAIFoundry(id="Cohere-command-r-08-2024"),
            knowledge=knowledge,
            add_knowledge_to_context=True,
            search_knowledge=False,
            instructions="Answer from the recipe notes and mention any missing details.",
        )

        agent.print_response(
            "How long should I simmer the Moonlight curry and when do I add the lime zest?",
            stream=True,
        )
