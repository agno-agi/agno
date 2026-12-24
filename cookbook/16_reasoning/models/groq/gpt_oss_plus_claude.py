"""Use GPT-OSS on Groq for reasoning and Claude for the answer."""

from agno.agent import Agent
from agno.models.anthropic import Claude

if __name__ == "__main__":
    from agno.models.groq import Groq

    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        reasoning_model=Groq(
            id="openai/gpt-oss-120b",
            max_tokens=1024,
            request_params={"reasoning_effort": "medium", "include_reasoning": True},
        ),
    )
    agent.print_response(
        "Which decimal is larger, 9.11 or 9.9? Show the comparison using hundredths.",
        stream=True,
    )
