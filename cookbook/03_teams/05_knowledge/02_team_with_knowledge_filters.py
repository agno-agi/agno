"""Limit team searches to a candidate selected in code."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team


def main() -> None:
    from agno.vectordb.lancedb import LanceDb

    with TemporaryDirectory() as directory:
        profiles = Knowledge(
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
            knowledge_filters={"candidate": "Jordan Mitchell"},
            instructions="""\
Search the selected profile and summarize the candidate's experience.
Give the matching experience to the Interviewer and include their question.
""",
        )
        team.print_response(
            "What has the selected candidate worked on? Suggest an interview question.",
            stream=True,
        )


if __name__ == "__main__":
    main()
