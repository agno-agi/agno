"""Compare sync, streaming and async LiteLLM calls to a local pricing tool."""

import asyncio

from agno.agent import Agent


def ticket_price() -> int:
    """Return the current price of one workshop ticket in dollars."""
    return 24


if __name__ == "__main__":
    from agno.models.litellm import LiteLLM

    agent = Agent(
        model=LiteLLM(id="openai/gpt-6.1-terra", temperature=None, top_p=None),
        tools=[ticket_price],
    )
    question = "Look up the workshop ticket price. How much do three tickets cost?"

    print("Sync")
    agent.print_response(question)

    print("Streaming")
    agent.print_response(question, stream=True)

    print("Async")
    asyncio.run(agent.aprint_response(question))
