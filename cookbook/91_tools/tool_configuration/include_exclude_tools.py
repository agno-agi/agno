"""Limit an agent to web search and basic arithmetic."""

import asyncio

from agno.agent import Agent
from agno.tools.calculator import CalculatorTools
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    calculator = CalculatorTools(
        exclude_tools=["exponentiate", "factorial", "is_prime", "square_root"],
    )
    search = WebSearchTools(include_tools=["web_search"])
    print("Available tools:", *calculator.functions, *search.functions)
    agent = Agent(model="openai:gpt-6.1-terra", tools=[calculator, search])
    asyncio.run(
        agent.aprint_response(
            "Search for the official marathon distance in kilometers. "
            "Use the calculator to find the distance of a half marathon and cite your source."
        )
    )
