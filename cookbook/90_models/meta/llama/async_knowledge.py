"""Index a recipe asynchronously and ask Llama about it.

Set LLAMA_API_KEY and OPENAI_API_KEY. Model and embedding requests can
incur charges. The temporary index is removed after the answer.
"""

import asyncio
from tempfile import TemporaryDirectory


async def main() -> None:
    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.meta import Llama
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=f"{directory}/index",
                table_name="recipes",
                embedder=OpenAIEmbedder(),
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
            model=Llama(id="Llama-4-Maverick-17B-128E-Instruct-FP8"),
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
