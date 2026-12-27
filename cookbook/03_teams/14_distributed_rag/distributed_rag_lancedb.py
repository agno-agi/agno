"""Combine a recipe search with a second search for practical kitchen tips."""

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
            "For tom kha gai, simmer galangal and lemongrass in stock. "
            "Add coconut milk and cooked chicken, then add lime juice off the heat."
        ),
    },
    {
        "name": "Green curry",
        "text_content": "Fry green curry paste in coconut cream. Simmer with eggplant, tofu and coconut milk. Finish with basil.",
    },
    {
        "name": "Mango sticky rice",
        "text_content": "Steam soaked sticky rice. Fold in sweetened coconut milk and serve with sliced mango.",
    },
]
TIPS = [
    {
        "name": "Soup tip",
        "text_content": "For tom kha gai, slice galangal thickly so guests can pick it out before eating.",
    },
    {
        "name": "Timing tip",
        "text_content": "For a three-course meal, soak sticky rice overnight and prepare curry paste ahead.",
    },
]


async def run_async(
    team: Team, recipes: Knowledge, tips: Knowledge, question: str
) -> None:
    await recipes.ainsert_many(RECIPES)
    await tips.ainsert_many(TIPS)
    await team.aprint_response(question, stream=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--menu", action="store_true", help="Ask about a three-course meal instead."
    )
    args = parser.parse_args()
    question = "How do I make tom kha gai? Include a tip for serving the galangal."
    if args.menu:
        question = (
            "Plan a soup, curry and dessert for tomorrow. What can I prepare ahead?"
        )

    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        recipes = Knowledge(
            vector_db=LanceDb(
                uri=directory, table_name="recipes", search_type=SearchType.vector
            ),
        )
        tips = Knowledge(
            vector_db=LanceDb(
                uri=directory, table_name="tips", search_type=SearchType.hybrid
            ),
        )

        recipe_reader = Agent(
            name="Recipe Reader",
            model="openai:gpt-6.1-terra",
            role="Search for matching recipes and give their names and steps.",
            knowledge=recipes,
        )
        tips_reader = Agent(
            name="Tips Reader",
            model="openai:gpt-6.1-terra",
            role="Search the kitchen notes for tips that complement the recipes.",
            knowledge=tips,
        )
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            role="Write a cooking plan that cites the recipes and tips separately.",
        )
        reviewer = Agent(
            name="Reviewer",
            model="openai:gpt-6.1-terra",
            role="Check each step against the named sources and flag any gaps.",
        )
        team = Team(
            name="Kitchen Team",
            model="openai:gpt-6.1-terra",
            members=[recipe_reader, tips_reader, writer, reviewer],
            instructions="""\
Ask the Recipe Reader to find the dishes. Send the names to the Tips Reader.
Give the Writer both results, then ask the Reviewer to check the plan.
Use the review to correct the plan before presenting it.
""",
            show_members_responses=True,
        )
        if args.use_async:
            asyncio.run(run_async(team, recipes, tips, question))
        else:
            recipes.insert_many(RECIPES)
            tips.insert_many(TIPS)
            team.print_response(question, stream=True)


if __name__ == "__main__":
    main()
