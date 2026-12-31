"""Check a decimal comparison using a separate DeepSeek reasoning pass."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Which decimal is larger, 9.11 or 9.9? Show the comparison using hundredths.",
        stream=True,
    )
