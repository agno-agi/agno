"""Look up a published MCP tool on the server card and call it over HTTP."""

import argparse
import os

import httpx
from agno.db.in_memory import InMemoryDb
from agno.os import AgentOS, MCPConfig


def order_status(order_id: str) -> str:
    """Find the delivery status of a sample order."""
    orders = {"A101": "Out for delivery", "A102": "Arrives Friday"}
    return orders.get(order_id, "Unknown order")


agent_os = AgentOS(
    id="mcp-inspect-os",
    db=InMemoryDb(),
    mcp=MCPConfig(tools=[order_status], default_tools=False),
    telemetry=False,
)
app = agent_os.get_app()


def inspect(client: httpx.Client, order_id: str) -> None:
    card = client.get("/mcp/server-card")
    card.raise_for_status()
    for tool in card.json()["tools"]:
        if tool["name"] == "order_status":
            print("Required inputs:", tool["inputSchema"]["required"])
            break
    else:
        raise RuntimeError("Start inspect_tools.py on port 7777 first.")

    response = client.post(
        "/mcp/server/tools/order_status/run",
        json={"arguments": {"order_id": order_id}},
    )
    response.raise_for_status()
    result = response.json()
    text = result["content"][0]["text"]
    if result["isError"]:
        raise RuntimeError(text)
    print(f"{order_id}: {text}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--client", action="store_true", help="Call the running server."
    )
    parser.add_argument("--order", default="A101")
    args = parser.parse_args()
    if args.client:
        url = os.getenv("AGENTOS_URL", "http://127.0.0.1:7777")
        with httpx.Client(base_url=url, timeout=30) as client:
            inspect(client, args.order)
    else:
        agent_os.serve(app=app, host="127.0.0.1", port=7777)
