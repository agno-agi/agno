"""Give Super Agent a calculator so it can build and run a budget helper."""

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.registry import Registry
from agno.tools.calculator import CalculatorTools
from agno.workflow.functions import csv_to_markdown_table, extract_json, json_to_csv
from fastapi import FastAPI


def app() -> FastAPI:
    # Choose what the builder can use in new agents and workflows.
    registry = Registry(
        models=[OpenAIResponses(id="gpt-6.1-terra")],
        tools=[CalculatorTools()],
        functions=[extract_json, json_to_csv, csv_to_markdown_table],
    )

    agent_os = AgentOS(
        name="Manager builds agents",
        db=SqliteDb(db_file="tmp/manager_builds.db"),
        registry=registry,
        # Use the first model in the registry for the manager too.
        manager=OSManager(access_docs=False),
    )
    return agent_os.get_app()


if __name__ == "__main__":
    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
