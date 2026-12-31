"""Turn a list of commits into release notes in two steps."""

from agno.agent import Agent
from agno.workflow import Step, Workflow

reviewer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Read the commit messages and list only changes that users will notice.
Leave out changes to internal tooling and tests.
""",
)

writer = Agent(
    model="openai:gpt-6.1-terra",
    instructions="""\
Turn the selected changes into short release notes.
Write one sentence per change explaining what the reader can now do.
""",
)

release_notes = Workflow(
    name="Release Notes",
    steps=[
        Step(name="Select changes", agent=reviewer),
        Step(name="Write release notes", agent=writer),
    ],
)

if __name__ == "__main__":
    release_notes.print_response(
        input="""\
Add CSV export to the reports page
Refactor the test fixtures
Fix search for names containing accents
""",
        stream=True,
    )
