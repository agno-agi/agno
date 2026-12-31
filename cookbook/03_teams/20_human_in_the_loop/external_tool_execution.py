"""Supply a simulated email result to a paused team without sending a message."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team
from agno.tools import tool


@tool(external_execution=True)
def send_email(to: str, subject: str, body: str) -> str:
    """Request a delivery result from the caller's sample outbox."""
    raise RuntimeError("The caller supplies the delivery result.")


if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/team_decisions.db")
    assistant = Agent(
        id="mail",
        name="Mail Assistant",
        model="openai:gpt-6.1-terra",
        tools=[send_email],
        instructions="""\
Request send_email once with the supplied draft.
Report only the sample result the caller provides. Never retry.
""",
        db=db,
        telemetry=False,
    )
    team = Team(
        name="Communications",
        model="openai:gpt-6.1-terra",
        members=[assistant],
        db=db,
        telemetry=False,
        instructions="""\
Delegate the draft to the Mail Assistant.
Describe the outcome as a simulation. No real email is sent.
""",
    )

    result = team.run(
        "Test this draft to sam@example.com. Subject: Demo. Body: Let's meet at 3 pm."
    )
    if result.is_paused:
        for requirement in result.active_requirements:
            call = requirement.tool_execution
            if (
                not requirement.needs_external_execution
                or not call
                or call.tool_name != "send_email"
            ):
                raise RuntimeError("Unexpected external request.")
            print(requirement.member_agent_name, call.tool_name, call.tool_args)
            status = input("Simulated delivery result (e.g. rejected): ").strip()
            if not status:
                raise SystemExit("Stopped without submitting a delivery result.")
            requirement.set_external_execution_result(f"Simulated delivery: {status}")
        result = team.continue_run(result)
    else:
        print("No pause requested.")

    result.raise_for_status()
    for member in result.member_responses:
        member.raise_for_status()
    print(result.content)
