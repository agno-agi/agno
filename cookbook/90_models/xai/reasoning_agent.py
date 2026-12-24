"""Combine reasoning tools and Yahoo Finance to analyze Tesla with xAI."""

from agno.agent import Agent
from agno.models.xai import xAI
from agno.tools.reasoning import ReasoningTools
from agno.tools.yfinance import YFinanceTools

if __name__ == "__main__":
    reasoning_agent = Agent(
        model=xAI(id="grok-3-beta"),
        tools=[
            ReasoningTools(add_instructions=True, add_few_shot=True),
            YFinanceTools(),
        ],
        instructions="""\
Use tables to display data.
Only output the report, no other text.
""",
    )

    reasoning_agent.print_response(
        "Write a report on TSLA", stream=True, show_full_reasoning=True
    )
