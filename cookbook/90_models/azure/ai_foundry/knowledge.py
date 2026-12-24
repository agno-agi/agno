"""Ask Azure AI Foundry about a recipe stored in a temporary LanceDB index.

Set AZURE_FOUNDRY_DEPLOYMENT to an existing classic deployment.
Install lancedb. Configure the Azure OpenAI embedder for text-embedding-3-small.
Both the model and embedding calls may incur charges.
"""

from os import environ
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.azure import AzureAIFoundry
    from agno.vectordb.lancedb import LanceDb

    model = AzureAIFoundry(id=environ["AZURE_FOUNDRY_DEPLOYMENT"])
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
        if knowledge.vector_db.get_count() < 1:
            raise RuntimeError(
                "Check the embedding configuration. The index is incomplete."
            )

        agent = Agent(
            model=model,
            knowledge=knowledge,
            add_knowledge_to_context=True,
            search_knowledge=False,
            instructions="""\
Use only the supplied recipe notes.
If a detail is missing, say so instead of guessing.
""",
        )

        agent.print_response(
            "How long should I simmer the Moonlight curry and when do I add the lime zest?",
            stream=True,
        )
