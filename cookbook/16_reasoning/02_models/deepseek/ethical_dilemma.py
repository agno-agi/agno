"""Weigh two options when the brakes fail."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "A train with failed brakes can either continue toward five workers or switch "
        "tracks toward one worker. Compare the arguments for both choices and describe "
        "what assumptions matter.",
        stream=True,
    )
