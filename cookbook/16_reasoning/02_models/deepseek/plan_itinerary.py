"""Build a road trip around driving and rest constraints."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Plan a one-day drive from Los Angeles to Las Vegas with a lunch stop and "
        "breaks at least every two hours. Show how the time budget adds up.",
        stream=True,
    )
