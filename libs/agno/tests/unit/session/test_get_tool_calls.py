from agno.models.message import Message
from agno.run.agent import RunOutput
from agno.run.team import TeamRunOutput
from agno.session.agent import AgentSession
from agno.session.team import TeamSession


def test_agent_session_get_tool_calls_newest_first_within_run() -> None:
    run = RunOutput(
        messages=[
            Message(
                role="assistant",
                tool_calls=[
                    {"id": "1", "function": {"name": "save_title", "arguments": '{"title": "first"}'}},
                    {"id": "2", "function": {"name": "save_title", "arguments": '{"title": "second"}'}},
                ],
            ),
            Message(
                role="assistant",
                tool_calls=[
                    {"id": "3", "function": {"name": "save_title", "arguments": '{"title": "third"}'}},
                ],
            ),
        ]
    )
    session = AgentSession(session_id="s1", runs=[run])
    calls = session.get_tool_calls(num_calls=2)
    assert [c["id"] for c in calls] == ["3", "2"]


def test_team_session_get_tool_calls_newest_first_within_run() -> None:
    run = TeamRunOutput(
        messages=[
            Message(
                role="assistant",
                tool_calls=[
                    {"id": "1", "function": {"name": "save_title", "arguments": '{"title": "first"}'}},
                    {"id": "2", "function": {"name": "save_title", "arguments": '{"title": "second"}'}},
                ],
            ),
        ]
    )
    session = TeamSession(session_id="s1", runs=[run])
    calls = session.get_tool_calls()
    assert [c["id"] for c in calls] == ["2", "1"]
