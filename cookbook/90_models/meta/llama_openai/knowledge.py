"""Ask Llama via the OpenAI-compatible client about a recipe stored in a temporary LanceDB index.

Install lancedb. Set OPENAI_API_KEY for the embedding requests.
Both the model and embedding calls may incur charges.
"""

from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.meta import LlamaOpenAI
    from agno.vectordb.lancedb import LanceDb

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
            model=LlamaOpenAI(id="Llama-4-Maverick-17B-128E-Instruct-FP8"),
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
