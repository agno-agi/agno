"""Compare synchronous and asynchronous GPT-OSS replies through LiteLLM."""

import asyncio

from agno.agent import Agent


async def compare_async(agent: Agent, question: str) -> None:
    print("Async")
    await agent.aprint_response(question)
    print("Async streaming")
    await agent.aprint_response(question, stream=True)


if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    agent = Agent(model=LiteLLM(id="huggingface/openai/gpt-oss-120b", top_p=0.95))
    question = (
        "Recommend two books about the meaning of life. Give one reason for each."
    )

    print("Sync")
    agent.print_response(question)
    print("Streaming")
    agent.print_response(question, stream=True)
    asyncio.run(compare_async(agent, question))
