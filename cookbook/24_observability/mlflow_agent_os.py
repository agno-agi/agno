"""Serve an Agno documentation assistant locally with MLflow autologging."""

import os

from fastapi import FastAPI


def create_app() -> FastAPI:
    if not os.getenv("OS_SECURITY_KEY", "").strip():
        raise RuntimeError("Set OS_SECURITY_KEY before starting the local demo.")

    import mlflow
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.models.anthropic import Claude
    from agno.os import AgentOS
    from agno.tools.mcp import MCPTools

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000"))
    mlflow.set_experiment(os.getenv("MLFLOW_EXPERIMENT_NAME", "Agno Agent"))
    mlflow.agno.autolog()

    db = SqliteDb(db_file="tmp/mlflow_assist.db")
    assistant = Agent(
        id="agno-assist",
        name="Agno Assist",
        model=Claude(id="claude-sonnet-4-6"),
        db=db,
        tools=[MCPTools(url="https://docs.agno.com/mcp")],
        instructions="""Search the Agno docs before answering.
Cite the documentation URL for each recommendation.""",
    )
    return AgentOS(
        agents=[assistant],
        db=db,
        tracing=True,
        telemetry=False,
        cors_allowed_origins=["http://localhost:3000"],
    ).get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app, factory=True, host="127.0.0.1", port=8000)
