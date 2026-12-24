"""Write workshop notes and read them back from a temporary directory."""

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools.local_file_system import LocalFileSystemTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-only", action="store_true", help="Give the agent only the write tool."
    )
    args = parser.parse_args()

    with TemporaryDirectory() as folder:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[
                LocalFileSystemTools(
                    target_directory=folder, enable_read_file=not args.write_only
                )
            ],
            instructions="""\
Save the notes as workshop.txt using the write tool.
If the read tool is available, read the file back and summarize it.
Otherwise, report whether the write succeeded.
""",
        )
        agent.print_response(
            "Maya will book the room by Tuesday. Luis will send the agenda on Wednesday.",
            stream=True,
        )

        notes = Path(folder) / "workshop.txt"
        if not notes.is_file():
            raise SystemExit("No workshop.txt was created.")
        print("Saved text before the temporary folder closes:")
        print(notes.read_text(encoding="utf-8"))
