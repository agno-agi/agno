"""Use a separate model to write an itinerary from the team's research."""

from agno.agent import Agent
from agno.team import Team
from agno.tools.websearch import WebSearchTools

planner = Agent(
    name="Planner",
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools()],
    role="Search for two nearby Paris sights and find their official visitor pages.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[planner],
    instructions="Ask the planner to find two stops and their visitor links.",
    output_model="openai:gpt-5-mini",
    output_model_prompt="""\
Turn the planner's findings into a short walking itinerary.
List each stop with its visitor link and give one tip for the walk.
""",
)

if __name__ == "__main__":
    team.print_response("Plan a summer morning near the Louvre.", stream=True)
