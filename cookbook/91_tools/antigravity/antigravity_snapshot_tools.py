"""Download a snapshot of a new Antigravity workspace and list its files."""

import json
import tarfile
from itertools import islice
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile, TemporaryDirectory

from agno.agent import Agent
from agno.tools.antigravity import AntigravityTools

if __name__ == "__main__":
    tools = AntigravityTools()
    # Both calls share the environment ID through the agent's session state.
    agent = Agent(session_state={})
    reply = tools.run_antigravity_task(
        agent=agent,
        task=(
            "Create /workspace/notes.txt with three ideas for a garden workshop. "
            "Summarize them in /workspace/summary.md. Report the two file names."
        ),
    )
    if not agent.session_state or not agent.session_state.get("antigravity_env_id"):
        raise RuntimeError(
            "The task returned no workspace. Check Managed Agents access."
        )
    print(reply)

    with TemporaryDirectory() as directory:
        archive = Path(directory) / "workspace.tar"
        result = tools.download_antigravity_environment_snapshot(
            environment_id="current",
            output_path=str(archive),
            agent=agent,
        )
        status = json.loads(result)
        if status["status"] != "ok":
            raise RuntimeError(status["message"])

        # Preview the archive without extracting remote files.
        with tarfile.open(archive) as snapshot:
            for member in islice(snapshot, 10):
                print(repr(member.name))

        with (
            archive.open("rb") as source,
            NamedTemporaryFile(
                prefix="workspace-", suffix=".tar", delete=False
            ) as output,
        ):
            copyfileobj(source, output)
        print("Saved snapshot:", output.name)
