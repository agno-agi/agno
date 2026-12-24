"""Give a dispatcher permission to run a local Studio component."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.registry import Registry
from agno.tools.studio import StudioTools
from agno.tools.studio_runner import StudioRunnerTools


def main(directory: str) -> None:
    db = SqliteDb(id="studio-runner-db", db_file=str(Path(directory) / "studio.db"))
    registry = Registry(
        name="Runner Registry",
        models=[OpenAIResponses(id="gpt-6.1-terra")],
        dbs=[db],
    )

    builder = StudioTools(registry=registry, db=db, default_model_id="gpt-6.1-terra")
    created = json.loads(
        builder.create_agent(
            name="Haiku Writer",
            instructions="Answer with a single haiku.",
            model_id="gpt-6.1-terra",
            publish=True,
        )
    )
    if not created["ok"]:
        raise RuntimeError(f"create_agent failed: {created['error']['code']}")

    dispatcher = Agent(
        name="Dispatcher",
        model="openai:gpt-6.1-terra",
        tools=[StudioRunnerTools(registry=registry, db=db)],
        instructions="""List the available agents and run the one that fits the request.
Relay its answer or explain why it could not run.""",
        db=db,
    )
    response = dispatcher.run("Have the haiku writer produce a haiku about databases.")
    response.raise_for_status()
    print("Dispatcher tools", [call.tool_name for call in response.tools or []])
    print(response.content)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        main(directory)
