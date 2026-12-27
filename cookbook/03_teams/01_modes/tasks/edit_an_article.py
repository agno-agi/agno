"""Hand an outline to a writer and the resulting draft to an editor."""

from agno.agent import Agent
from agno.team import Team, TeamMode

planner = Agent(
    name="Planner",
    id="planner",
    model="openai:gpt-6.1-terra",
    role="Outline a short article in three points.",
)
writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Turn the outline into a draft with a concrete example.",
)
editor = Agent(
    name="Editor",
    id="editor",
    model="openai:gpt-6.1-terra",
    role="Trim the draft to 120 words and explain any jargon.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[planner, writer, editor],
    max_iterations=6,
    instructions="""\
Create and execute an outline task for Planner first.
Then create a writing task with the outline and have Writer draft the article.
Pass that draft to Editor in a new task. Return the edited article.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "Explain when a small team might choose a monolith over microservices.",
        stream=True,
    )
