"""Pair a DeepSeek reasoning model with GPT-OSS to compare two decimals."""

from agno.agent import Agent
from agno.models.groq import Groq

if __name__ == "__main__":
    reasoning_agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        reasoning_model=Groq(
            id="deepseek-r1-distill-llama-70b",
            temperature=0.6,
            max_tokens=1024,
            top_p=0.95,
        ),
    )

    reasoning_agent.print_response("Is 9.11 bigger or 9.9?", stream=True)
