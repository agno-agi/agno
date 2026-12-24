"""Ask Nebius about a recipe stored in a temporary LanceDB index.

Set NEBIUS_MODEL_ID to an available chat model.
Install lancedb. Set OPENAI_API_KEY for the embedding requests.
Both the model and embedding calls may incur charges.
"""

from os import environ
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.nebius import Nebius
    from agno.vectordb.lancedb import LanceDb

    model = Nebius(id=environ["NEBIUS_MODEL_ID"])
    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=f"{directory}/index",
                table_name="recipes",
                embedder=OpenAIEmbedder(),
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
