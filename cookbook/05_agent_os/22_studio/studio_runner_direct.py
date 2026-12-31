"""Run a published agent and see why a tool-backed agent needs its registry."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.registry import Registry
from agno.tools.calculator import CalculatorTools
from agno.tools.studio import StudioTools
from agno.tools.studio_runner import StudioRunnerTools


def main(directory: str) -> None:
    db = SqliteDb(
        id="studio-runner-direct-db", db_file=str(Path(directory) / "studio.db")
    )
    registry = Registry(
        name="Direct Runner Registry",
        models=[OpenAIResponses(id="gpt-6.1-terra")],
        tools=[CalculatorTools()],
        dbs=[db],
    )

    builder = StudioTools(registry=registry, db=db, default_model_id="gpt-6.1-terra")

    def publish(
        name: str, instructions: str, tool_names: list[str] | None = None
    ) -> None:
        result = json.loads(
            builder.create_agent(
                name=name,
                instructions=instructions,
                model_id="gpt-6.1-terra",
                tool_names=tool_names,
                publish=True,
            )
        )
        if not result["ok"]:
            raise RuntimeError(f"create_agent failed: {result['error']['code']}")

    publish("Greeter", "Greet the user in one short sentence.")
    publish(
        "Calculator Agent", "Solve arithmetic with the calculator tool.", ["calculator"]
    )
    runner = StudioRunnerTools(registry=registry, db=db)
    listing = json.loads(runner.list_agents())
    for row in listing["agents"]:
        print("Published", row["id"], row["name"])

    greeting = json.loads(runner.run_agent("greeter", "Hello there."))
    if greeting.get("error"):
        raise RuntimeError(greeting["error"])
    print("Greeter", greeting["content"])

    # Rebuilding without the registry would silently leave out the calculator.
    without_registry = StudioRunnerTools(db=db)
    refusal = json.loads(
        without_registry.run_agent("calculator-agent", "What is 2 + 2?")
    )
    print("Without the registry", refusal.get("error") or refusal.get("content"))


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        main(directory)
