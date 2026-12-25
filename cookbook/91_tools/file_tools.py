"""Search a temporary project with a read-only set of file tools."""

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools.file import DEFAULT_EXCLUDE_PATTERNS, FileTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--show", choices=["project", "packages", "all"], default="project"
    )
    args = parser.parse_args()

    with TemporaryDirectory() as folder:
        root = Path(folder)
        writer = FileTools(base_dir=root, include_tools=["save_file"])
        writer.save_file("Use Python for the reports.\n", "README.md")
        writer.save_file("quarter,amount\nQ1,100\n", "reports/q1.csv")
        writer.save_file("quarter,amount\nQ2,200\n", "reports/q2.csv")
        writer.save_file("Python sample package version 1.2\n", ".venv/version.txt")
        writer.save_file("ref: refs/heads/main\n", ".git/HEAD")

        # Filters affect listings and searches. They do not block direct reads.
        excluded = list(DEFAULT_EXCLUDE_PATTERNS)
        if args.show == "packages":
            excluded.remove(".venv")
        elif args.show == "all":
            excluded = []

        reader = FileTools(
            base_dir=root,
            include_tools=["list_files", "read_file", "search_files", "search_content"],
            exclude_patterns=excluded,
        )
        print("Project entries:", reader.list_files())
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[reader],
            instructions="""\
List the reports directory and read each CSV file there.
Use search_content to find mentions of Python anywhere in the project.
Cite each matching path.
""",
        )
        result = agent.run(
            "How did the amount change from Q1 to Q2? Where is Python mentioned?"
        )
        result.raise_for_status()
        if not result.tools:
            raise RuntimeError("The agent skipped the file lookup.")
        print(result.content)
