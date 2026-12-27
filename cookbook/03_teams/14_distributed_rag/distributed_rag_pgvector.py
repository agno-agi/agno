"""Compare vector and hybrid searches over the same three recipes in PgVector."""

import argparse
import asyncio
import os
from contextlib import ExitStack
from uuid import uuid4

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


async def run_async(
    team: Team, semantic: Knowledge, hybrid: Knowledge, question: str
) -> None:
    await semantic.ainsert_many(RECIPES)
    await hybrid.ainsert_many(RECIPES)
    await team.aprint_response(question, stream=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    parser.add_argument(
        "--menu", action="store_true", help="Ask about a three-course meal instead."
    )
    args = parser.parse_args()
    question = "Which coconut soup uses galangal, and when should I add the lime juice?"
    if args.menu:
        question = "Plan a three-course dinner using coconut milk. Give a cooking sequence and a shopping list."

    db_url = os.getenv("COOKBOOK_DB_URL")
    if not db_url:
        parser.error(
            "Set COOKBOOK_DB_URL to a disposable PostgreSQL database with pgvector."
        )

    from agno.vectordb.pgvector import PgVector, SearchType

    with ExitStack() as cleanup:
        # Give each search its own table. Clean up only tables created by this run.
        def index(search_type: SearchType) -> Knowledge:
            db = PgVector(
                table_name=f"recipe_{search_type.value}_{uuid4().hex}",
                db_url=db_url,
                search_type=search_type,
            )
            if db.exists():
                raise RuntimeError("Expected a new recipe table")
            knowledge = Knowledge(vector_db=db, max_results=3 if args.menu else 1)
            cleanup.callback(db.drop)
            return knowledge

        semantic = index(SearchType.vector)
        hybrid = index(SearchType.hybrid)

        vector_reader = Agent(
            name="Vector Reader",
            model="openai:gpt-6.1-terra",
            role="Search by meaning. Describe the dishes that match and cite each recipe.",
            knowledge=semantic,
        )
        hybrid_reader = Agent(
            name="Hybrid Reader",
            model="openai:gpt-6.1-terra",
            role="Search for the exact ingredients and dish names. Cite each recipe.",
            knowledge=hybrid,
        )
        reviewer = Agent(
            name="Reviewer",
            model="openai:gpt-6.1-terra",
            role="Compare the two sets of results and flag any unsupported steps.",
        )
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            role="Write cooking instructions from the reviewed evidence and cite the recipes.",
        )
        team = Team(
            name="Recipe Search",
            model="openai:gpt-6.1-terra",
            members=[vector_reader, hybrid_reader, reviewer, writer],
            instructions="""\
Ask both readers to search the recipe collection independently.
Send their results to the Reviewer. Pass the checked recipes to the Writer.
Mention any differences between the two searches.
""",
            show_members_responses=True,
        )
        if args.use_async:
            asyncio.run(run_async(team, semantic, hybrid, question))
        else:
            semantic.insert_many(RECIPES)
            hybrid.insert_many(RECIPES)
            team.print_response(question, stream=True)


if __name__ == "__main__":
    main()
