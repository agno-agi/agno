"""Tests for the system messages left out of an agent's history."""

import pytest

from agno.agent._messages import _history_for_run, _skip_role
from agno.agent.agent import Agent
from agno.models.message import Message
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.session.agent import AgentSession


@pytest.mark.parametrize("role", ["system", "developer"])
def test_history_skips_both_system_roles(role):
    agent = Agent(id="agent-001", system_message_role=role)
    session = AgentSession(session_id="test-session", agent_id="agent-001")
    session.upsert_run(
        RunOutput(
            run_id="run-001",
            agent_id="agent-001",
            status=RunStatus.completed,
            messages=[
                Message(role="system", content="Agent instructions"),
                Message(role="developer", content="Extra instructions"),
                Message(role="user", content="Hello"),
                Message(role="assistant", content="Hi"),
            ],
        )
    )

    history, _, _ = _history_for_run(agent, session, None, _skip_role(agent))

    assert [message.content for message in history] == ["Hello", "Hi"]


def test_session_messages_keep_one_developer_system_message():
    session = AgentSession(session_id="test-session", agent_id="agent-001")
    for index in range(2):
        session.upsert_run(
            RunOutput(
                run_id=f"run-00{index}",
                agent_id="agent-001",
                status=RunStatus.completed,
                messages=[
                    Message(role="developer", content="Agent instructions"),
                    Message(role="user", content=f"Q{index}"),
                    Message(role="assistant", content=f"A{index}"),
                ],
            )
        )

    messages = session.get_messages()

    assert [message.content for message in messages] == ["Agent instructions", "Q0", "A0", "Q1", "A1"]
