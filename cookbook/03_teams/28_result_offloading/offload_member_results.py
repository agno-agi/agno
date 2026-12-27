"""Compare a short answer and a full inventory in the team leader’s messages."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.offload import ResultStore
from agno.run.agent import RunOutput
from agno.run.team import TeamRunOutput
from agno.team import Team
from agno.tools import tool


def read_deployment_log(service: str) -> str:
    """Read the full deployment log for one service.

    Args:
        service: The service name.

    Returns:
        str: The log, one line per event.
    """
    lines = []
    for i in range(1, 1501):
        status = "ERROR connection refused" if i == 1180 else "ok"
        lines.append(
            f"{service} event {i:05d} worker-{i % 7} latency={i % 250}ms {status}"
        )
    return "\n".join(lines)


# Return the original inventory without asking the model to reproduce 1,200 lines.
@tool(stop_after_tool_call=True)
def list_platform_components() -> str:
    """List every component running on the platform.

    Returns:
        str: One component per line, with its owner and version.
    """
    return "\n".join(
        f"component-{i:04d} owner=team-{i % 9} version=1.{i % 40}.{i % 12}"
        for i in range(1, 1201)
    )


def show_answer(output: TeamRunOutput) -> None:
    output.raise_for_status()
    print(output.content)
    for message in output.messages or []:
        if message.role == "tool" and message.tool_name == "delegate_task_to_member":
            text = str(message.content or "")
            kind = "preview" if text.startswith("<result id=") else "inline"
            print(f"Leader received {len(text)} characters ({kind})")
    for response in output.member_responses:
        if isinstance(response, RunOutput):
            print(
                f"Caller received {len(str(response.content or ''))} characters from {response.agent_name}"
            )


if __name__ == "__main__":
    engineer = Agent(
        name="Platform Engineer",
        id="platform-engineer",
        role="Read deployment logs and quote the failed event.",
        model="openai:gpt-6.1-terra",
        tools=[read_deployment_log],
        instructions="Search the stored log for ERROR and return just that line.",
    )
    builder = Agent(
        name="Platform Builder",
        id="platform-builder",
        role="Return the full inventory with list_platform_components.",
        model="openai:gpt-6.1-terra",
        tools=[list_platform_components],
    )
    team = Team(
        name="Platform Team",
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        members=[engineer, builder],
        offload_tool_results=ResultStore(threshold_chars=1500, preview_lines=3),
        instructions="""\
Delegate each request to the named member.
If the answer is stored, use search_result to find the requested line.
""",
    )
    session_id = "platform"
    show_answer(
        team.run(
            "Ask the platform engineer which deployment event failed for checkout.",
            session_id=session_id,
        )
    )
    show_answer(
        team.run(
            "Ask the platform builder for the full inventory. Who owns component-1133 and which version is it?",
            session_id=session_id,
        )
    )

    if team.result_store:
        print("Stored results")
        for ref in team.result_store.live_ids(session_id):
            print(ref.tool_name, ref.result_id, ref.line_count, "lines")
