"""Turn a pilot result into a brief using a research team and a writing team."""

from agno.agent import Agent
from agno.team import Team

researcher = Agent(
    name="Researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Extract the measurements and the sample size from the pilot notes.",
)
analyst = Agent(
    name="Analyst",
    id="analyst",
    model="openai:gpt-6.1-terra",
    role="Check what can be concluded from the measurements.",
)

research = Team(
    name="Research team",
    id="research",
    model="openai:gpt-6.1-terra",
    members=[researcher, analyst],
    instructions="""\
Ask Researcher for the measurements, then give them to Analyst.
Return the findings with one limitation of the pilot.
""",
)

writer = Agent(
    name="Writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Write a short recommendation for an engineering lead.",
)
editor = Agent(
    name="Editor",
    id="editor",
    model="openai:gpt-6.1-terra",
    role="Check that the recommendation includes the pilot limitations.",
)

writing = Team(
    name="Writing team",
    id="writing",
    model="openai:gpt-6.1-terra",
    members=[writer, editor],
    instructions="""\
Give the findings to Writer and the draft to Editor.
Return the edited recommendation.
""",
)

program = Team(
    name="Pilot review",
    model="openai:gpt-6.1-terra",
    members=[research, writing],
    instructions="""\
Give the pilot notes to the Research team first.
Pass the findings to the Writing team and return its brief.
""",
    show_members_responses=True,
)


if __name__ == "__main__":
    program.print_response(
        "Should we expand our coding assistant pilot? Eight volunteers reviewed "
        "20 changes in a median of 15 minutes, down from 19 minutes the previous week. "
        "We did not measure defects.",
        stream=True,
    )
