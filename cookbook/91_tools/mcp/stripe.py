"""List a few sample products with a restricted Stripe test key."""

import asyncio
import os

from agno.agent import Agent
from agno.tools.mcp import MCPTools


async def main() -> None:
    key = os.getenv("STRIPE_API_KEY", "")
    if not key.startswith("rk_test_"):
        raise SystemExit(
            "Set STRIPE_API_KEY to a restricted test key with product read access."
        )

    async with MCPTools(
        transport="streamable-http",
        url="https://mcp.stripe.com",
        headers={"Authorization": f"Bearer {key}"},
        include_tools=["list_products"],
        timeout_seconds=20,
    ) as stripe:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[stripe],
            tool_call_limit=1,
            instructions="""Use list_products once. Return only product names and IDs.
If the catalog is empty, say so.""",
        )
        result = await agent.arun(
            "Which products are in my test catalog? Show up to three."
        )
        result.raise_for_status()
        if not result.tools or result.tools[0].tool_call_error:
            raise SystemExit(
                "No successful tool call. Check the product read permission."
            )
        print(result.content)


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY before running this example.")
    asyncio.run(main())
