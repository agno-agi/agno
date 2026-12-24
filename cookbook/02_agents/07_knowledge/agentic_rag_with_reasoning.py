"""Use reasoning tools to compare a launch plan with two retrieved requirements."""

import asyncio
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.tools.reasoning import ReasoningTools


async def main() -> None:
    from agno.knowledge.embedder.cohere import CohereEmbedder
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="launch",
                search_type=SearchType.hybrid,
                embedder=CohereEmbedder(id="embed-v4.0"),
            ),
            reranker=CohereReranker(model="rerank-v3.5"),
        )
        await knowledge.ainsert_many(
            [
                {
                    "name": "Testing",
                    "text_content": "A launch requires passing integration tests.",
                },
                {
                    "name": "Review",
                    "text_content": "A launch requires a second engineer's approval.",
                },
            ]
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            tools=[ReasoningTools(add_instructions=True)],
            instructions="""\
Search the launch requirements. Check each one against the plan.
Cite each source and flag any missing evidence.
""",
        )
        await agent.aprint_response(
            "Integration tests passed. Can I launch now?",
            stream=True,
        )


if __name__ == "__main__":
    asyncio.run(main())
