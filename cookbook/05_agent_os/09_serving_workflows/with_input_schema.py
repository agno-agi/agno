"""Read a served workflow's input schema with --demo, without running a model."""

import argparse
import os

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.workflow import Step, Workflow
from fastapi import FastAPI
from pydantic import BaseModel, Field

WORKFLOW_ID = "research-brief-workflow"


class ResearchBrief(BaseModel):
    """Structured inputs rendered as fields by an AgentOS client."""

    topic: str = Field(description="Topic to investigate")
    focus_areas: list[str] = Field(description="Specific areas to cover")
    target_audience: str = Field(description="Who will read the research")
    sources_required: int = Field(
        default=3,
        ge=1,
        description="Minimum number of sources to consider",
    )


def app() -> FastAPI:
    db = SqliteDb(id="workflow-input-schema-db", db_file="tmp/workflow_input_schema.db")
    researcher = Agent(
        id="schema-research-agent",
        name="Schema Research Agent",
        model="openai:gpt-6.1-terra",
        instructions="""\
Propose a research plan for the audience and focus areas in the brief.
Suggest where to find the requested number of sources. Do not invent citations.""",
    )
    workflow = Workflow(
        id=WORKFLOW_ID,
        name="Research Brief Workflow",
        description="Create a plan from a structured research brief.",
        db=db,
        input_schema=ResearchBrief,
        steps=[Step(name="Create Research Plan", agent=researcher)],
    )
    return AgentOS(
        id="workflow-input-schema-os", db=db, workflows=[workflow], telemetry=False
    ).get_app()


def show_input_schema() -> None:
    base_url = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
    with httpx.Client(base_url=base_url, timeout=30) as client:
        health = client.get("/health")
        health.raise_for_status()
        response = client.get(f"/workflows/{WORKFLOW_ID}")
        response.raise_for_status()
        schema = response.json()["input_schema"]
    print("Workflow input:", schema["title"])
    for name, field in schema["properties"].items():
        requirement = (
            "required"
            if name in schema.get("required", [])
            else f"default {field.get('default')}"
        )
        print(f"{name} ({requirement}): {field['description']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo", action="store_true", help="Call a running server on port 7777."
    )
    if parser.parse_args().demo:
        show_input_schema()
    else:
        uvicorn.run(app(), host="127.0.0.1", port=7777)
