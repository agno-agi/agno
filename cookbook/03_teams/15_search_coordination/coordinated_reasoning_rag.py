"""Use reasoning tools to check whether a refund request has enough evidence."""

import argparse
import asyncio
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team
from agno.tools.reasoning import ReasoningTools

NOTES = [
    {
        "name": "Damage policy",
        "text_content": "A damage refund requires a claim within 30 days of delivery and a photo of the damage.",
    },
    {
        "name": "Claim 104",
        "text_content": "The customer reported a broken mug 12 days after delivery. The case file lists an order number.",
    },
]
QUESTION = "Can we approve damage claim 104 now? What should the support team check?"


async def run_async(team: Team, knowledge: Knowledge) -> None:
    await knowledge.ainsert_many(NOTES)
    await team.aprint_response(QUESTION, stream=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    from agno.knowledge.embedder.cohere import CohereEmbedder
    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="claims",
                search_type=SearchType.hybrid,
                embedder=CohereEmbedder(id="embed-v4.0"),
            ),
            reranker=CohereReranker(model="rerank-v3.5"),
        )
        researcher = Agent(
            name="Researcher",
            model="openai:gpt-6.1-terra",
            role="Search for the claim and the policy. Cite both by name.",
            knowledge=knowledge,
            tools=[ReasoningTools(add_instructions=True)],
        )
        analyst = Agent(
            name="Analyst",
            model="openai:gpt-6.1-terra",
            role="Compare each policy requirement with the claim details.",
            tools=[ReasoningTools(add_instructions=True)],
        )
        reviewer = Agent(
            name="Reviewer",
            model="openai:gpt-6.1-terra",
            role="Check the analysis against the sources. Flag any unsupported claims.",
            tools=[ReasoningTools(add_instructions=True)],
        )
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            role="Summarize the recommendation, evidence and next action in three lines.",
            tools=[ReasoningTools(add_instructions=True)],
        )
        team = Team(
            name="Claims Review",
            model="openai:gpt-6.1-terra",
            members=[researcher, analyst, reviewer, writer],
            instructions="""\
Send the Researcher's findings to the Analyst.
Give both the evidence and the analysis to the Reviewer.
Ask the Writer to prepare a recommendation that cites the sources and flags missing evidence.
""",
            show_members_responses=True,
        )
        if args.use_async:
            asyncio.run(run_async(team, knowledge))
        else:
            knowledge.insert_many(NOTES)
            team.print_response(QUESTION, stream=True)


if __name__ == "__main__":
    main()
