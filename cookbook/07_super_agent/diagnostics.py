"""Inspect the health of a local AgentOS without calling a model."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager


def main() -> None:
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "os.db"))
        agent_os = AgentOS(
            db=db,
            manager=OSManager(
                access_docs=False,
                required_env=("OPENAI_API_KEY",),
                model=OpenAIResponses(id="gpt-6.1-terra"),
            ),
            telemetry=False,
        )

        report = agent_os.run_diagnostics()
        print("Diagnostics:", report.status)
        print(json.dumps(report.to_dict(), indent=2))


if __name__ == "__main__":
    main()
