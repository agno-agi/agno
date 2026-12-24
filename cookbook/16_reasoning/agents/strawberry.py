"""Compare two async responses against a known letter count."""

import asyncio

from agno.agent import Agent
from agno.models.deepseek import DeepSeek


async def main() -> None:
    direct = Agent(model="openai:gpt-6.1-terra")
    assisted = Agent(
        model="openai:gpt-6.1-terra", reasoning_model=DeepSeek(id="deepseek-v4-flash")
    )
    word = "strawberry"
    question = f"How many times does the letter r appear in {word}?"
    print("Direct answer")
    await direct.aprint_response(question, stream=True)
    print("With a DeepSeek reasoning pass")
    await assisted.aprint_response(question, stream=True)
    print("Expected count:", word.count("r"))


if __name__ == "__main__":
    asyncio.run(main())
