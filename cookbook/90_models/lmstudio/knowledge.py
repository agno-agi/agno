"""Ask LM Studio about a recipe stored in a temporary LanceDB index.

Run a local tool-capable model. Install lancedb and set OPENAI_API_KEY.
OpenAI receives the recipe and question for embedding and may bill you.
"""

from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.lmstudio import LMStudio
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
            model=LMStudio(id="qwen2.5-7b-instruct-1m"),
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
