"""Compare a delivery policy with local exceptions using two Infinity-reranked searches."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team

POLICIES = [
    {
        "name": "Standard delivery",
        "text_content": "Standard delivery takes three business days.",
    },
    {
        "name": "Express delivery",
        "text_content": "Express delivery takes one business day.",
    },
]
NOTICES = [
    {
        "name": "North Pier stocktake",
        "text_content": "Allow two extra business days for North Pier deliveries during stocktake.",
    },
    {"name": "City depot", "text_content": "The city depot has no delivery delays."},
]
QUESTION = (
    "How long should we allow for standard delivery to North Pier during stocktake?"
)


def build_index(directory: str, table: str) -> Knowledge:
    from agno.knowledge.embedder.cohere import CohereEmbedder
    from agno.knowledge.reranker.infinity import InfinityReranker
    from agno.vectordb.lancedb import LanceDb, SearchType

    return Knowledge(
        vector_db=LanceDb(
            uri=directory,
            table_name=table,
            search_type=SearchType.hybrid,
            embedder=CohereEmbedder(id="embed-v4.0"),
        ),
        reranker=InfinityReranker(
            host="127.0.0.1", port=7997, model="BAAI/bge-reranker-base", top_n=1
        ),
    )


def main() -> None:
    with TemporaryDirectory() as directory:
        policies = build_index(directory, "policies")
        notices = build_index(directory, "notices")
        policies.insert_many(POLICIES)
        notices.insert_many(NOTICES)

        policy_reader = Agent(
            name="Policy Reader",
            model="openai:gpt-6.1-terra",
            role="Search for the usual delivery time. Cite the policy by name.",
            knowledge=policies,
        )
        depot_reader = Agent(
            name="Depot Reader",
            model="openai:gpt-6.1-terra",
            role="Find local exceptions in the depot notices. Cite the notice by name.",
            knowledge=notices,
        )
        reviewer = Agent(
            name="Reviewer",
            model="openai:gpt-6.1-terra",
            role="Check whether the local exception applies to the requested delivery.",
        )
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            role="Combine the usual delivery time and any applicable delay. Cite both sources.",
        )
        team = Team(
            name="Delivery Desk",
            model="openai:gpt-6.1-terra",
            members=[policy_reader, depot_reader, reviewer, writer],
            instructions="""\
Ask the Policy Reader and Depot Reader to search their respective sources.
Pass both results to the Reviewer to check which rules apply.
Give both sources and the review to the Writer for a delivery estimate.
""",
            show_members_responses=True,
        )
        team.print_response(QUESTION, stream=True)


if __name__ == "__main__":
    main()
