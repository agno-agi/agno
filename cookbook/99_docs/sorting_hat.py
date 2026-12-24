"""Ask an agent to suggest a folder structure for three sample files."""

from pathlib import Path

from agno.agent import Agent
from agno.tools.workspace import Workspace

folder = Path(__file__).parent / "sample_files"

sorting_hat = Agent(
    name="Sorting Hat",
    model="openai:gpt-6.1-terra",
    tools=[Workspace(root=folder, allowed=["list", "read", "search"])],
    instructions="""\
Inspect the files and group them by what they are about.
Show a proposed folder tree with each file in exactly one place.
Briefly explain why you chose those folders.
""",
)

if __name__ == "__main__":
    sorting_hat.print_response("How would you organize these files?", stream=True)
