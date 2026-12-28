"""Trace a sample shipping lookup with LangWatch and OpenInference."""


def order_status(order_id: str) -> str:
    """Look up the shipping status of a sample order."""
    return {"A42": "Shipped on Tuesday"}.get(order_id, "Unknown order")


if __name__ == "__main__":
    import langwatch
    from agno.agent import Agent
    from openinference.instrumentation.agno import AgnoInstrumentor

    langwatch.setup(instrumentors=[AgnoInstrumentor()])
    agent = Agent(
        name="Order support",
        model="openai:gpt-6.1-terra",
        tools=[order_status],
    )
    response = agent.run("Use order_status to check order A42. When did it ship?")
    response.raise_for_status()
    print(response.content)
