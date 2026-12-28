"""Trace a sample order lookup with MLflow autologging."""

import os


def order_status(order_id: str) -> str:
    """Look up the shipping status of a sample order."""
    return {"A42": "Shipped on Tuesday"}.get(order_id, "Unknown order")


if __name__ == "__main__":
    import mlflow
    from agno.agent import Agent

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000"))
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "Agno Agent"))
    mlflow.agno.autolog()

    agent = Agent(
        name="Order support",
        model="openai:gpt-6.1-terra",
        tools=[order_status],
    )
    response = agent.run("Use order_status to check order A42. When did it ship?")
    response.raise_for_status()
    print(response.content)
