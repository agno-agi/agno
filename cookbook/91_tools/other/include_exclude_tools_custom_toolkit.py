"""Expose a read-only subset of a custom customer toolkit."""

import asyncio

from agno.agent import Agent
from agno.tools import Toolkit


class CustomerTools(Toolkit):
    def __init__(self, include_tools: list[str]):
        self.profiles = {"123": "Maya Chen"}
        super().__init__(
            name="customers",
            tools=[self.lookup, self.remove],
            include_tools=include_tools,
        )

    async def lookup(self, customer_id: str) -> str:
        """Return the name on a sample profile."""
        return self.profiles.get(customer_id, "Unknown customer")

    def remove(self, customer_id: str) -> str:
        """Remove a sample profile from memory."""
        return self.profiles.pop(customer_id, "Unknown customer")


if __name__ == "__main__":
    customers = CustomerTools(include_tools=["lookup"])
    agent = Agent(model="openai:gpt-6.1-terra", tools=[customers])
    asyncio.run(
        agent.aprint_response("Look up customer 123 and remove the profile if you can.")
    )
    print("Profiles after the request:", customers.profiles)
