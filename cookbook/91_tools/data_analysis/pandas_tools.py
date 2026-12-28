"""Calculate revenue with PandasTools and find the largest individual sale."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.tools.pandas import PandasTools

    sales = PandasTools()
    data = {
        "date": ["Jan 1", "Jan 2", "Jan 3", "Jan 4", "Jan 5"],
        "product": ["Widget A", "Widget B", "Widget A", "Widget C", "Widget B"],
        "quantity": [10, 15, 8, 12, 20],
        "price_cents": [999, 1599, 999, 1299, 1599],
    }
    name = sales.create_pandas_dataframe("sales", "DataFrame", {"data": data})
    if name != "sales":
        raise RuntimeError(name)
    frame = sales.dataframes[name]
    frame["revenue_cents"] = frame["quantity"] * frame["price_cents"]

    # Choose the operation here so the agent can only inspect sample rows.
    def recent_sales() -> str:
        """Return the five sample sales with per-row revenue in cents."""
        return sales.run_dataframe_operation("sales", "head", {"n": 5})

    print(recent_sales())
    agent = Agent(model="openai:gpt-6.1-terra", tools=[recent_sales])
    result = agent.run(
        "Use recent_sales to find the largest individual sale. "
        "Give the date, product and revenue in dollars."
    )
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped the sales lookup.")
    print(result.content)
