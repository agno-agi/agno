"""Give an agent three file tools and inspect the summary it writes."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools.workspace import Workspace

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "README.md").write_text(
            "# Map workshop\nMeet in Cedar Hall at 10 am.\n"
            "Bring a pencil. We provide paper and maps.\n",
            encoding="utf-8",
        )

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[Workspace(root, allowed=["read", "write", "list"])],
        )
        run = agent.run(
            "Read README.md and write a two-line reminder to NOTES.md. "
            "Then list the files and report their names."
        )
        run.raise_for_status()
        print(run.content)
        notes = root / "NOTES.md"
        if not notes.is_file():
            raise RuntimeError("The agent did not write NOTES.md.")
        print("NOTES.md")
        print(notes.read_text(encoding="utf-8"))
