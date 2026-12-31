"""Prove the sum of the first n odd numbers by induction."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Prove by induction that the sum of the first n odd numbers is n squared for "
        "every positive integer n. Illustrate the inductive step with n = 4.",
        stream=True,
    )
