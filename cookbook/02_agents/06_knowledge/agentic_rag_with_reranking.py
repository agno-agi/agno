"""Rerank overlapping support articles before answering a customer question."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge


def main() -> None:
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="support",
                search_type=SearchType.hybrid,
                embedder=OpenAIEmbedder(id="text-embedding-3-small"),
            ),
            reranker=CohereReranker(model="rerank-multilingual-v3.0", top_n=1),
        )
        knowledge.insert_many(
            [
                {
                    "name": "Reset links",
                    "text_content": "Password reset links expire in 20 minutes.",
                },
                {
                    "name": "Invite links",
                    "text_content": "Workspace invitation links expire after seven days.",
                },
                {
                    "name": "Export links",
                    "text_content": "Data export links expire after 36 hours.",
                },
            ]
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            instructions="Search the support articles and cite the matching article by name.",
        )
        agent.print_response("When does my password reset link expire?", stream=True)


if __name__ == "__main__":
    main()
