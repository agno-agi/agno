"""Ask a researcher, analyst and writer to explain a design using cited notes."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team


def main() -> None:
    from agno.knowledge.embedder.cohere import CohereEmbedder
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="design_notes",
                search_type=SearchType.hybrid,
                embedder=CohereEmbedder(id="embed-v4.0"),
            ),
            reranker=CohereReranker(model="rerank-v3.5"),
        )
        knowledge.insert_many(
            [
                {
                    "name": "Policy lookup",
                    "text_content": "Our support agent searches its knowledge for refund rules.",
                },
                {
                    "name": "Order lookup",
                    "text_content": "The agent calls a tool to check the current order status.",
                },
            ]
        )

        researcher = Agent(
            name="Researcher",
            role="Search the design notes. Return relevant passages with note names.",
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
        )
        analyst = Agent(
            name="Analyst",
            role="Compare the retrieved passages and flag any missing information.",
            model="openai:gpt-6.1-terra",
        )
        writer = Agent(
            name="Writer",
            role="Write a short explanation citing the supplied notes by name.",
            model="openai:gpt-6.1-terra",
        )
        team = Team(
            name="Design Review",
            model="openai:gpt-6.1-terra",
            members=[researcher, analyst, writer],
            instructions="""\
Ask the Researcher for passages and send them to the Analyst.
Give the Writer both the original passages and the analysis.
Return the Writer's explanation with the citations intact.
""",
            show_members_responses=True,
        )
        team.print_response(
            "How does our support agent use knowledge and tools for a refund request?",
            stream=True,
        )


if __name__ == "__main__":
    main()
