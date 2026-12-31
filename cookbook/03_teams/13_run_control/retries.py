"""Retry a team run with increasing delays after transient failures."""

from agno.agent import Agent
from agno.team import Team

writer = Agent(
    name="Writer",
    role="Write short notices for library visitors.",
    model="openai:gpt-6.1-terra",
)
editor = Agent(
    name="Editor",
    role="Check that the notice gives the closing time and the alternative entrance.",
    model="openai:gpt-6.1-terra",
)
team = Team(
    members=[writer, editor],
    model="openai:gpt-6.1-terra",
    instructions="""\
Ask Writer to draft a notice and Editor to check it against the details.
Return the corrected notice in two sentences.
""",
    retries=3,
    delay_between_retries=1,
    exponential_backoff=True,
)

if __name__ == "__main__":
    response = team.run(
        "The main entrance closes at 3 pm on Friday. Use the garden entrance until 6 pm."
    )
    response.raise_for_status()
    print(response.content)
