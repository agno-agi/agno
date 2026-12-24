"""Have a team check a workshop booking against a shared note."""

from agno.agent import Agent
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.team import Team
from agno.tools.knowledge import KnowledgeTools
from agno.vectordb.qdrant import Qdrant

if __name__ == "__main__":
    notes = Knowledge(
        vector_db=Qdrant(
            collection="workshop",
            location=":memory:",
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        )
    )
    notes.insert(
        name="Workshop booking",
        text_content="The Cedar room holds 18 people. The Oak room holds 30. "
        "Both have a projector, but only Cedar has a whiteboard.",
    )

    planner = Agent(
        name="Planner",
        model="openai:gpt-6.1-terra",
        role="Choose a room from the supplied notes and suggest a workaround if needed.",
    )
    reviewer = Agent(
        name="Reviewer",
        model="openai:gpt-6.1-terra",
        role="Check the proposal against the room capacities and equipment list.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[planner, reviewer],
        tools=[KnowledgeTools(knowledge=notes)],
        instructions="""\
Search the booking notes and send the requirements and notes to the planner.
Ask the reviewer to check the plan against the same notes before answering.
""",
        show_members_responses=True,
    )
    team.print_response(
        "We need a projector and a whiteboard for 24 people. What should we book?",
        stream=True,
    )
