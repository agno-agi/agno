"""Compare two documentation pages using Gemini's URL context tool."""

from agno.agent import Agent
from agno.models.google import Gemini

url_agent = Agent(
    name="URL Context Agent",
    model=Gemini(id="gemini-3.1-pro-preview", url_context=True),
    instructions="""\
Read both pages and cite each one in your comparison.
Say which page you could not read if either is unavailable.
""",
)

if __name__ == "__main__":
    url_agent.print_response(
        "Compare the Agent and Team examples at "
        "https://docs.agno.com/agents/overview and "
        "https://docs.agno.com/teams/overview. When is a team useful?",
        stream=True,
    )
