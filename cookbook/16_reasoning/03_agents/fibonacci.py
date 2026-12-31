"""Plan and check a Fibonacci generator."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Outline the steps to write a Python function that returns the first n "
        "Fibonacci numbers starting at 0. Verify the output for n = 0, 1 and 7.",
        stream=True,
    )
