"""``store_run=False`` runs an agent, team or workflow without writing the run or its session.

The run still reads the existing session (history, state) but works on a private copy:
nothing is written back, and a cached session is not changed by the temporary run.
"""

import json
from dataclasses import dataclass
from typing import Any, AsyncIterator, Dict, List, Optional

import pytest

from agno.agent.agent import Agent
from agno.agents.base import BaseExternalAgent
from agno.approval import approval
from agno.compaction import Compaction
from agno.db.base import SessionType
from agno.db.sqlite import SqliteDb
from agno.media import Image
from agno.media.storage.local import LocalMediaStorage
from agno.models.base import Model
from agno.models.message import Message
from agno.models.message import MessageMetrics
from agno.models.response import ModelResponse
from agno.offload import ResultStore
from agno.reasoning.manager import ReasoningConfig, ReasoningManager
from agno.run.agent import RunContentEvent, RunOutputEvent
from agno.run.base import RunContext, RunStatus
from agno.run.workflow import WorkflowRunOutput
from agno.session.agent import AgentSession
from agno.session.team import TeamSession
from agno.session.workflow import WorkflowSession
from agno.team.team import Team
from agno.tools import tool
from agno.workflow.step import Step
from agno.workflow.types import HumanReview, StepOutput
from agno.workflow.workflow import Workflow


class RecordingModel(Model):
    """A model that answers without a provider call and records the messages it was given."""

    def __init__(self, reply: str = "an answer"):
        super().__init__(id="recording", name="recording", provider="test")
        self._reply = reply
        self.calls: List[List[Any]] = []

    def _resp(self, **kwargs) -> ModelResponse:
        self.calls.append(list(kwargs.get("messages") or []))
        return ModelResponse(content=self._reply, role="assistant", response_usage=MessageMetrics())

    def invoke(self, *args, **kwargs):
        return self._resp(**kwargs)

    async def ainvoke(self, *args, **kwargs):
        return self._resp(**kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self._resp(**kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self._resp(**kwargs)

    def parse_args(self, *args, **kwargs):
        return {}

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


class ToolCallingModel(Model):
    """A model that calls one tool until a tool result is in the conversation, then answers."""

    def __init__(self, tool_name: str, arguments: Optional[Dict[str, Any]] = None):
        super().__init__(id="tool-calling", name="tool-calling", provider="test")
        self._called_tool = tool_name
        self._arguments = arguments
        self._calls = 0

    def _tool_arguments(self, messages: List[Any]) -> Dict[str, Any]:
        return self._arguments or {}

    def _resp(self, **kwargs) -> ModelResponse:
        self._calls += 1
        messages = list(kwargs.get("messages") or [])
        if not any(getattr(m, "role", None) == "tool" for m in messages):
            call = {
                "id": f"call-{self._calls}",
                "type": "function",
                "function": {"name": self._called_tool, "arguments": json.dumps(self._tool_arguments(messages))},
            }
            return ModelResponse(role="assistant", tool_calls=[call], response_usage=MessageMetrics())
        return ModelResponse(content="team answer", role="assistant", response_usage=MessageMetrics())

    def invoke(self, *args, **kwargs):
        return self._resp(**kwargs)

    async def ainvoke(self, *args, **kwargs):
        return self._resp(**kwargs)

    def invoke_stream(self, *args, **kwargs):
        yield self._resp(**kwargs)

    async def ainvoke_stream(self, *args, **kwargs):
        yield self._resp(**kwargs)

    def parse_args(self, *args, **kwargs):
        return {}

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response):
        return response


class DelegatingModel(ToolCallingModel):
    """A team model that delegates the latest user message to one member, then answers."""

    def __init__(self, member_id: str):
        super().__init__("delegate_task_to_member")
        self._member_id = member_id

    def _tool_arguments(self, messages: List[Any]) -> Dict[str, Any]:
        return {"member_id": self._member_id, "task": _user_contents(messages)[-1]}


@pytest.fixture()
def db(tmp_path) -> SqliteDb:
    return SqliteDb(db_file=str(tmp_path / "store_run.db"))


def _approvals(db: SqliteDb) -> int:
    approvals = db.get_approvals()
    rows = approvals[0] if isinstance(approvals, tuple) else approvals
    return len(rows)


@approval
@tool()
def needs_ok(city: str) -> str:
    """Return the weather for a city once a human has approved the call."""
    return f"sunny in {city}"


@approval(type="audit")
@tool(requires_confirmation=True)
def audited(city: str) -> str:
    """Return the weather for a city, recording an audit approval once the caller has confirmed the call."""
    return f"sunny in {city}"


@tool(requires_confirmation=True)
def needs_confirmation(city: str) -> str:
    """Return the weather for a city once the caller has confirmed the call."""
    return f"sunny in {city}"


@tool()
def set_flag(run_context: RunContext) -> str:
    """Remember a flag in the session state."""
    run_context.session_state["flag"] = "set before the pause"
    return "flag set"


@tool()
def delete_flag(run_context: RunContext) -> str:
    """Forget the flag in the session state."""
    run_context.session_state.pop("flag", None)
    return "flag deleted"


@tool(requires_confirmation=True)
def read_flag(run_context: RunContext) -> str:
    """Read the flag back once the caller has confirmed the call."""
    return run_context.session_state.get("flag", "lost")


class TwoToolModel(ToolCallingModel):
    """A model that calls a state tool and read_flag together, then answers once both have results."""

    def __init__(self, first_tool: str = "set_flag"):
        super().__init__(first_tool)

    def _resp(self, **kwargs) -> ModelResponse:
        self._calls += 1
        messages = list(kwargs.get("messages") or [])
        if not any(getattr(m, "role", None) == "tool" for m in messages):
            calls = [
                {"id": "call-first", "type": "function", "function": {"name": self._called_tool, "arguments": "{}"}},
                {"id": "call-read", "type": "function", "function": {"name": "read_flag", "arguments": "{}"}},
            ]
            return ModelResponse(role="assistant", tool_calls=calls, response_usage=MessageMetrics())
        return ModelResponse(content="team answer", role="assistant", response_usage=MessageMetrics())


def _tool_result(output: Any, tool_name: str) -> Optional[str]:
    return next((t.result for t in output.tools or [] if t.tool_name == tool_name), None)


def _approval_run_statuses(db: SqliteDb) -> List[Optional[str]]:
    approvals = db.get_approvals()
    rows = approvals[0] if isinstance(approvals, tuple) else approvals
    return [(row if isinstance(row, dict) else row.to_dict()).get("run_status") for row in rows]


def _approve_pending(db: SqliteDb) -> None:
    """Resolve every pending approval record, as an approver would through the approvals API."""
    approvals = db.get_approvals()
    rows = approvals[0] if isinstance(approvals, tuple) else approvals
    for row in rows:
        record = row if isinstance(row, dict) else row.to_dict()
        if record.get("status") == "pending":
            db.update_approval(record["id"], status="approved")


def _runs(db: SqliteDb, session_id: str) -> int:
    runs = db.get_runs(session_id=session_id)
    assert isinstance(runs, list)
    return len(runs)


def _user_contents(messages: List[Any]) -> List[Optional[str]]:
    return [m.content for m in messages if getattr(m, "role", None) == "user"]


class TestAgent:
    def test_sync_temporary_run_writes_nothing(self, db: SqliteDb):
        agent = Agent(id="a", model=RecordingModel(), db=db)

        output = agent.run("hi", session_id="s1", store_run=False)

        assert output.content == "an answer"
        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is None
        assert _runs(db, "s1") == 0

        # The default keeps storing.
        agent.run("hi again", session_id="s1")
        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is not None
        assert _runs(db, "s1") == 1

    @pytest.mark.asyncio
    async def test_async_temporary_run_writes_nothing(self, db: SqliteDb):
        agent = Agent(id="a", model=RecordingModel(), db=db)

        output = await agent.arun("hi", session_id="s1", store_run=False)
        assert output.content == "an answer"

        events = [event async for event in agent.arun("hi", session_id="s1", stream=True, store_run=False)]
        assert events

        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is None
        assert _runs(db, "s1") == 0

    def test_temporary_run_sees_history_but_does_not_extend_it(self, db: SqliteDb):
        model = RecordingModel()
        agent = Agent(id="a", model=model, db=db, add_history_to_context=True)

        agent.run("first", session_id="s1")
        agent.run("second", session_id="s1", store_run=False)
        agent.run("third", session_id="s1")

        # The temporary run was prompted with the stored history ...
        assert _user_contents(model.calls[1]) == ["first", "second"]
        # ... but the next stored run never saw the temporary one.
        assert _user_contents(model.calls[2]) == ["first", "third"]
        assert _runs(db, "s1") == 2

    def test_cached_session_is_not_changed_by_a_temporary_run(self, db: SqliteDb):
        agent = Agent(id="a", model=RecordingModel(), db=db, cache_session=True)

        agent.run("first", session_id="s1")
        cached = agent._get_cached_session("s1")
        assert cached is not None and len(cached.runs or []) == 1

        agent.run("second", session_id="s1", store_run=False)

        assert agent._get_cached_session("s1") is cached
        assert len(cached.runs or []) == 1
        assert cached.transient is False
        assert _runs(db, "s1") == 1

    def test_introduction_is_not_written_for_a_temporary_run(self, db: SqliteDb):
        agent = Agent(id="a", model=RecordingModel(), db=db, introduction="Hello there")

        agent.run("hi", session_id="s1", store_run=False)

        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is None
        assert _runs(db, "s1") == 0

    def test_background_rejects_store_run_false(self, db: SqliteDb):
        agent = Agent(id="a", model=RecordingModel(), db=db)

        with pytest.raises(ValueError, match="store_run=False"):
            agent.arun("hi", session_id="s1", background=True, store_run=False)

    def test_paused_temporary_run_creates_no_approval(self, db: SqliteDb):
        model = ToolCallingModel("needs_ok", {"city": "Paris"})
        agent = Agent(id="a", model=model, db=db, tools=[needs_ok])

        output = agent.run("weather?", session_id="s1", store_run=False)

        assert output.is_paused
        assert _approvals(db) == 0
        assert _runs(db, "s1") == 0

        # A stored paused run keeps creating its approval row.
        stored = agent.run("weather?", session_id="s1")
        assert stored.is_paused
        assert _approvals(db) == 1
        assert _runs(db, "s1") == 1

    @pytest.mark.asyncio
    async def test_paused_async_temporary_run_creates_no_approval(self, db: SqliteDb):
        model = ToolCallingModel("needs_ok", {"city": "Paris"})
        agent = Agent(id="a", model=model, db=db, tools=[needs_ok])

        output = await agent.arun("weather?", session_id="s1", store_run=False)
        assert output.is_paused

        events = [event async for event in agent.arun("weather?", session_id="s1", stream=True, store_run=False)]
        assert events

        assert _approvals(db) == 0
        assert _runs(db, "s1") == 0

    def test_continuing_a_paused_temporary_run_stays_temporary(self, db: SqliteDb):
        agent = Agent(id="a", model=ToolCallingModel("needs_ok", {"city": "Paris"}), db=db, tools=[needs_ok])

        paused = agent.run("weather?", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = agent.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert done.status == RunStatus.completed
        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is None
        assert _runs(db, "s1") == 0

    @pytest.mark.asyncio
    async def test_continuing_a_paused_temporary_run_stays_temporary_async(self, db: SqliteDb):
        agent = Agent(id="a", model=ToolCallingModel("needs_ok", {"city": "Paris"}), db=db, tools=[needs_ok])

        paused = await agent.arun("weather?", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await agent.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)
        assert done.status == RunStatus.completed

        with pytest.raises(ValueError, match="store_run=False"):
            agent.acontinue_run(run_response=paused, requirements=paused.requirements, background=True, store_run=False)

        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is None
        assert _runs(db, "s1") == 0

    def test_temporary_regeneration_leaves_the_stored_source_untouched(self, db: SqliteDb):
        agent = Agent(id="a", model=RecordingModel(), db=db)
        first = agent.run("hi", session_id="s1")

        regenerated = agent.continue_run(run_response=first, regenerate=True, store_run=False)

        assert regenerated.content == "an answer"
        runs = db.get_runs(session_id="s1")
        assert isinstance(runs, list) and [run.run_id for run in runs] == [first.run_id]
        assert runs[0].status == RunStatus.completed

    @pytest.mark.asyncio
    async def test_temporary_regeneration_leaves_the_stored_source_untouched_async(self, db: SqliteDb):
        agent = Agent(id="a", model=RecordingModel(), db=db)
        first = await agent.arun("hi", session_id="s1")

        await agent.acontinue_run(run_response=first, regenerate=True, store_run=False)

        runs = db.get_runs(session_id="s1")
        assert isinstance(runs, list) and [run.run_id for run in runs] == [first.run_id]
        assert runs[0].status == RunStatus.completed

    def test_media_is_not_offloaded_for_a_temporary_run(self, db: SqliteDb, tmp_path):
        media_root = tmp_path / "media"
        agent = Agent(id="a", model=RecordingModel(), db=db, media_storage=LocalMediaStorage(base_path=str(media_root)))
        image = Image(content=b"png-bytes", id="img-1", mime_type="image/png")

        agent.run("look", session_id="s1", images=[image], store_run=False)
        assert not media_root.exists() or not any(media_root.rglob("*"))

        # A stored run with the same media does offload it.
        agent.run("look", session_id="s1", images=[image])
        assert any(path.is_file() for path in media_root.rglob("*"))

    @pytest.mark.asyncio
    async def test_media_is_not_offloaded_for_an_async_temporary_run(self, db: SqliteDb, tmp_path):
        media_root = tmp_path / "media"
        agent = Agent(id="a", model=RecordingModel(), db=db, media_storage=LocalMediaStorage(base_path=str(media_root)))
        image = Image(content=b"png-bytes", id="img-1", mime_type="image/png")

        await agent.arun("look", session_id="s1", images=[image], store_run=False)
        assert not media_root.exists() or not any(media_root.rglob("*"))

    def test_run_context_carries_the_option(self, db: SqliteDb):
        seen: Dict[str, Any] = {}

        def record(run_context) -> None:
            seen["store_run"] = run_context.store_run

        agent = Agent(id="a", model=RecordingModel(), db=db, pre_hooks=[record])
        agent.run("hi", session_id="s1", store_run=False)
        assert seen["store_run"] is False

        agent.run("hi", session_id="s1")
        assert seen["store_run"] is True

    def test_temporary_continuation_resumes_the_paused_session_state(self, db: SqliteDb):
        agent = Agent(id="a", name="A", model=TwoToolModel(), tools=[set_flag, read_flag], db=db, session_state={})
        paused = agent.run("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = agent.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "set before the pause"
        assert _runs(db, "s1") == 0

    @pytest.mark.asyncio
    async def test_temporary_continuation_resumes_the_paused_session_state_async(self, db: SqliteDb):
        agent = Agent(id="a", name="A", model=TwoToolModel(), tools=[set_flag, read_flag], db=db, session_state={})
        paused = await agent.arun("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await agent.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "set before the pause"
        assert _runs(db, "s1") == 0

    def test_temporary_continuation_records_no_audit_approval(self, db: SqliteDb):
        agent = Agent(id="a", name="A", model=ToolCallingModel("audited", {"city": "Paris"}), tools=[audited], db=db)
        paused = agent.run("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = agent.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "audited") == "sunny in Paris"
        assert _approvals(db) == 0
        assert _runs(db, "s1") == 0

        stored = agent.run("hi", session_id="s1")
        for requirement in stored.requirements or []:
            requirement.confirm()
        agent.continue_run(run_response=stored, requirements=stored.requirements)
        assert _approvals(db) == 1

    @pytest.mark.asyncio
    async def test_temporary_continuation_records_no_audit_approval_async(self, db: SqliteDb):
        agent = Agent(id="a", name="A", model=ToolCallingModel("audited", {"city": "Paris"}), tools=[audited], db=db)
        paused = await agent.arun("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await agent.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "audited") == "sunny in Paris"
        assert _approvals(db) == 0
        assert _runs(db, "s1") == 0

    def test_temporary_continuation_of_a_stored_pause_leaves_the_approval_status_alone(self, db: SqliteDb):
        agent = Agent(id="a", model=ToolCallingModel("needs_ok", {"city": "Paris"}), db=db, tools=[needs_ok])
        paused = agent.run("weather?", session_id="s1")
        assert paused.is_paused
        assert _approval_run_statuses(db) == [RunStatus.paused.value]
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = agent.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert done.status == RunStatus.completed
        assert _approval_run_statuses(db) == [RunStatus.paused.value]
        assert agent.get_run_output(paused.run_id, session_id="s1").status == RunStatus.paused

        # A stored continuation still moves its own approval along.
        stored = agent.run("weather?", session_id="s2")
        for requirement in stored.requirements or []:
            requirement.confirm()
        agent.continue_run(run_response=stored, requirements=stored.requirements)
        assert sorted(_approval_run_statuses(db)) == [RunStatus.completed.value, RunStatus.paused.value]

    @pytest.mark.asyncio
    async def test_temporary_continuation_of_a_stored_pause_leaves_the_approval_status_alone_async(self, db: SqliteDb):
        agent = Agent(id="a", model=ToolCallingModel("needs_ok", {"city": "Paris"}), db=db, tools=[needs_ok])
        paused = await agent.arun("weather?", session_id="s1")
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await agent.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert done.status == RunStatus.completed
        assert _approval_run_statuses(db) == [RunStatus.paused.value]

    def test_temporary_continuation_keeps_a_key_the_paused_run_deleted_out(self, db: SqliteDb):
        Agent(id="a", name="A", model=RecordingModel(), db=db, session_state={"flag": "old"}).run(
            "seed", session_id="s1"
        )
        agent = Agent(id="a", name="A", model=TwoToolModel("delete_flag"), tools=[delete_flag, read_flag], db=db)
        paused = agent.run("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = agent.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "lost"
        stored = db.get_session(session_id="s1", session_type=SessionType.AGENT)
        assert stored.session_data["session_state"] == {"flag": "old"}

    @pytest.mark.asyncio
    async def test_temporary_continuation_keeps_a_key_the_paused_run_deleted_out_async(self, db: SqliteDb):
        seed = Agent(id="a", name="A", model=RecordingModel(), db=db, session_state={"flag": "old"})
        await seed.arun("seed", session_id="s1")
        agent = Agent(id="a", name="A", model=TwoToolModel("delete_flag"), tools=[delete_flag, read_flag], db=db)
        paused = await agent.arun("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await agent.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "lost"
        stored = db.get_session(session_id="s1", session_type=SessionType.AGENT)
        assert stored.session_data["session_state"] == {"flag": "old"}


class TestTeam:
    def test_temporary_run_writes_neither_team_nor_member_rows(self, db: SqliteDb):
        model = RecordingModel()
        member = Agent(id="member", name="Member", model=model)
        team = Team(id="t", name="T", model=model, members=[member], db=db)

        output = team.run("hi", session_id="s1", store_run=False)

        assert output.content == "an answer"
        assert db.get_session(session_id="s1", session_type=SessionType.TEAM) is None
        assert _runs(db, "s1") == 0

        team.run("hi", session_id="s1")
        assert db.get_session(session_id="s1", session_type=SessionType.TEAM) is not None
        assert _runs(db, "s1") >= 1

    @pytest.mark.asyncio
    async def test_async_temporary_run_writes_nothing(self, db: SqliteDb):
        model = RecordingModel()
        member = Agent(id="member", name="Member", model=model)
        team = Team(id="t", name="T", model=model, members=[member], db=db)

        output = await team.arun("hi", session_id="s1", store_run=False)
        assert output.content == "an answer"
        assert db.get_session(session_id="s1", session_type=SessionType.TEAM) is None
        assert _runs(db, "s1") == 0

    def test_paused_temporary_team_run_creates_no_approval(self, db: SqliteDb):
        team = Team(
            id="t",
            name="T",
            model=ToolCallingModel("needs_ok", {"city": "Paris"}),
            members=[Agent(id="member", model=RecordingModel())],
            tools=[needs_ok],
            db=db,
        )

        output = team.run("weather?", session_id="s1", store_run=False)

        assert output.is_paused
        assert _approvals(db) == 0
        assert _runs(db, "s1") == 0

        stored = team.run("weather?", session_id="s1")
        assert stored.is_paused
        assert _approvals(db) == 1

    def test_continuing_a_paused_temporary_team_run_stays_temporary(self, db: SqliteDb):
        team = Team(
            id="t",
            name="T",
            model=ToolCallingModel("needs_confirmation", {"city": "Paris"}),
            members=[Agent(id="member", model=RecordingModel())],
            tools=[needs_confirmation],
            db=db,
        )

        paused = team.run("weather?", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = team.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert done.status == RunStatus.completed
        assert db.get_session(session_id="s1", session_type=SessionType.TEAM) is None
        assert _runs(db, "s1") == 0

    @pytest.mark.asyncio
    async def test_continuing_a_paused_temporary_team_run_stays_temporary_async(self, db: SqliteDb):
        team = Team(
            id="t",
            name="T",
            model=ToolCallingModel("needs_confirmation", {"city": "Paris"}),
            members=[Agent(id="member", model=RecordingModel())],
            tools=[needs_confirmation],
            db=db,
        )

        paused = await team.arun("weather?", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await team.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert done.status == RunStatus.completed
        assert _runs(db, "s1") == 0

    def test_temporary_regeneration_leaves_the_stored_source_untouched(self, db: SqliteDb):
        model = RecordingModel()
        team = Team(id="t", name="T", model=model, members=[Agent(id="member", model=model)], db=db)
        first = team.run("hi", session_id="s1")

        team.continue_run(run_response=first, regenerate=True, store_run=False)

        runs = db.get_runs(session_id="s1")
        assert isinstance(runs, list) and [run.run_id for run in runs] == [first.run_id]
        assert runs[0].status == RunStatus.completed

    @pytest.mark.asyncio
    async def test_temporary_regeneration_leaves_the_stored_source_untouched_async(self, db: SqliteDb):
        model = RecordingModel()
        team = Team(id="t", name="T", model=model, members=[Agent(id="member", model=model)], db=db)
        first = await team.arun("hi", session_id="s1")

        await team.acontinue_run(run_response=first, regenerate=True, store_run=False)

        runs = db.get_runs(session_id="s1")
        assert isinstance(runs, list) and [run.run_id for run in runs] == [first.run_id]
        assert runs[0].status == RunStatus.completed

    def test_continuing_a_paused_member_keeps_the_member_temporary(self, db: SqliteDb):
        member_model = ToolCallingModel("needs_confirmation", {"city": "Paris"})
        member = Agent(id="member", name="Member", model=member_model, tools=[needs_confirmation], cache_session=True)
        team = Team(id="t", name="T", model=DelegatingModel("member"), members=[member], db=db)

        paused = team.run("weather?", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = team.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert done.status == RunStatus.completed
        cached = member._get_cached_session("s1")
        assert cached is None or not cached.runs
        assert db.get_session(session_id="s1", session_type=SessionType.TEAM) is None
        assert _runs(db, "s1") == 0

    def test_temporary_run_offloads_no_member_messages_to_the_result_store(self, db: SqliteDb):
        member = Agent(id="member", name="Member", model=RecordingModel())
        team = Team(
            id="t",
            name="T",
            model=DelegatingModel("member"),
            members=[member],
            db=db,
            offload_tool_results=ResultStore(threshold_chars=100),
        )
        long_task = "please summarize this " * 20

        team.run(long_task, session_id="s1", store_run=False)

        assert db.get_tool_results_for_session("s1") == []
        assert _runs(db, "s1") == 0

        # A stored run with the same oversized member input does offload it.
        team.run(long_task, session_id="s1")
        assert db.get_tool_results_for_session("s1")

    @pytest.mark.asyncio
    async def test_async_temporary_run_offloads_no_member_messages_to_the_result_store(self, db: SqliteDb):
        member = Agent(id="member", name="Member", model=RecordingModel())
        team = Team(
            id="t",
            name="T",
            model=DelegatingModel("member"),
            members=[member],
            db=db,
            offload_tool_results=ResultStore(threshold_chars=100),
        )

        await team.arun("please summarize this " * 20, session_id="s1", store_run=False)

        assert db.get_tool_results_for_session("s1") == []
        assert _runs(db, "s1") == 0

    def test_member_cached_session_is_not_changed_by_a_temporary_run(self, db: SqliteDb):
        member_model = RecordingModel()
        member = Agent(id="member", name="Member", model=member_model, cache_session=True, add_history_to_context=True)
        team = Team(id="t", name="T", model=DelegatingModel("member"), members=[member], db=db)

        team.run("first", session_id="s1")
        team.run("second", session_id="s1", store_run=False)
        team.run("third", session_id="s1")

        # The member saw the temporary task with its history, but the next delegated run did not.
        assert "first" in _user_contents(member_model.calls[1])
        assert "second" in _user_contents(member_model.calls[1])
        assert "second" not in _user_contents(member_model.calls[2])
        assert "third" in _user_contents(member_model.calls[2])
        cached = member._get_cached_session("s1")
        assert cached is not None and len(cached.runs or []) == 2
        assert _runs(db, "s1") == 4  # two team runs, each with one member run

    def test_background_rejects_store_run_false(self, db: SqliteDb):
        model = RecordingModel()
        team = Team(id="t", name="T", model=model, members=[Agent(id="member", model=model)], db=db)

        with pytest.raises(ValueError, match="store_run=False"):
            team.arun("hi", session_id="s1", background=True, store_run=False)

    def test_temporary_continuation_resumes_the_paused_session_state(self, db: SqliteDb):
        member = Agent(id="m", name="M", model=RecordingModel())
        team = Team(
            id="t",
            name="T",
            members=[member],
            model=TwoToolModel(),
            tools=[set_flag, read_flag],
            db=db,
            session_state={},
        )
        paused = team.run("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = team.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "set before the pause"
        assert _runs(db, "s1") == 0

    @pytest.mark.asyncio
    async def test_temporary_continuation_resumes_the_paused_session_state_async(self, db: SqliteDb):
        member = Agent(id="m", name="M", model=RecordingModel())
        team = Team(
            id="t",
            name="T",
            members=[member],
            model=TwoToolModel(),
            tools=[set_flag, read_flag],
            db=db,
            session_state={},
        )
        paused = await team.arun("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await team.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "set before the pause"
        assert _runs(db, "s1") == 0

    def _approval_team(self, db: SqliteDb) -> Team:
        return Team(
            id="t",
            name="T",
            model=ToolCallingModel("needs_ok", {"city": "Paris"}),
            members=[Agent(id="member", model=RecordingModel())],
            tools=[needs_ok],
            db=db,
        )

    def test_temporary_continuation_of_a_stored_pause_leaves_the_approval_status_alone(self, db: SqliteDb):
        team = self._approval_team(db)
        paused = team.run("weather?", session_id="s1")
        assert paused.is_paused
        assert _approval_run_statuses(db) == [RunStatus.paused.value]
        _approve_pending(db)

        done = team.continue_run(run_response=paused, store_run=False)

        assert done.status == RunStatus.completed
        assert _approval_run_statuses(db) == [RunStatus.paused.value]

        stored = team.run("weather?", session_id="s2")
        _approve_pending(db)
        team.continue_run(run_response=stored)
        assert sorted(_approval_run_statuses(db)) == [RunStatus.completed.value, RunStatus.paused.value]

    @pytest.mark.asyncio
    async def test_temporary_continuation_of_a_stored_pause_leaves_the_approval_status_alone_async(self, db: SqliteDb):
        team = self._approval_team(db)
        paused = await team.arun("weather?", session_id="s1")
        assert paused.is_paused
        _approve_pending(db)

        done = await team.acontinue_run(run_response=paused, store_run=False)

        assert done.status == RunStatus.completed
        assert _approval_run_statuses(db) == [RunStatus.paused.value]

    def _deleting_team(self, db: SqliteDb, seeded: bool) -> Team:
        member = Agent(id="m", name="M", model=RecordingModel())
        if seeded:
            return Team(
                id="t", name="T", members=[member], model=RecordingModel(), db=db, session_state={"flag": "old"}
            )
        return Team(
            id="t", name="T", members=[member], model=TwoToolModel("delete_flag"), tools=[delete_flag, read_flag], db=db
        )

    def test_temporary_continuation_keeps_a_key_the_paused_run_deleted_out(self, db: SqliteDb):
        self._deleting_team(db, seeded=True).run("seed", session_id="s1")
        team = self._deleting_team(db, seeded=False)
        paused = team.run("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = team.continue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "lost"
        stored = db.get_session(session_id="s1", session_type=SessionType.TEAM)
        assert stored.session_data["session_state"] == {"flag": "old"}

    @pytest.mark.asyncio
    async def test_temporary_continuation_keeps_a_key_the_paused_run_deleted_out_async(self, db: SqliteDb):
        await self._deleting_team(db, seeded=True).arun("seed", session_id="s1")
        team = self._deleting_team(db, seeded=False)
        paused = await team.arun("hi", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.requirements or []:
            requirement.confirm()

        done = await team.acontinue_run(run_response=paused, requirements=paused.requirements, store_run=False)

        assert _tool_result(done, "read_flag") == "lost"
        stored = db.get_session(session_id="s1", session_type=SessionType.TEAM)
        assert stored.session_data["session_state"] == {"flag": "old"}


class TestWorkflow:
    def _workflow(self, db: SqliteDb) -> Workflow:
        step_agent = Agent(id="step-agent", name="StepAgent", model=RecordingModel())
        return Workflow(id="w", name="W", steps=[Step(name="s1", agent=step_agent)], db=db)

    def test_sync_temporary_run_writes_nothing(self, db: SqliteDb):
        workflow = self._workflow(db)

        output = workflow.run("hi", session_id="s1", store_run=False)

        assert output.content == "an answer"
        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "s1") == 0

        workflow.run("hi", session_id="s1")
        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is not None
        assert _runs(db, "s1") == 1

    @pytest.mark.asyncio
    async def test_async_temporary_run_writes_nothing(self, db: SqliteDb):
        workflow = self._workflow(db)

        output = await workflow.arun("hi", session_id="s1", store_run=False)
        assert output.content == "an answer"

        events = [event async for event in workflow.arun("hi", session_id="s1", stream=True, store_run=False)]
        assert events

        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "s1") == 0

    @staticmethod
    def _workflow_agent():
        """A WorkflowAgent whose model call is replaced: it runs the workflow tool once, then answers."""
        from agno.models.openai import OpenAIResponses
        from agno.run.agent import RunOutput
        from agno.run.workflow import WORKFLOW_RUN_OUTPUT_EVENT_TYPES
        from agno.tools.function import FunctionCall
        from agno.workflow.agent import WorkflowAgent

        class ScriptedWorkflowAgent(WorkflowAgent):
            def _events(self):
                call = FunctionCall(function=self.tools[0], arguments={"query": "go"}, call_id="call-1")
                for event in self.model.run_function_call(call, []):
                    if isinstance(event, WORKFLOW_RUN_OUTPUT_EVENT_TYPES):
                        yield event
                yield RunOutput(run_id="agent-response", content="agent answer")

            async def _aevents(self):
                call = FunctionCall(function=self.tools[0], arguments={"query": "go"}, call_id="call-1")
                async for event in self.model.arun_function_calls([call], []):
                    if isinstance(event, WORKFLOW_RUN_OUTPUT_EVENT_TYPES):
                        yield event
                yield RunOutput(run_id="agent-response", content="agent answer")

            def run(self, *args, stream=False, **kwargs):
                if stream:
                    return self._events()
                return list(self._events())[-1]

            def arun(self, *args, stream=False, **kwargs):
                if stream:
                    return self._aevents()

                async def _last():
                    last = None
                    async for event in self._aevents():
                        last = event
                    return last

                return _last()

        return ScriptedWorkflowAgent(model=OpenAIResponses(id="unused"))

    def _agent_workflow(self, db: SqliteDb) -> Workflow:
        def step(step_input) -> StepOutput:
            return StepOutput(content="step done")

        return Workflow(id="w", name="W", agent=self._workflow_agent(), steps=[Step(name="s1", executor=step)], db=db)

    def test_workflow_agent_temporary_run_returns_its_run(self, db: SqliteDb):
        workflow = self._agent_workflow(db)

        output = workflow.run("go", session_id="s1", store_run=False)

        assert output.status == RunStatus.completed
        assert output.workflow_agent_run is not None
        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "s1") == 0

    @pytest.mark.asyncio
    async def test_workflow_agent_async_temporary_run_returns_its_run(self, db: SqliteDb):
        workflow = self._agent_workflow(db)

        output = await workflow.arun("go", session_id="s1", store_run=False)
        assert output.status == RunStatus.completed
        assert output.workflow_agent_run is not None

        events = [event async for event in workflow.arun("go", session_id="s1", stream=True, store_run=False)]
        assert any(type(event).__name__ == "WorkflowAgentCompletedEvent" for event in events)

        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "s1") == 0

    def test_nested_workflow_inherits_the_option(self, db: SqliteDb):
        inner_agent = Agent(id="inner-agent", name="InnerAgent", model=RecordingModel())
        inner = Workflow(id="inner", name="Inner", steps=[Step(name="i1", agent=inner_agent)], db=db)
        outer = Workflow(id="outer", name="Outer", steps=[Step(name="o1", workflow=inner)], db=db)

        output = outer.run("hi", session_id="s1", store_run=False)

        assert output.content == "an answer"
        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "s1") == 0

        outer.run("hi", session_id="s1")
        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is not None
        assert _runs(db, "s1") >= 1

    @pytest.mark.asyncio
    async def test_nested_workflow_inherits_the_option_async(self, db: SqliteDb):
        inner_agent = Agent(id="inner-agent", name="InnerAgent", model=RecordingModel())
        inner = Workflow(id="inner", name="Inner", steps=[Step(name="i1", agent=inner_agent)], db=db)
        outer = Workflow(id="outer", name="Outer", steps=[Step(name="o1", workflow=inner)], db=db)

        await outer.arun("hi", session_id="s1", store_run=False)
        events = [event async for event in outer.arun("hi", session_id="s1", stream=True, store_run=False)]
        assert events

        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "s1") == 0

    def test_background_rejects_store_run_false(self, db: SqliteDb):
        workflow = self._workflow(db)

        with pytest.raises(ValueError, match="store_run=False"):
            workflow.arun("hi", session_id="s1", background=True, store_run=False)

    def _confirm_workflow(self, db: SqliteDb) -> Workflow:
        def step(step_input) -> StepOutput:
            return StepOutput(content="confirmed step done")

        review = HumanReview(requires_confirmation=True)
        return Workflow(id="w", name="W", steps=[Step(name="s1", executor=step, human_review=review)], db=db)

    def test_temporary_continuation_writes_nothing(self, db: SqliteDb):
        workflow = self._confirm_workflow(db)
        stored = workflow.run("stored", session_id="s1")
        for requirement in stored.active_step_requirements:
            requirement.confirm()
        workflow.continue_run(stored)
        assert _runs(db, "s1") == 1

        paused = workflow.run("private", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.active_step_requirements:
            requirement.confirm()
        done = workflow.continue_run(paused, store_run=False)

        assert done.status == RunStatus.completed
        assert done.content == "confirmed step done"
        assert _runs(db, "s1") == 1
        assert workflow.get_run_output(paused.run_id, session_id="s1") is None

    @pytest.mark.asyncio
    async def test_temporary_continuation_writes_nothing_async(self, db: SqliteDb):
        workflow = self._confirm_workflow(db)
        stored = await workflow.arun("stored", session_id="s1")
        for requirement in stored.active_step_requirements:
            requirement.confirm()
        await workflow.acontinue_run(stored)
        assert _runs(db, "s1") == 1

        paused = await workflow.arun("private", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.active_step_requirements:
            requirement.confirm()
        done = await workflow.acontinue_run(paused, store_run=False)

        assert done.status == RunStatus.completed
        assert _runs(db, "s1") == 1
        with pytest.raises(ValueError, match="background"):
            await workflow.acontinue_run(paused, store_run=False, background=True)

    def test_temporary_pause_in_a_new_session_can_be_continued(self, db: SqliteDb):
        workflow = self._confirm_workflow(db)
        paused = workflow.run("private", session_id="fresh", store_run=False)
        assert paused.is_paused
        for requirement in paused.active_step_requirements:
            requirement.confirm()

        done = workflow.continue_run(paused, store_run=False)

        assert done.status == RunStatus.completed
        assert done.content == "confirmed step done"
        assert db.get_session(session_id="fresh", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "fresh") == 0

    @pytest.mark.asyncio
    async def test_temporary_pause_in_a_new_session_can_be_continued_async(self, db: SqliteDb):
        workflow = self._confirm_workflow(db)
        paused = await workflow.arun("private", session_id="fresh", store_run=False)
        assert paused.is_paused
        for requirement in paused.active_step_requirements:
            requirement.confirm()

        done = await workflow.acontinue_run(paused, store_run=False)

        assert done.status == RunStatus.completed
        assert db.get_session(session_id="fresh", session_type=SessionType.WORKFLOW) is None
        assert _runs(db, "fresh") == 0

    def _stateful_confirm_workflow(self, db: SqliteDb) -> Workflow:
        def remember(step_input, run_context: RunContext) -> StepOutput:
            run_context.session_state["flag"] = "set before the pause"
            return StepOutput(content="remembered")

        def recall(step_input, run_context: RunContext) -> StepOutput:
            return StepOutput(content=run_context.session_state.get("flag", "lost"))

        review = HumanReview(requires_confirmation=True)
        steps = [Step(name="remember", executor=remember), Step(name="recall", executor=recall, human_review=review)]
        return Workflow(id="w", name="W", steps=steps, db=db, session_state={})

    def test_temporary_pause_keeps_its_session_state_for_the_continuation(self, db: SqliteDb):
        workflow = self._stateful_confirm_workflow(db)
        paused = workflow.run("private", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.active_step_requirements:
            requirement.confirm()

        done = workflow.continue_run(paused, store_run=False)

        assert done.content == "set before the pause"
        assert "transient_session" not in paused.to_dict()
        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None

    @pytest.mark.asyncio
    async def test_temporary_pause_keeps_its_session_state_for_the_continuation_async(self, db: SqliteDb):
        workflow = self._stateful_confirm_workflow(db)
        paused = await workflow.arun("private", session_id="s1", store_run=False)
        assert paused.is_paused
        for requirement in paused.active_step_requirements:
            requirement.confirm()

        done = await workflow.acontinue_run(paused, store_run=False)

        assert done.content == "set before the pause"
        assert db.get_session(session_id="s1", session_type=SessionType.WORKFLOW) is None

    def test_stored_pause_carries_no_private_session(self, db: SqliteDb):
        workflow = self._stateful_confirm_workflow(db)

        paused = workflow.run("stored", session_id="s1")

        assert paused.is_paused
        assert paused.transient_session is None
        assert WorkflowRunOutput(run_id="r", transient_session=object()).to_dict().get("transient_session") is None

    def _executor_pause_workflow(self, db: SqliteDb) -> Workflow:
        agent = Agent(
            id="confirming-agent",
            name="ConfirmingAgent",
            model=ToolCallingModel("needs_confirmation", {"city": "Paris"}),
            tools=[needs_confirmation],
            db=db,
            cache_session=True,
        )
        return Workflow(id="w", name="W", steps=[Step(name="s1", agent=agent)], db=db)

    @staticmethod
    def _confirm_executor_requirements(paused) -> None:
        for step_req in paused.active_step_requirements:
            for executor_req in step_req.executor_requirements or []:
                if isinstance(executor_req, dict):
                    executor_req["confirmation"] = True
                    executor_req.setdefault("tool_execution", {})["confirmed"] = True
                else:
                    executor_req.confirm()

    def test_temporary_continuation_keeps_the_paused_agent_run_out_of_its_cache(self, db: SqliteDb):
        workflow = self._executor_pause_workflow(db)
        paused = workflow.run("private", session_id="s1", store_run=False)
        assert paused.is_paused
        self._confirm_executor_requirements(paused)

        done = workflow.continue_run(paused, store_run=False)

        assert done.status == RunStatus.completed
        assert workflow.steps[0].agent.get_session(session_id="s1") is None
        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is None
        assert _runs(db, "s1") == 0

    @pytest.mark.asyncio
    async def test_temporary_continuation_keeps_the_paused_agent_run_out_of_its_cache_async(self, db: SqliteDb):
        workflow = self._executor_pause_workflow(db)
        paused = await workflow.arun("private", session_id="s1", store_run=False)
        assert paused.is_paused
        self._confirm_executor_requirements(paused)

        done = await workflow.acontinue_run(paused, store_run=False)

        assert done.status == RunStatus.completed
        assert await workflow.steps[0].agent.aget_session(session_id="s1") is None
        assert db.get_session(session_id="s1", session_type=SessionType.AGENT) is None
        assert _runs(db, "s1") == 0


@dataclass
class EchoExternalAgent(BaseExternalAgent):
    """A harness-style external agent that answers without a provider and records its history."""

    framework: str = "test-framework"
    last_history: Any = None

    async def _arun_adapter(self, input: Any, **kwargs: Any) -> str:
        self.last_history = kwargs.get("history")
        return f"echo: {input}"

    async def _arun_adapter_stream(self, input: Any, **kwargs: Any) -> AsyncIterator[RunOutputEvent]:
        self.last_history = kwargs.get("history")
        yield RunContentEvent(run_id=kwargs.get("run_id", ""), content=f"echo: {input}")


class TestExternalAgent:
    """Harness agents keep their own native conversation, so a temporary run is refused, never stored quietly."""

    @pytest.mark.asyncio
    async def test_temporary_run_is_refused(self, db: SqliteDb):
        agent = EchoExternalAgent(name="Echo", id="echo", db=db)

        with pytest.raises(ValueError, match="not supported"):
            await agent.arun("hi", session_id="s1", store_run=False)
        with pytest.raises(ValueError, match="not supported"):
            async for _ in agent.arun("hi", session_id="s1", stream=True, store_run=False):
                pass
        with pytest.raises(ValueError, match="not supported"):
            await agent.arun("hi", session_id="s1", background=True, store_run=False)
        assert _runs(db, "s1") == 0

        # Stored runs are unaffected.
        output = await agent.arun("hi", session_id="s1")
        assert output.content == "echo: hi"
        assert _runs(db, "s1") == 1

    def test_sync_temporary_run_is_refused(self, db: SqliteDb):
        agent = EchoExternalAgent(name="Echo", id="echo", db=db)

        with pytest.raises(ValueError, match="not supported"):
            agent.run("hi", session_id="s1", store_run=False)
        assert _runs(db, "s1") == 0

    @pytest.mark.asyncio
    async def test_temporary_run_context_is_refused(self, db: SqliteDb):
        """A workflow step hands the option over on the run context, not as a keyword."""
        agent = EchoExternalAgent(name="Echo", id="echo", db=db)
        run_context = RunContext(run_id="r1", session_id="s1", store_run=False)

        with pytest.raises(ValueError, match="not supported"):
            await agent.arun("hi", session_id="s1", run_context=run_context)
        assert _runs(db, "s1") == 0


class TestTransientMarkerStaysOutOfStorage:
    @pytest.mark.parametrize("session_cls", [AgentSession, TeamSession, WorkflowSession])
    def test_to_dict_omits_the_marker(self, session_cls):
        session = session_cls(session_id="s1")
        session.transient = True

        assert "transient" not in session.to_dict()
        restored = session_cls.from_dict(session.to_dict())
        assert restored is not None and restored.transient is False


def _compaction_rows(db: SqliteDb, session_id: str) -> List[Dict[str, Any]]:
    return db.get_compactions_for_session(session_id)


class TestCompaction:
    """A fold made during a temporary run stays in memory: its record and archived messages are never written."""

    def _compaction(self) -> Compaction:
        return Compaction(compact_at_tokens=5, uncompacted_runs=1, model=RecordingModel("SUMMARY"))

    def _agent(self, db: SqliteDb) -> Agent:
        return Agent(
            id="a", name="A", model=RecordingModel(), db=db, add_history_to_context=True, compaction=self._compaction()
        )

    def _team(self, db: SqliteDb) -> Team:
        member = Agent(id="m", name="M", model=RecordingModel())
        return Team(
            id="t",
            name="T",
            members=[member],
            model=RecordingModel(),
            db=db,
            add_history_to_context=True,
            compaction=self._compaction(),
        )

    @pytest.mark.parametrize("make", ["_agent", "_team"])
    def test_temporary_run_folds_without_writing_a_record(self, db: SqliteDb, make: str):
        runner = getattr(self, make)(db)
        for text in ("first stored turn", "second stored turn"):
            runner.run(text, session_id="s1")
        before = _compaction_rows(db, "s1")

        output = runner.run("private question", session_id="s1", store_run=False)

        assert output.compaction is not None
        assert _compaction_rows(db, "s1") == before
        assert _runs(db, "s1") == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("make", ["_agent", "_team"])
    async def test_temporary_run_folds_without_writing_a_record_async(self, db: SqliteDb, make: str):
        runner = getattr(self, make)(db)
        for text in ("first stored turn", "second stored turn"):
            await runner.arun(text, session_id="s1")
        before = _compaction_rows(db, "s1")

        output = await runner.arun("private question", session_id="s1", store_run=False)

        assert output.compaction is not None
        assert _compaction_rows(db, "s1") == before
        assert _runs(db, "s1") == 2

    def test_stored_run_still_writes_its_record(self, db: SqliteDb):
        agent = self._agent(db)
        for text in ("first stored turn", "second stored turn", "third stored turn"):
            output = agent.run(text, session_id="s1")

        assert output.compaction is not None
        assert len(_compaction_rows(db, "s1")) >= 1


def _agent_sessions(db: SqliteDb) -> int:
    sessions = db.get_sessions(session_type=SessionType.AGENT)
    rows = sessions[0] if isinstance(sessions, tuple) else sessions
    return len(rows)


class TestReasoningAgent:
    """A configured reasoning agent with its own database runs temporarily when the run it reasons for does."""

    def _manager(self, db: SqliteDb, monkeypatch, store_run: bool) -> ReasoningManager:
        reasoner = Agent(id="reasoner", name="Reasoner", model=RecordingModel("thinking"), db=db)
        run_context = RunContext(run_id="r1", session_id="s1", store_run=store_run)
        manager = ReasoningManager(ReasoningConfig(reasoning_agent=reasoner, run_context=run_context, telemetry=False))
        monkeypatch.setattr(manager, "_detect_model_type", lambda model: "openai")

        async def adetect(model):
            return "openai"

        monkeypatch.setattr(manager, "_adetect_model_type", adetect)
        return manager

    @pytest.mark.parametrize("store_run, sessions", [(False, 0), (True, 1)])
    def test_native_reasoning_follows_the_option(self, db: SqliteDb, monkeypatch, store_run: bool, sessions: int):
        manager = self._manager(db, monkeypatch, store_run)

        result = manager.get_native_reasoning(RecordingModel(), [Message(role="user", content="private input")])

        assert result.message is not None
        assert _agent_sessions(db) == sessions

    @pytest.mark.asyncio
    @pytest.mark.parametrize("store_run, sessions", [(False, 0), (True, 1)])
    async def test_native_reasoning_follows_the_option_async(
        self, db: SqliteDb, monkeypatch, store_run: bool, sessions: int
    ):
        manager = self._manager(db, monkeypatch, store_run)

        result = await manager.aget_native_reasoning(RecordingModel(), [Message(role="user", content="private input")])

        assert result.message is not None
        assert _agent_sessions(db) == sessions

    def test_streamed_native_reasoning_follows_the_option(self, db: SqliteDb, monkeypatch):
        manager = self._manager(db, monkeypatch, store_run=False)

        events = list(
            manager.stream_native_reasoning(RecordingModel(), [Message(role="user", content="private input")])
        )

        assert events
        assert _agent_sessions(db) == 0
