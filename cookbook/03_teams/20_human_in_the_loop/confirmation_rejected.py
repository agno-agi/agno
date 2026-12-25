"""Decline a member's request to remove a fictional account."""

from agno.agent import Agent
from agno.team import Team
from agno.tools import tool


@tool(requires_confirmation=True)
def remove_account(username: str) -> str:
    """Simulate removing a test account."""
    return f"Simulation only. Removed {username}."


if __name__ == "__main__":
    assistant = Agent(
        id="accounts",
        name="Account Assistant",
        model="openai:gpt-6.1-terra",
        tools=[remove_account],
        instructions="""\
Call remove_account once for a removal request.
Respect a rejection and explain the reason without trying again.
""",
    )
    team = Team(
        name="Support",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        instructions="""\
Delegate account removal to the Account Assistant.
Report its decision. Never retry a rejected request.
""",
    )

    result = team.run("Remove the demo-editor account from the sample directory.")
    if result.is_paused:
        for requirement in result.active_requirements:
            call = requirement.tool_execution
            if not requirement.needs_confirmation or not call:
                raise RuntimeError("Expected a tool confirmation.")
            print(requirement.member_agent_name, call.tool_name, call.tool_args)
            reason = "Only a manager can approve an account removal."
            requirement.reject(note=reason)
            print("Declined.", reason)
        result = team.continue_run(result)
    else:
        print("No pause requested.")

    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)
