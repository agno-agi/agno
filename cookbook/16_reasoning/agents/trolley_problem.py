"""Contrast two ethical frameworks for the trolley problem."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "A runaway trolley will hit five people unless you divert it onto a track with "
        "one person. Draw the two choices in ASCII, then compare the utilitarian and "
        "duty-based arguments.",
        stream=True,
    )
