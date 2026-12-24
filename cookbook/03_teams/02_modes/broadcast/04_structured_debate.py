"""Ask Claude and OpenAI to debate one proposal and return a structured verdict."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from pydantic import BaseModel


class Verdict(BaseModel):
    argument_for: str
    argument_against: str
    common_ground: str
    verdict: str


proponent = Agent(
    name="Proponent",
    id="proponent",
    model="anthropic:claude-opus-4-6",
    role="Argue for the proposal and include one concrete benefit.",
)
opponent = Agent(
    name="Opponent",
    id="opponent",
    model="openai:gpt-6.1-terra",
    role="Argue against the proposal and identify one cost.",
)

team = Team(
    mode=TeamMode.broadcast,
    model="anthropic:claude-sonnet-4-6",
    members=[proponent, opponent],
    determine_input_for_members=False,
    output_schema=Verdict,
    instructions="""\
Broadcast the proposition to both debaters.
Compare their best arguments, then give a verdict with a reason.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    response = team.run(
        "Should a remote team reserve one day a week for meetings and leave the "
        "other four free?"
    )
    if not isinstance(response.content, Verdict):
        raise RuntimeError(f"Expected a Verdict, received {response.content}")
    print(response.content.model_dump_json(indent=2))
