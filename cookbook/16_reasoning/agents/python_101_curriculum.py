"""Fit a Python curriculum around a small final project."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Plan four one-hour Python 101 lessons for beginners. End with a working quiz "
        "game and show where each prerequisite is taught.",
        stream=True,
    )
