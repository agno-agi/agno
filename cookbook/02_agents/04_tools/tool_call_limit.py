"""See which delivery question an agent can answer with a single tool call."""

from agno.agent import Agent


def order_status(order_id: str) -> str:
    """Look up the state of a sample order."""
    print("Checking order status")
    return "Shipped" if order_id == "A12" else "Unknown order"


def delivery_date(order_id: str) -> str:
    """Look up the delivery date of a sample order."""
    print("Checking delivery date")
    return "Friday" if order_id == "A12" else "Unknown order"


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[order_status, delivery_date],
        tool_call_limit=1,
        instructions="""\
Check order status first. If it shipped, look up the delivery date next.
Report only confirmed details and say what you could not check.
""",
    )
    agent.print_response("Has A12 shipped? When will it arrive?", stream=True)
