"""Discover a registered model, then publish a draft agent in the local catalog."""

import argparse
import os
from uuid import uuid4

import httpx
import uvicorn
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS
from agno.registry import Registry
from agno.tools.calculator import CalculatorTools
from fastapi import FastAPI

PORT = int(os.getenv("PORT", "7777"))
BASE_URL = os.getenv("AGENT_OS_BASE_URL", f"http://127.0.0.1:{PORT}")
MODEL_ID = "gpt-6.1-terra"


def app() -> FastAPI:
    db = SqliteDb(id="registry-components-db", db_file="tmp/registry_components.db")
    registry = Registry(
        models=[OpenAIResponses(id=MODEL_ID)],
        tools=[CalculatorTools()],
        dbs=[db],
    )
    agent_os = AgentOS(
        id="registry-components-os",
        registry=registry,
        db=db,
        telemetry=False,
    )
    return agent_os.get_app()


def publish_agent(client: httpx.Client) -> None:
    config = client.get("/config")
    config.raise_for_status()
    if config.json()["os_id"] != "registry-components-os":
        raise RuntimeError("Start registry_and_components.py first.")

    response = client.get("/registry", params={"resource_type": "model"})
    response.raise_for_status()
    models = [item["name"] for item in response.json()["data"]]
    print("Registered models:", models)
    if MODEL_ID not in models:
        raise RuntimeError(f"Register {MODEL_ID} on the server before publishing.")

    agent = Agent(
        id=f"catalog-{uuid4().hex[:8]}",
        name="Catalog Guide",
        model=f"openai:{MODEL_ID}",
        instructions="Explain catalog entries in a single sentence.",
    )
    draft = client.post(
        "/components",
        json={
            "component_id": agent.id,
            "component_type": "agent",
            "name": agent.name,
            "config": agent.to_dict(),
            "stage": "draft",
        },
    )
    draft.raise_for_status()
    component = draft.json()
    print("Draft created:", component["component_id"])

    # A new component starts with version 1. Publishing makes it the current version.
    path = f"/components/{component['component_id']}/configs"
    client.patch(f"{path}/1", json={"stage": "published"}).raise_for_status()
    current = client.get(f"{path}/current")
    current.raise_for_status()
    version = current.json()
    print(f"Current version: {version['version']} ({version['stage']})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Publish a sample agent to the running server.",
    )
    if parser.parse_args().demo:
        with httpx.Client(base_url=BASE_URL, timeout=60) as client:
            publish_agent(client)
    else:
        uvicorn.run(app, factory=True, host="127.0.0.1", port=PORT)
