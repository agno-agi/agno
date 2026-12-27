"""Follow a support case through three teams and inspect each delegation."""

from uuid import uuid4

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.run.team import TeamRunOutput
from agno.team import Team, TeamMode


def show_delegations(result: TeamRunOutput, depth: int = 0) -> None:
    for member in result.member_responses or []:
        member.raise_for_status()
        if isinstance(member, TeamRunOutput):
            task = member.input.input_content if member.input else ""
            if isinstance(task, list) and task:
                task = getattr(task[-1], "content", "")
            print("  " * depth, member.team_name, task if isinstance(task, str) else "")
            show_delegations(member, depth + 1)
        else:
            print("  " * depth, member.agent_name)


if __name__ == "__main__":
    from agno.models.openai import OpenAIResponses

    database = Agent(
        id="database",
        name="Database Expert",
        model="openai:gpt-6.1-terra",
        role="Investigate slow database queries.",
    )
    security = Agent(
        id="security",
        name="Security Expert",
        model="openai:gpt-6.1-terra",
        role="Investigate access problems.",
    )
    experts = Team(
        id="experts",
        name="Expert Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[database, security],
        role="Investigate issues that need a database or security specialist.",
        add_history_to_context=True,
        instructions="""\
Consult the Database Expert on slow queries and the Security Expert on access.
Use the measurements in the task. Separate facts from possible causes.
""",
    )
    technician = Agent(
        name="Technical Support",
        model="openai:gpt-6.1-terra",
        role="Help with routine troubleshooting.",
    )
    escalation = Team(
        id="escalation",
        name="Escalation Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[technician, experts],
        role="Manage escalated cases and follow-ups.",
        add_history_to_context=True,
        instructions="""\
Forward database cases to the Expert Team. Include the relevant measurements
from your own case history when asking the experts to compare timings.
""",
    )
    triage = Agent(
        name="Triage",
        model="openai:gpt-6.1-terra",
        role="Classify new requests.",
    )
    support = Team(
        name="Support Team",
        model=OpenAIResponses(id="gpt-6.1-terra", store=False),
        members=[triage, escalation],
        db=SqliteDb(db_file="tmp/nested_team_deep_history.db"),
        add_history_to_context=True,
        mode=TeamMode.route,
        instructions="""\
Route database cases and follow-ups to the Escalation Team.
Forward only the latest message.
""",
    )

    session_id = uuid4().hex
    for update in (
        "Case 82: database queries take 12 seconds after the latest release.",
        "Case 82: rolling back brought latency down to 200 milliseconds.",
        "Case 82: ask the experts to compare both timings and suggest a next check.",
    ):
        result = support.run(update, session_id=session_id)
        result.raise_for_status()
        show_delegations(result)
        print(result.content)
