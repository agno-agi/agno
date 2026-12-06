"""``get_tool_calls`` must return the newest call first, including calls made in the same run.

Regression test for #12105: runs are walked newest-first, but the tool calls of a single
run were appended oldest-first, so asking for the N latest calls could return an older
call ahead of a newer one from the same run (save a title, then revise it in one request).
"""

from __future__ import annotations

from typing import Any, Dict, List

from agno.models.message import Message
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.session.agent import AgentSession
from agno.session.team import TeamSession


def _tool_call(call_id: str) -> Dict[str, Any]:
    return {"id": call_id, "type": "function", "function": {"name": "save_title", "arguments": "{}"}}


def _assistant_message(call_id: str) -> Message:
    return Message(role="assistant", content="", tool_calls=[_tool_call(call_id)])


def _agent_session(*runs: RunOutput) -> AgentSession:
    return AgentSession(session_id="session-1", agent_id="agent-1", runs=list(runs))


def _team_session(*runs: TeamRunOutput) -> TeamSession:
    return TeamSession(session_id="session-1", team_id="team-1", runs=list(runs))


def _ids(tool_calls: List[Dict[str, Any]]) -> List[str]:
    return [tool_call["id"] for tool_call in tool_calls]


def test_agent_newest_call_first_within_a_single_run():
    """Two calls in one run (save title, then revise it) come back newest first."""
    run = RunOutput(
        run_id="run-1",
        agent_id="agent-1",
        status=RunStatus.completed,
        messages=[_assistant_message("call-save"), _assistant_message("call-revise")],
    )

    session = _agent_session(run)

    assert _ids(session.get_tool_calls()) == ["call-revise", "call-save"]
    assert _ids(session.get_tool_calls(num_calls=1)) == ["call-revise"]
    assert _ids(session.get_tool_calls(num_calls=2)) == ["call-revise", "call-save"]


def test_agent_newest_call_first_within_a_single_message():
    """Parallel calls of one assistant message are ordered newest first too."""
    run = RunOutput(
        run_id="run-1",
        agent_id="agent-1",
        status=RunStatus.completed,
        messages=[
            Message(
                role="assistant",
                content="",
                tool_calls=[_tool_call("call-1"), _tool_call("call-2")],
            )
        ],
    )

    assert _ids(_agent_session(run).get_tool_calls()) == ["call-2", "call-1"]


def test_agent_cross_run_order_is_still_newest_run_first():
    """Runs stay newest-first; only the order inside each run changes."""
    older_run = RunOutput(
        run_id="run-1",
        agent_id="agent-1",
        status=RunStatus.completed,
        messages=[_assistant_message("call-old")],
    )
    newer_run = RunOutput(
        run_id="run-2",
        agent_id="agent-1",
        status=RunStatus.completed,
        messages=[_assistant_message("call-save"), _assistant_message("call-revise")],
    )

    session = _agent_session(older_run, newer_run)

    assert _ids(session.get_tool_calls()) == ["call-revise", "call-save", "call-old"]
    assert _ids(session.get_tool_calls(num_calls=2)) == ["call-revise", "call-save"]


def test_team_newest_call_first_within_a_single_run():
    """TeamSession shares the same contract as AgentSession."""
    run = TeamRunOutput(
        run_id="run-1",
        team_id="team-1",
        status=RunStatus.completed,
        messages=[_assistant_message("call-save"), _assistant_message("call-revise")],
    )

    session = _team_session(run)

    assert _ids(session.get_tool_calls()) == ["call-revise", "call-save"]
    assert _ids(session.get_tool_calls(num_calls=1)) == ["call-revise"]
