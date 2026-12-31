"""Fill in a team leader's operating context from two dependencies."""

from agno.agent import Agent
from agno.team import Team

if __name__ == "__main__":
    assistant = Agent(
        name="Coordinator",
        model="openai:gpt-6.1-terra",
        role="Suggest a review owner and a deadline for an extension request.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[assistant],
        additional_context="The requester is a {role} in {region}. Address them directly.",
        dependencies={"role": "support lead", "region": "EMEA"},
        resolve_in_context=True,
        instructions="""\
Ask Coordinator for an owner and a proposed timeline.
Write an internal update for the requester's role and region.
""",
    )
    result = team.run(
        "A partner wants an extra week to submit paperwork. What should I do next?"
    )
    result.raise_for_status()
    print(result.content)
