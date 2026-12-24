"""Show how Super Agent describes a registered agent using its manifest."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.os.config import AgentOSConfig, Manifest
from agno.tools.studio_runner import StudioRunnerTools


def main() -> None:
    model = OpenAIResponses(id="gpt-6.1-terra")
    daily_brief = Agent(id="daily-brief", name="Daily Brief", model=model)
    description = "Summarize the day's agent framework and model releases."
    with TemporaryDirectory() as directory:
        agent_os = AgentOS(
            db=SqliteDb(db_file=str(Path(directory) / "os.db")),
            agents=[daily_brief],
            manager=OSManager(model=model, access_docs=False),
            config=AgentOSConfig(
                manifest={"daily-brief": Manifest(description=description)}
            ),
            telemetry=False,
        )
        if agent_os.manager is None:
            raise RuntimeError("Super Agent is disabled.")
        runner = next(
            tool
            for tool in agent_os.manager.tools
            if isinstance(tool, StudioRunnerTools)
        )
        listing = json.loads(runner.list_agents())
        print("Agent description:", daily_brief.description)
        print("Super Agent sees:")
        print(json.dumps(listing, indent=2))


if __name__ == "__main__":
    main()
