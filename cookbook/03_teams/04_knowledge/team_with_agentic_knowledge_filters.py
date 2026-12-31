"""Let the team select a metadata filter from a question about a candidate."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.knowledge.knowledge import Knowledge
from agno.team import Team


def main() -> None:
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as directory:
        profiles = Knowledge(
            # The team discovers available filter keys from the content catalog.
            content_db=InMemoryDb(),
            vector_db=LanceDb(uri=directory, table_name="profiles"),
        )
        profiles.insert(
            text_content="Jordan Mitchell built data pipelines for a retailer.",
            metadata={"candidate": "Jordan Mitchell"},
        )
        profiles.insert(
            text_content="Taylor Brooks designed a mobile payments app.",
            metadata={"candidate": "Taylor Brooks"},
        )

        interviewer = Agent(
            name="Interviewer",
            role="Write one interview question based on the experience provided.",
            model="openai:gpt-6.1-terra",
        )
        team = Team(
            name="Interview Planning",
            model="openai:gpt-6.1-terra",
            members=[interviewer],
            knowledge=profiles,
            enable_agentic_knowledge_filters=True,
            instructions="""\
Search the profiles with the candidate filter set to the full name in the request.
Give the matching experience to the Interviewer and include their question.
""",
        )
        team.print_response(
            "What has Taylor Brooks worked on? Suggest an interview question.",
            stream=True,
        )


if __name__ == "__main__":
    main()
