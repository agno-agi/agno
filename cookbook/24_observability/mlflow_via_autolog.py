"""
MLflow Via Autolog
==================

Demonstrates tracing an Agno agent with MLflow's built-in autolog integration.

Requirements:
    pip install mlflow agno

Start MLflow:
    mlflow server --host 127.0.0.1 --port 5000

Then open http://127.0.0.1:5000 to view traces.

NOTE: You can also configure the tracking URI and experiment via environment
variables instead of calling the Python APIs:

    export MLFLOW_TRACKING_URI="http://127.0.0.1:5000"
    export MLFLOW_EXPERIMENT_NAME="Agno Agent"
"""

if __name__ == "__main__":
    import mlflow
    from agno.agent import Agent
    from agno.tools.yfinance import YFinanceTools

    # Point MLflow at a running tracking server
    mlflow.set_tracking_uri("http://127.0.0.1:5000")
    mlflow.set_experiment("Agno Agent")

    # Enable MLflow tracing for Agno
    mlflow.agno.autolog()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[YFinanceTools()],
        instructions="Use tables to display data. Don't include any other text.",
    )
    agent.print_response("What is the stock price of Apple?", stream=False)
