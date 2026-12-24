"""Use reasoning tools with Claude to check market data."""

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.tools.reasoning import ReasoningTools
from agno.tools.websearch import WebSearchTools

instructions = """\
Use the tools to check each figure before drawing a conclusion.
Label the date and source of the data and flag missing values.
"""

if __name__ == "__main__":
    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        tools=[
            ReasoningTools(add_instructions=True),
            WebSearchTools(enable_news=False),
        ],
        instructions=instructions,
    )
    agent.print_response(
        "Compare NVDA, AMD, INTC and TSM in a table. Which business differences matter "
        "when comparing their most recent quarterly reports?",
        stream=True,
    )
