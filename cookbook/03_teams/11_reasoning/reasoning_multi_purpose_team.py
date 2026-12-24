"""Reason about a workshop budget with a researcher, a calculator and a writer."""

import argparse
import asyncio
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team
from agno.tools.calculator import CalculatorTools
from agno.tools.knowledge import KnowledgeTools
from agno.tools.reasoning import ReasoningTools


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        policy = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="workshops",
                search_type=SearchType.hybrid,
            ),
        )
        policy.insert(
            name="Workshop policy",
            text_content="Each participant uses 3 credits per workshop. Instructors attend for free.",
        )
        researcher = Agent(
            name="Researcher",
            model="openai:gpt-6.1-terra",
            role="Search the workshop policy and quote the relevant rules.",
            tools=[KnowledgeTools(knowledge=policy)],
        )
        calculator = Agent(
            name="Calculator",
            model="openai:gpt-6.1-terra",
            role="Use the calculator to work out the total cost in credits.",
            tools=[CalculatorTools()],
        )
        writer = Agent(
            name="Writer",
            model="openai:gpt-6.1-terra",
            role="Turn the policy and calculation into a short note for the organizer.",
        )
        team = Team(
            name="Workshop Planning",
            model="openai:gpt-6.1-terra",
            members=[researcher, calculator, writer],
            tools=[ReasoningTools(add_instructions=True)],
            instructions="""\
Ask the Researcher for the rules before sending the numbers to the Calculator.
Check who counts toward the total. Give the Writer the result and the policy.
""",
            share_member_interactions=True,
            show_members_responses=True,
        )
        question = "How many credits do we need for a workshop with 12 participants and 2 instructors?"
        if args.use_async:
            asyncio.run(team.aprint_response(question, stream=True))
        else:
            team.print_response(question, stream=True)


if __name__ == "__main__":
    main()
