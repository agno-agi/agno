"""A run stored as running by a mid-run checkpoint has not ended: a live concurrent run, or one whose
process died. Its half-finished messages are not history for another run, and take no place in the
history window."""

import asyncio

import pytest

from agno.agent import Agent
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.run.base import RunStatus
from agno.team import Team
from agno.utils.agent import get_chat_history_json, search_chat_history_text
from tests.unit.os.test_super_agent_linked_work import Scripted

KINDS = ["agent", "team"]
MODES = ["sync", "async"]


class Killed(BaseException):
    """The process is killed: no handler of the run stores anything."""


class KilledAfter(Scripted):
    """Calls the scripted tools, then the process is killed while the model is asked again."""

    def invoke(self, messages, tools=None, **kwargs):
        if sum(1 for message in messages if message.role == "tool" and not message.from_history) >= len(self.script):
            raise Killed()
        return super().invoke(messages, tools, **kwargs)


def lookup() -> str:
    """Look the answer up."""
    return "found"


@pytest.fixture
def db(tmp_path):
    value = SqliteDb(db_file=str(tmp_path / "history.db"))
    yield value
    value.close()


def build(kind, db, **options):
    shared = dict(db=db, tools=[lookup], checkpoint="tool-batch", add_history_to_context=True, telemetry=False)
    if kind == "agent":
        return Agent(id="solo", model=Scripted(), **shared, **options)
    return Team(id="crew", members=[], model=Scripted(), **shared, **options)


def run(component, message, mode, model=None, **options):
    component.model = model or Scripted()
    if mode == "sync":
        component.run(message, session_id="chat", **options)
    else:
        asyncio.run(component.arun(message, session_id="chat", **options))
    return component.model


def killed(component, message, mode, **options):
    with pytest.raises(Killed):
        run(component, message, mode, model=KilledAfter([("lookup", {})]), **options)


def session_of(db, kind):
    return db.get_session(session_id="chat", session_type=SessionType.AGENT if kind == "agent" else SessionType.TEAM)


def history(model):
    return [(role, content) for role, content, old in model.requests[0] if old and role != "system"]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("mode", MODES)
def test_a_checkpointed_run_that_has_not_ended_is_not_history_for_the_next_run(db, kind, mode):
    component = build(kind, db, num_history_runs=1)
    run(component, "First question", mode)
    killed(component, "Second question", mode)
    unfinished = session_of(db, kind).runs[-1]
    assert unfinished.status == RunStatus.running and unfinished.last_checkpoint_at_message_index is not None
    assert [message.role for message in unfinished.messages][-2:] == ["assistant", "tool"]
    # The next run is sent the turn that ended, and the unfinished one takes no place in the window of one.
    assert history(run(component, "Third question", mode)) == [("user", "First question"), ("assistant", "done")]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("mode", MODES)
def test_a_run_executed_again_is_not_sent_its_earlier_attempt_as_history(db, kind, mode):
    component = build(kind, db)
    killed(component, "Only question", mode, run_id="again")
    assert history(run(component, "Only question", mode, run_id="again")) == []
    assert session_of(db, kind).runs[-1].status == RunStatus.completed


@pytest.mark.parametrize("kind", KINDS)
def test_the_chat_history_tools_leave_an_unfinished_checkpoint_out(db, kind):
    component = build(kind, db)
    run(component, "First question", "sync")
    killed(component, "Second question", "sync")
    session = session_of(db, kind)
    assert "First question" in get_chat_history_json(session) and "Second" not in get_chat_history_json(session)
    assert "First question" in search_chat_history_text(session, "question")
    assert search_chat_history_text(session, "Second").startswith("No earlier turn matches")
