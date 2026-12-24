"""Use GPT-OSS on Groq for reasoning and Claude for the answer."""

from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.models.groq import Groq

if __name__ == "__main__":
    agent = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        reasoning_model=Groq(
            id="openai/gpt-oss-120b", temperature=0.6, max_tokens=1024, top_p=0.95
        ),
    )
    agent.print_response(
        "Which decimal is larger, 9.11 or 9.9? Show the comparison using hundredths.",
        stream=True,
    )
