"""Weigh competing explanations for the Treaty of Versailles."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Which two factors most influenced the terms of the Treaty of Versailles in "
        "1919? Give evidence for each and one alternative explanation.",
        stream=True,
    )
