"""Answer a delivery question from a sample order record."""

from agno.agent import Agent


def lookup_order(order_id: str) -> str:
    """Return the delivery status for an order ID."""
    orders = {"ORD-123": "Shipped. Delivery is scheduled for Friday."}
    return orders.get(order_id, "Unknown order ID.")


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[lookup_order],
        instructions="""\
Look up the order before giving a delivery date.
If the order is missing, ask the customer to check the ID.
""",
    )
    agent.print_response("When will order ORD-123 arrive?", stream=True)
