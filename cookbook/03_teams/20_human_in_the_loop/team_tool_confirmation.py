"""Review the team leader's own tool call for a simulated staging release."""

from agno.agent import Agent
from agno.team import Team
from agno.tools import tool


@tool(requires_confirmation=True)
def stage_release(service: str, environment: str) -> str:
    """Simulate a release to a staging environment."""
    return f"Simulation only. Deployed {service} to {environment}."


if __name__ == "__main__":
    reviewer = Agent(
        id="reviewer",
        name="Readiness Reviewer",
        model="openai:gpt-6.1-terra",
        role="Summarize the supplied release checks when asked.",
    )
    team = Team(
        name="Release Team",
        model="openai:gpt-6.1-terra",
        members=[reviewer],
        tools=[stage_release],
        instructions="""\
Use your own stage_release tool for the sample deployment.
The reviewer can explain checks but cannot deploy. Respect a rejection without retrying.
""",
    )

    result = team.run(
        "The sample tests passed. Simulate deploying the auth service to staging."
    )
    if result.is_paused:
        for requirement in result.active_requirements:
            call = requirement.tool_execution
            if not requirement.needs_confirmation or not call:
                raise RuntimeError("Expected a tool confirmation.")
            print("Team leader", call.tool_name, call.tool_args)
            if input("Approve the leader's simulation? [y/N] ").strip().lower() == "y":
                requirement.confirm()
                print("Approved.")
            else:
                requirement.reject(note="The reviewer declined the staging release.")
                print("Declined.")
        result = team.continue_run(result)
    else:
        print("No pause requested.")

    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)
