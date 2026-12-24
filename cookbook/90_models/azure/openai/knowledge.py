"""Ask Azure OpenAI about a recipe stored in a temporary LanceDB index.

Install lancedb. Configure the Azure OpenAI embedder for text-embedding-3-small.
Both the model and embedding calls may incur charges.
"""

import asyncio
from os import environ
from tempfile import TemporaryDirectory


async def main() -> None:
    from agno.agent import Agent
    from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.azure import AzureOpenAI
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=f"{directory}/index",
                table_name="recipes",
                embedder=AzureOpenAIEmbedder(),
            ),
        )

        await knowledge.ainsert(
            name="Moonlight curry",
            text_content=(
                "Simmer the Moonlight curry for 11 minutes. Turn off the heat "
                "before adding lime zest. Serve with jasmine rice."
            ),
        )
        if await knowledge.vector_db.async_get_count() < 1:
            raise RuntimeError(
                "Check the embedding configuration. The index is incomplete."
            )

        agent = Agent(
            model=AzureOpenAI(id=environ["AZURE_OPENAI_DEPLOYMENT"]),
            knowledge=knowledge,
            add_knowledge_to_context=True,
            search_knowledge=False,
            instructions="""\
Use only the supplied recipe notes.
If a detail is missing, say so instead of guessing.
""",
        )

        await agent.aprint_response(
            "How long should I simmer the Moonlight curry and when do I add the lime zest?",
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
