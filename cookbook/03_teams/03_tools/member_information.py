"""Ask the team leader to inspect member roles before routing an issue."""

from agno.agent import Agent
from agno.team import Team

if __name__ == "__main__":
    technical = Agent(
        name="Technical analyst",
        id="technical",
        role="Investigate mobile app bugs and help reproduce them.",
        model="openai:gpt-6.1-terra",
    )
    billing = Agent(
        name="Billing specialist",
        id="billing",
        role="Handle questions about invoices and payment disputes.",
        model="openai:gpt-6.1-terra",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[technical, billing],
        get_member_information_tool=True,
        instructions="""\
Use get_member_information to check the team's roles.
For each issue, name the right specialist and explain why.
""",
    )
    result = team.run("Who handles a disputed payment and a bug in the mobile app?")
    result.raise_for_status()
    print("Tools called:", [call.tool_name for call in result.tools or []])
    print(result.content)
