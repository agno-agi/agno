"""Unit tests ensuring Agent(retries=N) does not replay tool calls that already executed."""

from typing import Any, AsyncIterator, Iterator, List, Union


from agno.agent.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.base import Model
from agno.models.response import ModelResponse
from agno.run.base import RunStatus
from agno.tools import tool


class ScriptedModel(Model):
    """Deterministic offline model: pops responses/exceptions in order."""

    def __init__(self, responses: List[Union[ModelResponse, Exception]]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self.instructions = None
        self._responses = list(responses)
        self.call_count = 0

    def get_instructions_for_model(self, *args, **kwargs):
        return None

    def get_system_message_for_model(self, *args, **kwargs):
        return None

    async def aget_instructions_for_model(self, *args, **kwargs):
        return None

    async def aget_system_message_for_model(self, *args, **kwargs):
        return None

    def parse_args(self, *args, **kwargs):
        return {}

    def _next(self) -> ModelResponse:
        self.call_count += 1
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def invoke(self, *args, **kwargs) -> ModelResponse:
        return self._next()

    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        return self._next()

    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        yield self._next()

    async def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        yield self._next()

    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        return response

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response


def _tool_call(name: str, arguments: str = "{}", call_id: str = "call_1") -> ModelResponse:
    return ModelResponse(
        role="assistant",
        tool_calls=[{"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}],
    )


def _alternating_fail_responses(tool_name: str, attempts: int = 3) -> List[Union[ModelResponse, Exception]]:
    out: List[Union[ModelResponse, Exception]] = []
    for i in range(attempts):
        out.append(_tool_call(tool_name, "{}", call_id=f"call_{i + 1}"))
        out.append(RuntimeError(f"upstream failure {i + 1}"))
    return out


# ------------------------------------------------------------------
# Core bug: do not replay completed tool calls across all 8 paths
# ------------------------------------------------------------------


def test_run_does_not_replay_executed_tool_on_retry():
    executions: List[str] = []

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel(_alternating_fail_responses("charge_card"))
    agent = Agent(model=model, tools=[charge_card], retries=2, delay_between_retries=0, telemetry=False)

    out = agent.run("charge the card")
    assert out.status == RunStatus.error
    assert len(executions) == 1
    assert model.call_count == 2


def test_run_stream_does_not_replay_executed_tool_on_retry():
    executions: List[str] = []

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel(_alternating_fail_responses("charge_card"))
    agent = Agent(model=model, tools=[charge_card], retries=2, delay_between_retries=0, telemetry=False)

    events = list(agent.run("charge the card", stream=True, stream_events=True))
    assert any(getattr(e, "event", None) == "RunError" for e in events)
    assert len(executions) == 1
    assert model.call_count == 2


async def test_arun_does_not_replay_executed_tool_on_retry():
    executions: List[str] = []

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel(_alternating_fail_responses("charge_card"))
    agent = Agent(model=model, tools=[charge_card], retries=2, delay_between_retries=0, telemetry=False)

    out = await agent.arun("charge the card")
    assert out.status == RunStatus.error
    assert len(executions) == 1
    assert model.call_count == 2


async def test_arun_stream_does_not_replay_executed_tool_on_retry():
    executions: List[str] = []

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel(_alternating_fail_responses("charge_card"))
    agent = Agent(model=model, tools=[charge_card], retries=2, delay_between_retries=0, telemetry=False)

    events = [e async for e in agent.arun("charge the card", stream=True, stream_events=True)]
    assert any(getattr(e, "event", None) == "RunError" for e in events)
    assert len(executions) == 1
    assert model.call_count == 2


def test_continue_run_does_not_replay_executed_tool_on_retry(tmp_path):
    executions: List[str] = []

    @tool(requires_confirmation=True)
    def approve_step() -> str:
        """Approve step."""
        return "approved"

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel([_tool_call("approve_step", "{}", "call_0")] + _alternating_fail_responses("charge_card"))
    agent = Agent(
        model=model,
        tools=[approve_step, charge_card],
        db=SqliteDb(db_file=str(tmp_path / "agent.db")),
        retries=2,
        delay_between_retries=0,
        telemetry=False,
    )

    paused = agent.run("start", session_id="s1")
    for req in paused.active_requirements:
        req.confirm()

    out = agent.continue_run(run_response=paused, session_id="s1")
    assert out.status == RunStatus.error
    assert len(executions) == 1


def test_continue_run_stream_does_not_replay_executed_tool_on_retry(tmp_path):
    executions: List[str] = []

    @tool(requires_confirmation=True)
    def approve_step() -> str:
        """Approve step."""
        return "approved"

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel([_tool_call("approve_step", "{}", "call_0")] + _alternating_fail_responses("charge_card"))
    agent = Agent(
        model=model,
        tools=[approve_step, charge_card],
        db=SqliteDb(db_file=str(tmp_path / "agent.db")),
        retries=2,
        delay_between_retries=0,
        telemetry=False,
    )

    paused = agent.run("start", session_id="s2")
    for req in paused.active_requirements:
        req.confirm()

    events = list(agent.continue_run(run_response=paused, session_id="s2", stream=True, stream_events=True))
    assert any(getattr(e, "event", None) == "RunError" for e in events)
    assert len(executions) == 1


async def test_acontinue_run_does_not_replay_executed_tool_on_retry(tmp_path):
    executions: List[str] = []

    @tool(requires_confirmation=True)
    def approve_step() -> str:
        """Approve step."""
        return "approved"

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel([_tool_call("approve_step", "{}", "call_0")] + _alternating_fail_responses("charge_card"))
    agent = Agent(
        model=model,
        tools=[approve_step, charge_card],
        db=SqliteDb(db_file=str(tmp_path / "agent.db")),
        retries=2,
        delay_between_retries=0,
        telemetry=False,
    )

    paused = await agent.arun("start", session_id="s3")
    for req in paused.active_requirements:
        req.confirm()

    out = await agent.acontinue_run(run_response=paused, session_id="s3")
    assert out.status == RunStatus.error
    assert len(executions) == 1


async def test_acontinue_run_stream_does_not_replay_executed_tool_on_retry(tmp_path):
    executions: List[str] = []

    @tool(requires_confirmation=True)
    def approve_step() -> str:
        """Approve step."""
        return "approved"

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel([_tool_call("approve_step", "{}", "call_0")] + _alternating_fail_responses("charge_card"))
    agent = Agent(
        model=model,
        tools=[approve_step, charge_card],
        db=SqliteDb(db_file=str(tmp_path / "agent.db")),
        retries=2,
        delay_between_retries=0,
        telemetry=False,
    )

    paused = await agent.arun("start", session_id="s4")
    for req in paused.active_requirements:
        req.confirm()

    events = [
        e async for e in agent.acontinue_run(run_response=paused, session_id="s4", stream=True, stream_events=True)
    ]
    assert any(getattr(e, "event", None) == "RunError" for e in events)
    assert len(executions) == 1


# ------------------------------------------------------------------
# Boundary cases and positive controls
# ------------------------------------------------------------------


def test_run_does_not_replay_tool_that_raised_after_side_effect():
    """A tool that executed and raised (e.g. lost HTTP response after commit) must not be blindly replayed."""
    committed: List[str] = []

    def charge_and_drop() -> str:
        """Commit side effect then fail reading response."""
        committed.append("committed")
        raise ConnectionError("connection reset after commit")

    model = ScriptedModel(_alternating_fail_responses("charge_and_drop"))
    agent = Agent(model=model, tools=[charge_and_drop], retries=2, delay_between_retries=0, telemetry=False)

    out = agent.run("charge")
    assert out.status == RunStatus.error
    assert len(committed) == 1


def test_run_still_retries_when_failure_occurs_before_any_tool_executes():
    """Positive control: transient model errors before tool execution still retry normally."""
    executions: List[str] = []

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = ScriptedModel(
        [
            RuntimeError("transient 500"),
            _tool_call("charge_card", "{}", "call_1"),
            ModelResponse(role="assistant", content="all done"),
        ]
    )
    agent = Agent(model=model, tools=[charge_card], retries=2, delay_between_retries=0, telemetry=False)

    out = agent.run("charge")
    assert out.status == RunStatus.completed
    assert out.content == "all done"
    assert len(executions) == 1


def test_run_still_retries_when_only_prior_turn_history_has_tool_messages(tmp_path):
    """Tool messages from earlier turns in session history must not block retries on a new turn."""
    executions: List[str] = []

    def lookup() -> str:
        """Lookup info."""
        executions.append("lookup")
        return "info"

    model = ScriptedModel(
        [
            # Turn 1: executes lookup and completes
            _tool_call("lookup", "{}", "call_1"),
            ModelResponse(role="assistant", content="turn 1 ok"),
            # Turn 2: fails before any tool executes, then succeeds on retry
            RuntimeError("transient 500 on turn 2"),
            ModelResponse(role="assistant", content="turn 2 ok"),
        ]
    )
    agent = Agent(
        model=model,
        tools=[lookup],
        db=SqliteDb(db_file=str(tmp_path / "history.db")),
        add_history_to_context=True,
        retries=1,
        delay_between_retries=0,
        telemetry=False,
    )

    out1 = agent.run("turn 1", session_id="multi")
    assert out1.status == RunStatus.completed
    assert len(executions) == 1

    out2 = agent.run("turn 2", session_id="multi")
    assert out2.status == RunStatus.completed
    assert out2.content == "turn 2 ok"
    assert len(executions) == 1


def test_run_still_retries_when_nonexistent_tool_was_not_executed():
    """Synthetic tool error messages for unknown tools did not execute any tool, so retry stays allowed."""
    model = ScriptedModel(
        [
            _tool_call("does_not_exist", "{}", "call_1"),
            RuntimeError("transient 500"),
            ModelResponse(role="assistant", content="recovered"),
        ]
    )
    agent = Agent(model=model, tools=[], retries=1, delay_between_retries=0, telemetry=False)

    out = agent.run("hello")
    assert out.status == RunStatus.completed
    assert out.content == "recovered"


def test_persisted_run_keeps_single_tool_record_matching_execution(tmp_path):
    """After skipping retry, the persisted ERROR run retains the single executed tool message."""
    executions: List[str] = []

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged-receipt-1"

    db = SqliteDb(db_file=str(tmp_path / "audit.db"))
    model = ScriptedModel(_alternating_fail_responses("charge_card"))
    agent = Agent(model=model, tools=[charge_card], db=db, retries=2, delay_between_retries=0, telemetry=False)

    out = agent.run("charge", session_id="audit")
    assert out.status == RunStatus.error
    assert len(executions) == 1

    tool_msgs = [m for m in (out.messages or []) if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert tool_msgs[0].content == "charged-receipt-1"


def test_run_does_not_replay_generator_tool_that_yielded_then_raised():
    """A generator tool that commits a side effect, yields, then raises must not be replayed on retry."""
    effects: List[str] = []

    def streaming_charge():
        """Commit side effect, yield progress, then fail."""
        effects.append("committed")
        yield "processing"
        raise RuntimeError("stream interrupted after commit")

    model = ScriptedModel(_alternating_fail_responses("streaming_charge"))
    agent = Agent(model=model, tools=[streaming_charge], retries=2, delay_between_retries=0, telemetry=False)

    out = agent.run("charge")
    assert out.status == RunStatus.error
    assert len(effects) == 1


async def test_acontinue_run_by_id_does_not_replay_approved_tool_when_checkpoint_fails(tmp_path, monkeypatch):
    """If a confirmed tool runs during uncached acontinue_run(run_id=...) and checkpointing raises before the model call,
    the retry guard must not replay the update batch."""
    import agno.agent._run as run_mod

    executions: List[str] = []

    @tool(requires_confirmation=True)
    def approve_charge() -> str:
        """Charge after confirmation."""
        executions.append("charged")
        return "charged"

    async def failing_checkpoint(*args, **kwargs):
        raise RuntimeError("checkpoint write failed")

    db = SqliteDb(db_file=str(tmp_path / "continue_fail.db"))
    model = ScriptedModel(
        [
            _tool_call("approve_charge", "{}", "call_0"),
            ModelResponse(role="assistant", content="done"),
        ]
    )
    agent = Agent(
        model=model,
        tools=[approve_charge],
        db=db,
        cache_session=False,
        retries=2,
        delay_between_retries=0,
        telemetry=False,
    )

    paused = await agent.arun("charge", session_id="s-cont-fail")
    for req in paused.active_requirements:
        req.confirm()

    monkeypatch.setattr(run_mod, "acheckpoint_resolved_tools", failing_checkpoint)
    out = await agent.acontinue_run(
        run_id=paused.run_id,
        requirements=paused.requirements,
        session_id="s-cont-fail",
    )
    assert out.status == RunStatus.error
    assert len(executions) == 1


def test_run_still_retries_when_history_messages_are_rebuilt_before_failure(tmp_path):
    """Rebuilding run_messages with equivalent Message objects before a failure must not disable retries."""
    from agno.models.message import Message

    executions: List[str] = []

    class RebuildingModel(ScriptedModel):
        def invoke(self, *args, **kwargs) -> ModelResponse:
            messages = kwargs.get("messages")
            if messages is not None:
                # Replace every message in place with a fresh equivalent Message (new id() and new Message.id).
                messages[:] = [
                    Message(
                        role=m.role,
                        content=m.content,
                        tool_call_id=m.tool_call_id,
                        tool_calls=m.tool_calls,
                        tool_name=m.tool_name,
                        tool_args=m.tool_args,
                        tool_call_error=m.tool_call_error,
                        from_history=m.from_history,
                    )
                    for m in messages
                ]
            return self._next()

    def lookup() -> str:
        """Lookup info."""
        executions.append("lookup")
        return "info"

    model = RebuildingModel(
        [
            # Turn 1: executes lookup and completes
            _tool_call("lookup", "{}", "call_1"),
            ModelResponse(role="assistant", content="turn 1 ok"),
            # Turn 2: messages are rebuilt in place before model raises, then retry succeeds
            RuntimeError("transient 500 after rebuild"),
            ModelResponse(role="assistant", content="turn 2 ok"),
        ]
    )
    agent = Agent(
        model=model,
        tools=[lookup],
        db=SqliteDb(db_file=str(tmp_path / "rebuild.db")),
        add_history_to_context=True,
        retries=1,
        delay_between_retries=0,
        telemetry=False,
    )

    out1 = agent.run("turn 1", session_id="rebuild-s")
    assert out1.status == RunStatus.completed
    assert len(executions) == 1

    out2 = agent.run("turn 2", session_id="rebuild-s")
    assert out2.status == RunStatus.completed
    assert out2.content == "turn 2 ok"
    assert len(executions) == 1


def test_run_still_retries_when_history_tool_without_call_id_is_rebuilt_before_failure():
    """Fallback key without tool_call_id still matches rebuilt historical tool messages and catches new ones."""
    from agno.agent._run import _executed_tools_in_attempt, _snapshot_tool_messages
    from agno.models.message import Message
    from agno.run.messages import RunMessages

    hist_id_msg = Message(
        role="tool", tool_call_id="call_hist", tool_name="lookup", content="raw", tool_call_error=False
    )
    hist_no_id_msg = Message(
        role="tool", tool_call_id=None, tool_name="lookup", content=[{"a": 1, "b": 2}], tool_call_error=False
    )
    rm = RunMessages(messages=[hist_id_msg, hist_no_id_msg])
    snapshot = _snapshot_tool_messages(rm, "tool")

    # Rebuild with new objects: tool_call_id takes precedence even if content changes (e.g. compression),
    # and structured content without tool_call_id matches regardless of dict key order.
    rm.messages[:] = [
        Message(role="tool", tool_call_id="call_hist", tool_name="lookup", content="compressed", tool_call_error=False),
        Message(role="tool", tool_call_id=None, tool_name="lookup", content=[{"b": 2, "a": 1}], tool_call_error=False),
    ]
    assert _executed_tools_in_attempt(rm, snapshot, "tool") == []

    # Appending an actually executed second call without tool_call_id is still detected.
    new_msg = Message(
        role="tool", tool_call_id=None, tool_name="lookup", content=[{"a": 1, "b": 2}], tool_call_error=False
    )
    rm.messages.append(new_msg)
    assert _executed_tools_in_attempt(rm, snapshot, "tool") == [new_msg]


def test_run_blocks_retry_when_rebuilt_history_and_new_tool_share_call_id(tmp_path):
    """Even if a new tool call reuses a historical tool_call_id after message rebuild, retry is still skipped."""
    from agno.models.message import Message

    executions: List[str] = []

    class RebuildingModel(ScriptedModel):
        def invoke(self, *args, **kwargs) -> ModelResponse:
            messages = kwargs.get("messages")
            if messages is not None:
                messages[:] = [Message.from_dict(m.to_dict()) for m in messages]
            return self._next()

    def charge_card() -> str:
        """Charge the card."""
        executions.append("charged")
        return "charged"

    model = RebuildingModel(
        [
            # Turn 1: executes charge_card with call_1 and completes
            _tool_call("charge_card", "{}", "call_1"),
            ModelResponse(role="assistant", content="turn 1 ok"),
            # Turn 2: executes charge_card again reusing call_1, then fails
            _tool_call("charge_card", "{}", "call_1"),
            RuntimeError("upstream failure"),
            _tool_call("charge_card", "{}", "call_1"),
            RuntimeError("upstream failure 2"),
        ]
    )
    agent = Agent(
        model=model,
        tools=[charge_card],
        db=SqliteDb(db_file=str(tmp_path / "reuse_id.db")),
        add_history_to_context=True,
        retries=2,
        delay_between_retries=0,
        telemetry=False,
    )

    out1 = agent.run("charge 1", session_id="reuse-s")
    assert out1.status == RunStatus.completed
    assert len(executions) == 1

    out2 = agent.run("charge 2", session_id="reuse-s")
    assert out2.status == RunStatus.error
    assert len(executions) == 2  # 1 from turn 1 + 1 from turn 2 (not replayed)
