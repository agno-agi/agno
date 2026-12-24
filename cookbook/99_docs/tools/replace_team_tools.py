"""Replace a team's calculator with two lookups for a fictional stock."""

from agno.agent import Agent
from agno.team import Team
from agno.tools.calculator import CalculatorTools


def quote() -> str:
    """Read the sample quote for Pine Books."""
    return "Pine Books last traded at $12."


def availability() -> str:
    """Read the number of shares available in the sample."""
    return "The sample has 40 shares of Pine Books available."


reporter = Agent(
    name="Reporter",
    model="openai:gpt-6.1-terra",
    instructions="Write one sentence using only the supplied price and share count.",
)
team = Team(
    model="openai:gpt-6.1-terra",
    members=[reporter],
    tools=[CalculatorTools()],
    instructions="""\
Look up the sample price and available shares with your own tools.
Send both facts to the reporter and return the sentence.
""",
)

if __name__ == "__main__":
    team.set_tools([quote, availability])
    team.print_response("Summarize the sample for Pine Books.", stream=True)
