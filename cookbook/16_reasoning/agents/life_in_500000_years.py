"""Build a short story around a change to life on Earth."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Write a 200-word story about life on Earth in 500,000 years. Pick one "
        "environmental change and show two consequences of that change through the "
        "protagonist's day.",
        stream=True,
    )
