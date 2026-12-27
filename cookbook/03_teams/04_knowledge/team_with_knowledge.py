"""Combine a local project note with a public source found by a team member."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team


def main() -> None:
    from agno.tools.websearch import WebSearchTools
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="project_notes",
                search_type=SearchType.hybrid,
            ),
        )
        knowledge.insert(
            name="Support pilot",
            text_content=(
                "Our support pilot uses an Agno team. A triage agent classifies "
                "each ticket before a specialist prepares the response."
            ),
        )

        researcher = Agent(
            name="Web Researcher",
            role="Find official Agno documentation and cite the URL.",
            model="openai:gpt-6.1-terra",
            tools=[WebSearchTools()],
        )
        team = Team(
            name="Project Guides",
            model="openai:gpt-6.1-terra",
            members=[researcher],
            knowledge=knowledge,
            instructions="""\
Search the project notes for how the support pilot works.
Ask the Web Researcher to find the Agno documentation on teams.
Keep the pilot details separate from the public documentation and cite both.
""",
            show_members_responses=True,
        )
        team.print_response(
            "Explain how our support pilot uses an Agno team. Where can I read more?",
            stream=True,
        )


if __name__ == "__main__":
    main()
