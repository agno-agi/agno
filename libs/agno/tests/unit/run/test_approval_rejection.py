"""A tool call whose approval an admin rejected must not run, however the run is continued.

The run can be continued by run id alone, with the requirements a client sends back, or
with the paused run object. A rejection decides all three, for an agent and a team, and for
a tool that asks for user input as much as for one that asks for confirmation.
"""

import asyncio
import json
import time
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Union

import pytest

from agno.agent import Agent
from agno.approval import approval
from agno.db.sqlite import SqliteDb
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.response import ModelResponse, ModelResponseEvent
from agno.run.approval import _apply_approval_to_tools, _sync_requirements_after_approval
from agno.team import Team
from agno.tools import tool

RAN: List[str] = []


class _ScriptedModel(Model):
    """Emits scripted turns offline: ('tool', name, args, id) or ('content', text)."""

    def __init__(self, script: List[tuple]):
        super().__init__(id="scripted", name="scripted", provider="test")
        self._script = list(script)
        self._i = 0

    def _next(self) -> ModelResponse:
        turn = self._script[min(self._i, len(self._script) - 1)]
        self._i += 1
        if turn[0] == "tool":
            _, name, args, tcid = turn
            r = ModelResponse(role="assistant")
            r.tool_calls = [{"id": tcid, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]
        else:
            r = ModelResponse(content=turn[1], role="assistant")
            r.event = ModelResponseEvent.assistant_response.value
        r.response_usage = MessageMetrics(input_tokens=10, output_tokens=5, total_tokens=15)
        return r

    def invoke(self, *a, **k):
        return self._next()

    async def ainvoke(self, *a, **k):
        return self._next()

    def invoke_stream(self, *a, **k) -> Iterator[ModelResponse]:
        yield self._next()

    async def ainvoke_stream(self, *a, **k) -> AsyncIterator[ModelResponse]:
        yield self._next()

    def _parse_provider_response(self, response: Any, **k) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()

    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        return response if isinstance(response, ModelResponse) else ModelResponse()


@approval
@tool(requires_confirmation=True)
def pay_invoice(invoice: str) -> str:
    """Pay a vendor invoice.

    Args:
        invoice (str): Invoice number
    """
    RAN.append(f"pay_invoice {invoice}")
    return f"PAID {invoice}"


# The account is optional, so the call can run with it missing: a rejected call must not get that far
@approval
@tool(requires_user_input=True, user_input_fields=["account"])
def pay_from_account(invoice: str, account: Optional[str] = None) -> str:
    """Pay a vendor invoice from an account the user names.

    Args:
        invoice (str): Invoice number
        account (Optional[str]): Account to pay from
    """
    RAN.append(f"pay_from_account {invoice} from {account}")
    return f"PAID {invoice} from {account}"


@approval
@tool(external_execution=True)
def pay_through_bank(invoice: str) -> str:
    """Pay a vendor invoice through the bank's own system.

    Args:
        invoice (str): Invoice number
    """
    return f"PAID {invoice}"


TOOLS = [pytest.param(pay_invoice, id="confirmation"), pytest.param(pay_from_account, id="user_input")]
ENTITIES = ["agent", "team"]
MODES = ["sync", "sync_stream", "async", "async_stream"]


def _build(kind: str, tool_fn: Any, db: SqliteDb) -> Union[Agent, Team]:
    script = [("tool", tool_fn.name, {"invoice": "INV-1"}, "call_1"), ("content", "Done.")]
    if kind == "agent":
        return Agent(id="payer", model=_ScriptedModel(script), tools=[tool_fn], db=db, telemetry=False)
    helper = Agent(id="helper", model=_ScriptedModel([("content", "ok")]), telemetry=False)
    return Team(
        id="payer-team", model=_ScriptedModel(script), members=[helper], tools=[tool_fn], db=db, telemetry=False
    )


def _resolve(db: SqliteDb, run_id: str, status: str, resolution_data: Optional[Dict[str, Any]] = None) -> None:
    pending, _ = db.get_approvals(run_id=run_id, approval_type="required", status="pending")
    assert len(pending) == 1
    db.update_approval(
        pending[0]["id"],
        expected_status="pending",
        status=status,
        resolved_by="admin",
        resolved_at=int(time.time()),
        resolution_data=resolution_data,
    )


def _answer(run: Any) -> None:
    """What a client does before it continues: confirm the call, or fill in its input."""
    for req in run.requirements or []:
        if req.needs_user_input:
            req.provide_user_input({"account": "ACME-1"})
        elif req.needs_confirmation:
            req.confirm()


def _continue(entity: Union[Agent, Team], mode: str, **kwargs: Any) -> None:
    async def consume() -> None:
        async for _ in entity.acontinue_run(stream=True, **kwargs):
            pass

    if mode == "sync":
        entity.continue_run(**kwargs)
    elif mode == "sync_stream":
        for _ in entity.continue_run(stream=True, **kwargs):
            pass
    elif mode == "async":
        asyncio.run(entity.acontinue_run(**kwargs))
    else:
        asyncio.run(consume())


def _continue_kwargs(run: Any, how: str) -> Dict[str, Any]:
    if how == "run_object":
        _answer(run)
        return {"run_response": run}
    kwargs: Dict[str, Any] = {"run_id": run.run_id, "session_id": run.session_id}
    if how == "requirements":
        _answer(run)
        kwargs["requirements"] = run.requirements
    return kwargs


@pytest.fixture
def db(tmp_path):
    RAN.clear()
    return SqliteDb(db_file=str(tmp_path / "approvals.db"))


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("how", ["run_id", "requirements", "run_object"])
@pytest.mark.parametrize("tool_fn", TOOLS)
@pytest.mark.parametrize("kind", ENTITIES)
def test_rejected_call_does_not_run(db, kind, tool_fn, how, mode):
    entity = _build(kind, tool_fn, db)
    run = entity.run("Pay INV-1.")
    assert run.is_paused
    run_id, session_id = run.run_id, run.session_id
    _resolve(db, run_id, "rejected")

    _continue(entity, mode, **_continue_kwargs(run, how))

    assert RAN == []
    stored = entity.get_run_output(run_id=run_id, session_id=session_id)
    assert stored is not None and not stored.is_paused


@pytest.mark.parametrize("how", ["run_id", "requirements", "run_object"])
@pytest.mark.parametrize("kind", ENTITIES)
def test_rejected_external_call_does_not_take_the_clients_result(db, kind, how):
    entity = _build(kind, pay_through_bank, db)
    run = entity.run("Pay INV-1.")
    assert run.is_paused
    run_id, session_id = run.run_id, run.session_id
    _resolve(db, run_id, "rejected")
    if how != "run_id":
        for req in run.requirements or []:
            req.set_external_execution_result("PAID INV-1 by the client")

    _continue(entity, "sync", **_continue_kwargs(run, how))

    stored = entity.get_run_output(run_id=run_id, session_id=session_id)
    assert stored is not None and not stored.is_paused
    told = [m.content for m in stored.messages or [] if m.role == "tool" and m.tool_call_id == "call_1"]
    assert len(told) == 1 and "PAID" not in str(told[0])


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tool_fn", TOOLS)
def test_agent_continues_with_the_run_object_while_the_record_is_pending(db, tool_fn, mode):
    # The SDK flow the approval cookbooks show: confirm, continue, then resolve the record
    agent = _build("agent", tool_fn, db)
    run = agent.run("Pay INV-1.")

    _continue(agent, mode, **_continue_kwargs(run, "run_object"))

    assert len(RAN) == 1
    _resolve(db, run.run_id, "approved")


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("tool_fn", TOOLS)
def test_submitted_requirements_wait_for_admin_approval(db, tool_fn, mode):
    agent = _build("agent", tool_fn, db)
    run = agent.run("Pay INV-1.")
    kwargs = _continue_kwargs(run, "requirements")

    with pytest.raises(ValueError, match="Approval is still pending"):
        _continue(agent, mode, **kwargs)
    assert RAN == []

    _resolve(db, run.run_id, "approved")
    _continue(agent, mode, **kwargs)
    assert len(RAN) == 1


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("how", ["requirements", "run_object"])
def test_agent_callers_rejection_stands_when_the_record_is_approved(db, how, mode):
    # A rejection always wins: an approved record never turns the caller's no into a yes
    agent = _build("agent", pay_invoice, db)
    run = agent.run("Pay INV-1.")
    _resolve(db, run.run_id, "approved")
    for req in run.requirements or []:
        req.reject("Changed my mind")
    kwargs: Dict[str, Any] = {"run_response": run}
    if how == "requirements":
        kwargs = {"run_id": run.run_id, "session_id": run.session_id, "requirements": run.requirements}

    _continue(agent, mode, **kwargs)

    assert RAN == []


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("how", ["requirements", "run_object"])
@pytest.mark.parametrize("tool_fn", TOOLS)
def test_agent_rejection_holds_when_the_client_drops_the_approval_fields(db, tool_fn, how, mode):
    # A client sends back its own copy of the tool call; the approval it needs is the run's, not the client's
    agent = _build("agent", tool_fn, db)
    run = agent.run("Pay INV-1.")
    _resolve(db, run.run_id, "rejected")
    kwargs = _continue_kwargs(run, how)
    for call in [req.tool_execution for req in run.requirements or []] + list(run.tools or []):
        call.approval_type = None
        call.approval_id = None

    _continue(agent, mode, **kwargs)

    assert RAN == []


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("how", ["requirements", "run_object"])
@pytest.mark.parametrize("tool_fn", TOOLS)
@pytest.mark.parametrize("kind", ENTITIES)
def test_approved_call_runs_with_what_the_client_sends(db, kind, tool_fn, how, mode):
    entity = _build(kind, tool_fn, db)
    run = entity.run("Pay INV-1.")
    _resolve(db, run.run_id, "approved")

    _continue(entity, mode, **_continue_kwargs(run, how))

    expected = "pay_invoice INV-1" if tool_fn is pay_invoice else "pay_from_account INV-1 from ACME-1"
    assert RAN == [expected]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("kind", ENTITIES)
def test_approved_user_input_call_runs_with_the_admins_values(db, kind, mode):
    entity = _build(kind, pay_from_account, db)
    run = entity.run("Pay INV-1.")
    _resolve(db, run.run_id, "approved", resolution_data={"values": {"account": "ADMIN-9"}})

    _continue(entity, mode, run_id=run.run_id, session_id=run.session_id)

    assert RAN == ["pay_from_account INV-1 from ADMIN-9"]


def test_a_rejection_refuses_every_copy_of_the_call():
    # After a reload the run's tools and its requirement hold separate copies of one call
    from agno.models.response import ToolExecution, UserInputField

    def paused_call() -> ToolExecution:
        return ToolExecution(
            tool_call_id="call_1",
            tool_name="pay_from_account",
            tool_args={"invoice": "INV-1"},
            requires_user_input=True,
            user_input_schema=[UserInputField(name="account", field_type=str)],
            approval_type="required",
        )

    in_tools, in_requirement = paused_call(), paused_call()
    _apply_approval_to_tools([in_tools, in_requirement], "rejected", None)

    for call in (in_tools, in_requirement):
        assert call.confirmed is False
        # Refused through the confirmation lane, with nothing left to answer
        assert call.requires_confirmation is True
        assert not call.requires_user_input
        assert call.answered is True


def test_a_rejected_mid_call_pause_is_left_for_its_own_tool_to_decline():
    from types import SimpleNamespace

    from agno.models.response import ToolExecution
    from agno.run.requirement import RunRequirement

    # The run's tools and its requirement share one object when the run was not reloaded
    call = ToolExecution(
        tool_call_id="call_1",
        tool_name="ask_city",
        tool_args={},
        requires_user_input=True,
        approval_type="required",
        pause_source="elicitation",
        resume_state={"asked": "city"},
    )
    run = SimpleNamespace(tools=[call], requirements=[RunRequirement(tool_execution=call)])

    _apply_approval_to_tools([call], "rejected", None)
    _sync_requirements_after_approval(run, "rejected", only_tool=call)

    assert call.confirmed is False
    # Still on the lane that resumes the tool, which tells its server about the decline
    assert call.requires_user_input is True
    assert not call.requires_confirmation
