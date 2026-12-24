"""Use reasoning tools with Vercel v0 to check market data."""

from agno.agent import Agent
from agno.models.vercel import V0
from agno.tools.reasoning import ReasoningTools
from agno.tools.websearch import WebSearchTools

instructions = """\
Use the tools to check each figure before drawing a conclusion.
Label the date and source of the data and flag missing values.
"""

if __name__ == "__main__":
    agent = Agent(
        model=V0(id="v0-1.0-md"),
        tools=[
            ReasoningTools(add_instructions=True, add_few_shot=True),
            WebSearchTools(),
        ],
        instructions=instructions,
    )
    agent.print_response(
        "Summarize TSLA's latest quarterly earnings. Include figures and sources.",
        stream=True,
    )
