"""Check who may change a sample preference before delegation and at the tool."""

from typing import Any, Callable

from agno.agent import Agent
from agno.run import RunContext
from agno.team import Team, TeamMode

# A local demonstration only. The application supplies the signed-in user's ID.
permissions = {"editor": {"reader", "writer"}, "viewer": {"reader"}}
preferences = {"editor": "weekly", "viewer": "monthly"}


def require_access(run_context: RunContext, member_id: str) -> str:
    user = run_context.user_id
    if not user or member_id not in permissions.get(user, set()):
        raise PermissionError("This account cannot perform that action.")
    return user


def check_delegation(
    function_name: str,
    function_call: Callable,
    arguments: dict[str, Any],
    run_context: RunContext,
):
    """Gate the delegation before the selected member runs."""
    if function_name == "delegate_task_to_member":
        try:
            require_access(run_context, arguments["member_id"])
        except PermissionError:
            return "Access denied. The requested member was not called."
    return function_call(**arguments)


def read_schedule(run_context: RunContext) -> str:
    """Read the signed-in user's digest schedule."""
    return preferences[require_access(run_context, "reader")]


def switch_to_daily(run_context: RunContext) -> str:
    """Set the signed-in user's digest schedule to daily."""
    user = require_access(run_context, "writer")
    preferences[user] = "daily"
    return preferences[user]


if __name__ == "__main__":
    reader = Agent(
        name="Reader",
        id="reader",
        model="openai:gpt-6.1-terra",
        role="Read the schedule with read_schedule.",
        tools=[read_schedule],
    )
    writer = Agent(
        name="Writer",
        id="writer",
        model="openai:gpt-6.1-terra",
        role="Change the schedule with switch_to_daily.",
        tools=[switch_to_daily],
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[reader, writer],
        mode=TeamMode.route,
        tool_hooks=[check_delegation],
        instructions="""\
Route questions to Reader and changes to Writer.
If a request is denied, report the denial without retrying.
""",
    )
    for user_id in ("editor", "viewer"):
        print(user_id, "before:", preferences[user_id])
        team.print_response(
            "What is my digest schedule?", user_id=user_id, session_id=user_id
        )
        team.print_response(
            "Switch my digest to daily.", user_id=user_id, session_id=user_id
        )
        print(user_id, "after:", preferences[user_id])
