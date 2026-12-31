"""Publish a Studio agent with a named learning machine, then detach it."""

import argparse
import json
from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine
from agno.learn.config import LearningMode, UserMemoryConfig
from agno.models.openai import OpenAIResponses
from agno.os.utils import get_agent_by_id
from agno.registry import Registry
from agno.tools.studio import StudioTools


def demo(db: SqliteDb, run_agent: bool) -> None:
    # The registry takes a model instance. Both machines use the deployer's choice.
    model = OpenAIResponses(id="gpt-6.1-terra")
    shared = LearningMachine(
        name="shared-brain",
        namespace="shared",
        model=model,
        db=db,
        user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
        entity_memory=True,
    )
    research = LearningMachine(
        name="research-brain",
        namespace="research",
        model=model,
        db=db,
        user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
        entity_memory=True,
    )
    registry = Registry(models=[model], dbs=[db], learning=[shared, research])
    studio = StudioTools(registry=registry, db=db, default_model_id=model.id)

    for row in json.loads(studio.list_learning())["data"]["learning"]:
        print(row["name"], row["namespace"], row["model_id"], row["stores"])

    def publish(component_id: str, name: str, **options) -> Agent:
        result = json.loads(
            studio.create_agent(
                name=name,
                component_id=component_id,
                instructions="""\
Remember the user's preferences.
Use them to tailor future answers.
""",
                model_id=model.id,
                publish=True,
                **options,
            )
        )
        if not result["ok"]:
            raise RuntimeError(result["error"]["message"])
        record = db.get_config(component_id=component_id, version=1)
        if not record:
            raise RuntimeError(f"No stored version for {component_id}")
        print(name, "stored learning", record["config"].get("learning"))

        agent = get_agent_by_id(component_id, agents=None, db=db, registry=registry)
        if not isinstance(agent, Agent):
            raise RuntimeError(f"Could not load {component_id} as an agent.")
        agent.initialize_agent()
        return agent

    agent = publish("profile-coach", "Profile Coach", learning_name="shared-brain")
    view = json.loads(studio.get_component("profile-coach"))["data"]
    print("Named machine", view["learning_name"])

    refused = json.loads(
        studio.create_agent(
            name="Unknown machine",
            instructions="Take notes.",
            learning_name="undeclared",
        )
    )
    print("Undeclared machine", refused["error"]["code"])

    print("Uses the registered machine", agent.learning_machine is shared)
    print("Storage", type(shared.db).__name__)
    for user_id in ("ash", None):
        tools = shared.get_tools(user_id=user_id, agent_id=agent.id)
        print("Learning tools for", user_id, sorted(tool.__name__ for tool in tools))

    if run_agent:
        agent.print_response(
            "My name is Ash and I prefer short answers.", user_id="ash", stream=True
        )

    # Compare a named reference with the default machine on the component's own database.
    notes = publish("note-taker", "Note Taker", enable_learning=True)
    machine = notes.learning_machine
    if machine is None:
        raise RuntimeError("The default learning machine was not initialized.")
    print("Default stores", sorted(machine.stores))

    edited = json.loads(
        studio.edit_agent("profile-coach", learning_name="", publish=True)
    )
    latest = db.get_config(
        component_id="profile-coach", version=edited["data"]["version"]
    )
    if not latest:
        raise RuntimeError("Could not load the edited coach.")
    print("Learning after detach", latest["config"].get("learning"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", action="store_true", help="Also make a paid OpenAI request as Ash."
    )
    args = parser.parse_args()
    with (
        TemporaryDirectory() as folder,
        closing(
            SqliteDb(id="registry-learning-db", db_file=f"{folder}/studio.db")
        ) as db,
    ):
        demo(db, args.run)
