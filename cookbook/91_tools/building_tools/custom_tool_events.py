"""Display a customer lookup event as soon as an async tool yields it."""

import asyncio
from dataclasses import dataclass

from agno.agent import Agent
from agno.run.agent import CustomEvent, RunContentEvent, RunErrorEvent
from agno.tools import tool


@dataclass
class CustomerProfileEvent(CustomEvent):
    customer_id: int = 0
    customer_name: str = ""
    customer_email: str = ""


@tool
async def get_customer_profile(customer_id: int):
    """Look up a fictional customer and emit the matching profile."""
    if customer_id == 123:
        yield CustomerProfileEvent(
            customer_id=customer_id,
            customer_name="Ada Green",
            customer_email="ada@example.com",
        )
    else:
        yield "No customer found."


async def main() -> None:
    agent = Agent(model="openai:gpt-6.1-terra", tools=[get_customer_profile])
    received_profile = False
    async for event in agent.arun(
        "Look up customer 123 and tell me their name.", stream=True, stream_events=True
    ):
        if isinstance(event, CustomerProfileEvent):
            received_profile = True
            print(
                f"Profile {event.customer_id}: {event.customer_name} ({event.customer_email})"
            )
        elif isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
    print()
    if not received_profile:
        raise RuntimeError(
            "No profile event arrived. Check the customer ID and tool call."
        )


if __name__ == "__main__":
    asyncio.run(main())
