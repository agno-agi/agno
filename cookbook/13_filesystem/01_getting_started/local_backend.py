"""Write a note and a record to a fresh directory and inspect the files on disk."""

from pathlib import Path
from uuid import uuid4

from agno.agent import Agent
from agno.fs import FileSystem
from agno.fs.local import LocalFileSystem

if __name__ == "__main__":
    directory = f"tmp/agent_fs_local_{uuid4().hex}"

    fs = FileSystem(LocalFileSystem(root=directory))

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[fs.tools()],
        instructions=f"""\
You are a note-keeping assistant.
{fs.instructions()}
""",
    )

    agent.print_response(
        "Record two things: write 'Summarized the onboarding doc. The migration "
        "timeline is the key risk to flag' to notes/summary.md, and append "
        "'https://example.com/a' to seen/2026-07-24.md."
    )

    print("on-disk tree under " + directory + ":")
    root = Path(directory)
    for path in sorted(root.rglob("*")):
        if path.is_file():
            print("  " + path.relative_to(root).as_posix())
