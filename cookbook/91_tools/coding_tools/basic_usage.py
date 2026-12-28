"""Let a coding agent find the test command in a sample project's README."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools.coding import CodingTools

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        project = Path(folder)
        (project / "README.md").write_text(
            "# Workshop planner\n\nRun the tests with `python -m pytest tests/`.\n",
            encoding="utf-8",
        )
        tools = CodingTools(
            base_dir=project,
            enable_ls=True,
            enable_edit_file=False,
            enable_write_file=False,
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[tools],
            instructions="""\
List the files with ls and read README.md with read_file.
Quote the documented test command without running it.
""",
        )
        reply = agent.run("How do I run this project's tests?")
        reply.raise_for_status()
        print(reply.content)
