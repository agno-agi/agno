"""Give a support agent the account lookup from an earlier step in one run."""

from agno.agent import Agent
from agno.team import Team


def get_user_profile() -> str:
    """Read a fictional subscription and the support code."""
    return "Annual plan. Renewal is on June 3. Support code ALPINE-42."


profile = Agent(
    name="Profile",
    id="profile",
    model="openai:gpt-6.1-terra",
    role="Call get_user_profile and return the full sample profile.",
    tools=[get_user_profile],
)
billing = Agent(
    name="Billing",
    id="billing",
    model="openai:gpt-6.1-terra",
    role="Read the profile specialist's answer and explain renewal details. Include the support code.",
)

team = Team(
    name="Account support",
    model="openai:gpt-6.1-terra",
    members=[profile, billing],
    share_member_interactions=True,
    show_members_responses=True,
    instructions="""\
Ask Profile for the account first. Wait for the answer before asking Billing.
Give Billing just the original question. Billing can see the profile through the shared interaction.
Return the billing answer.
""",
)


if __name__ == "__main__":
    team.print_response(
        "When does my plan renew and what support code should I use?", stream=True
    )
