"""Rank candidate recipes with Cohere and check the result against kitchen notes."""

import argparse
import asyncio
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team

RECIPES = [
    {
        "name": "Tom kha gai",
        "text_content": (
            "For tom kha gai, a coconut chicken soup, simmer galangal and lemongrass in stock. "
            "Add coconut milk and cooked chicken. Finish with lime."
        ),
    },
    {
        "name": "Green curry paste",
        "text_content": "Pound sliced lemongrass, galangal, garlic and green chilies in a mortar until smooth.",
    },
    {
        "name": "Galangal tea",
        "text_content": "Steep sliced galangal and lemongrass in hot water, then strain.",
    },
]
NOTES = [
    {
        "name": "Soup finish",
        "text_content": "For tom kha gai, add lime juice after taking the soup off the heat.",
    },
    {
        "name": "Paste shortcut",
        "text_content": "A food processor can replace a mortar for curry paste. Add a spoonful of water if the blades stall.",
    },
]


async def run_async(
    team: Team, candidates: Knowledge, checks: Knowledge, question: str
) -> None:
    await candidates.ainsert_many(RECIPES)
    await checks.ainsert_many(NOTES)
    await team.aprint_response(question, stream=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--advanced", action="store_true", help="Ask about curry paste instead."
    )
    args = parser.parse_args()
    question = "How do I prepare tom kha gai with galangal? When should I add the lime?"
    if args.advanced:
        question = "How do I make green curry paste? Can I use a food processor instead of a mortar?"

    from agno.knowledge.reranker.cohere import CohereReranker
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        candidates = Knowledge(
            vector_db=LanceDb(
                uri=directory, table_name="recipes", search_type=SearchType.hybrid
            ),
            reranker=CohereReranker(model="rerank-v3.5", top_n=1),
        )
        checks = Knowledge(
            vector_db=LanceDb(
                uri=directory, table_name="notes", search_type=SearchType.vector
            ),
        )

        recipe_reader = Agent(
            name="Recipe Reader",
            model="openai:gpt-6.1-terra",
            role="Search the recipes and quote the top result with its name.",
            knowledge=candidates,
        )
        notes_reader = Agent(
            name="Notes Reader",
            model="openai:gpt-6.1-terra",
            role="Search the kitchen notes to check the recipe and find a relevant tip.",
            knowledge=checks,
        )
        reviewer = Agent(
            name="Reviewer",
            model="openai:gpt-6.1-terra",
            role="Flag discrepancies between the recipe and the kitchen notes.",
        )
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            role="Combine the reviewed recipe and tip, citing each source by name.",
        )
        team = Team(
            name="Recipe Review",
            model="openai:gpt-6.1-terra",
            members=[recipe_reader, notes_reader, reviewer, writer],
            instructions="""\
Ask the Recipe Reader for the best match. Send that recipe to the Notes Reader.
Give both sources to the Reviewer before the Writer prepares the answer.
""",
            show_members_responses=True,
        )
        if args.use_async:
            asyncio.run(run_async(team, candidates, checks, question))
        else:
            candidates.insert_many(RECIPES)
            checks.insert_many(NOTES)
            team.print_response(question, stream=True)


if __name__ == "__main__":
    main()
