"""Attach a sample user and session to an async run in The Context Company."""

import asyncio


def order_status(order_id: str) -> str:
    """Look up the shipping status of a sample order."""
    return {"A42": "Shipped on Tuesday"}.get(order_id, "Unknown order")


async def main() -> None:
    from contextcompany.agno import instrument_agno

    instrument_agno()

    from agno.agent import Agent
    from openinference.instrumentation import using_attributes

    with using_attributes(
        session_id="session-123",
        user_id="user-123",
        metadata={
            "tcc.sessionId": "session-123",
            "tcc.conversational": "true",
            "tcc.agent": "Order support",
            "tcc.userId": "user-123",
            "tcc.orgId": "org-456",
            "environment": "demo",
        },
    ):
        agent = Agent(
            name="Order support",
            model="openai:gpt-6.1-terra",
            tools=[order_status],
        )
        response = await agent.arun(
            "Use order_status to check order A42. When did it ship?"
        )
        response.raise_for_status()
        print(response.content)


if __name__ == "__main__":
    asyncio.run(main())
