"""Set prompts and data labels in Python and inspect them with --demo."""

import argparse
import os

import httpx
from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.os.config import (
    AgentOSConfig,
    DatabaseConfig,
    Manifest,
    MemoryConfig,
    MemoryDomainConfig,
    SessionConfig,
    SessionDomainConfig,
)

BASE_URL = os.getenv("AGENT_OS_BASE_URL", "http://127.0.0.1:7777")
AGENT_ID = "operations-agent"
DB_ID = "os-config-db"

db = SqliteDb(
    id=DB_ID,
    db_file="tmp/os_config.db",
)

operations_agent = Agent(
    id=AGENT_ID,
    name="Operations Agent",
    model="openai:gpt-6.1-terra",
    db=db,
    instructions="""Summarize the operational issue in plain language.
List the next steps and flag any missing information.""",
    add_history_to_context=True,
    num_history_runs=3,
    update_memory_on_run=True,
)

os_config = AgentOSConfig(
    manifest={
        AGENT_ID: Manifest(
            description="Answers operational questions and summarizes next steps.",
            labels=["operations", "production"],
            quick_prompts=[
                "Summarize the current operational priorities.",
                "Turn these notes into an action plan.",
                "What should I investigate first?",
            ],
        )
    },
    session=SessionConfig(
        dbs=[
            DatabaseConfig(
                db_id=DB_ID,
                domain_config=SessionDomainConfig(
                    display_name="Operations conversations"
                ),
            )
        ]
    ),
    memory=MemoryConfig(
        dbs=[
            DatabaseConfig(
                db_id=DB_ID,
                domain_config=MemoryDomainConfig(display_name="Operations preferences"),
            )
        ]
    ),
)

agent_os = AgentOS(
    id="python-config-os",
    description="AgentOS configured with Python objects.",
    db=db,
    agents=[operations_agent],
    config=os_config,
)
app = agent_os.get_app()


def show_rendered_config(client: httpx.Client) -> None:
    """Read the labels, prompts and registered models from a running server."""
    response = client.get("/config")
    response.raise_for_status()
    config = response.json()
    manifest = config["manifest"][AGENT_ID]
    print("AgentOS", config["os_id"])
    for model in config["available_models"]:
        print("Model", model["provider"], model["id"])
    print("Labels", manifest["labels"])
    print("Quick prompts", manifest["quick_prompts"])
    for section in ("session", "memory"):
        for database in config[section]["dbs"]:
            print(section, database["domain_config"]["display_name"], database["db_id"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo", action="store_true", help="Read /config from the running example."
    )
    if parser.parse_args().demo:
        with httpx.Client(base_url=BASE_URL, timeout=10) as client:
            show_rendered_config(client)
    else:
        agent_os.serve(app=app, host="127.0.0.1", port=7777)
