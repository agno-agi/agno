"""Ask Qwen on Groq to adjust a recipe schedule using retrieved notes.

Install lancedb. Set OPENAI_API_KEY for the embedding requests.
Both the model and embedding calls may incur charges.
"""

from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.groq import Groq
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
                "Check the embedding configuration. The recipe was not indexed."
            )

        agent = Agent(
            model=Groq(id="qwen/qwen3.6-27b"),
            knowledge=knowledge,
            add_knowledge_to_context=True,
            search_knowledge=False,
            instructions="""\
Use the recipe notes for the timing and ingredients.
Say which details are missing instead of guessing.
""",
        )

        agent.print_response(
            "If the Moonlight curry starts simmering at 18:40, when should I turn off the heat and add lime zest?",
            stream=True,
        )
