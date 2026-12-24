"""Use DashScope knowledge tools to check a workshop booking.

Install lancedb and tantivy for hybrid search.
Set DASHSCOPE_API_KEY and OPENAI_API_KEY. Both model and embedding
requests can incur charges. The local index is temporary.
"""

from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.knowledge.embedder.openai import OpenAIEmbedder
    from agno.knowledge.knowledge import Knowledge
    from agno.models.dashscope import DashScope
    from agno.tools.knowledge import KnowledgeTools
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=f"{directory}/index",
                table_name="workshop",
                search_type=SearchType.hybrid,
                embedder=OpenAIEmbedder(id="text-embedding-3-small"),
            )
        )
        knowledge.insert(
            name="Studio capacity",
            text_content="Cedar Studio seats 18 people. Birch Studio seats 32 people.",
        )
        knowledge.insert(
            name="Projectors",
            text_content="Cedar Studio has a projector. Birch Studio needs a portable projector.",
        )
        if knowledge.vector_db.get_count() < 2:
            raise RuntimeError(
                "Check the embedding configuration. The index is incomplete."
            )

        agent = Agent(
            model=DashScope(id="qwen-plus"),
            tools=[KnowledgeTools(knowledge=knowledge, add_few_shot=True)],
        )
        agent.print_response(
            "Search the workshop notes. Which studio can seat 25 people, "
            "and what do I need to bring to show slides?",
            stream=True,
        )
