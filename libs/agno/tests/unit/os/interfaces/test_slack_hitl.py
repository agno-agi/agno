import asyncio
import json
import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import AsyncMock, Mock, patch

import pytest

pytest.importorskip("slack_sdk", reason="slack_sdk not installed")

from agno.models.response import ToolExecution
from agno.os.interfaces.slack import hitl, security
from agno.os.interfaces.slack.context import EventContext
from agno.os.interfaces.slack.executor import DecisionRefused
from agno.os.interfaces.slack.handlers import _NOT_LINKED_MESSAGE
from agno.os.interfaces.slack.ids import (
    ACTION_CHECK_STATUS,
    ACTION_DISMISS,
    ACTION_ROW_APPROVE,
    ACTION_ROW_REJECT,
    ACTION_SUBMIT,
    encode_admin_approval_button_value,
    encode_row_button_value,
    encode_submit_button_value,
    row_block_id,
)
from agno.os.interfaces.slack.pause import post_pause_card
from agno.run.agent import (
    RunCompletedEvent,
    RunContentEvent,
    RunContinuedEvent,
    RunErrorEvent,
    RunPausedEvent,
)
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement

from .conftest import make_async_client_mock, make_ctx, make_event_context, make_service_account

OWNER = "U123"
SESSION_ID = "agent-1:C123:111.222"


def _make_requirement(req_id: str = "r1", **tool_overrides: Any) -> RunRequirement:
    defaults = {"tool_name": "delete_file", "tool_args": {"path": "/tmp/demo.txt"}, "requires_confirmation": True}
    defaults.update(tool_overrides)
    return RunRequirement(tool_execution=ToolExecution(**defaults), id=req_id)


def _paused_run(requirements: List[RunRequirement], user_id: str = OWNER, status: Any = RunStatus.paused) -> Mock:
    return Mock(
        run_id="run-1",
        session_id=SESSION_ID,
        user_id=user_id,
        status=status,
        active_requirements=requirements,
        content="",
    )


def _make_entity(run_output: Any = None) -> AsyncMock:
    entity = AsyncMock()
    entity.id = "agent-1"
    entity.name = "Test Agent"
    entity.db = None
    entity._uses_native_hitl = False
    entity.aget_session = AsyncMock(return_value=None)
    entity.aget_run_output = AsyncMock(return_value=run_output)
    return entity


def _submit_payload(
    blocks: List[Dict[str, Any]],
    user: str = OWNER,
    awaiting_ts: Optional[str] = "await-1",
    owner: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "type": "block_actions",
        "team": {"id": "T123"},
        "user": {"id": user},
        "channel": {"id": "C123"},
        "message": {"ts": "222.333", "thread_ts": "111.222", "blocks": blocks},
        "state": {"values": {}},
        "actions": [
            {
                "action_id": ACTION_SUBMIT,
                "block_id": "pause:run-1",
                "value": encode_submit_button_value("run-1", awaiting_ts, owner),
            }
        ],
    }


def _approved_blocks() -> List[Dict[str, Any]]:
    return [{"type": "section", "block_id": row_block_id("r1", "confirmation", decided="approve")}]


def _row_payload(action_id: str, user: str = OWNER) -> Dict[str, Any]:
    return {
        "type": "block_actions",
        "team": {"id": "T123"},
        "user": {"id": user},
        "channel": {"id": "C123"},
        "message": {
            "ts": "222.333",
            "thread_ts": "111.222",
            "blocks": [
                {
                    "type": "card",
                    "block_id": "rowact:r1:confirmation",
                    "title": {"type": "mrkdwn", "text": "*delete_file*"},
                    "body": {"type": "mrkdwn", "text": "path=/tmp/demo.txt"},
                    "actions": [],
                }
            ],
        },
        "actions": [{"action_id": action_id, "value": encode_row_button_value("r1", "run-1", "await-1", OWNER)}],
    }


def _check_status_payload(user: str = OWNER, awaiting_ts: Optional[str] = "await-1") -> Dict[str, Any]:
    return {
        "type": "block_actions",
        "team": {"id": "T123"},
        "user": {"id": user},
        "channel": {"id": "C123"},
        "message": {
            "ts": "222.333",
            "thread_ts": "111.222",
            "blocks": [
                {
                    "type": "card",
                    "block_id": "admin_approval:r1",
                    "title": {"text": "*deploy_schema*"},
                    "body": {"text": "Args: table=users"},
                }
            ],
        },
        "actions": [
            {
                "action_id": ACTION_CHECK_STATUS,
                "value": encode_admin_approval_button_value("appr-1", "r1", "run-1", awaiting_ts, OWNER),
            }
        ],
    }


class FakeContinue:
    """Stands in for executor.continue_run: records each call and accepts like the pipeline does."""

    def __init__(self, result: bool = True, refuse: bool = False, gate: Optional[asyncio.Event] = None):
        self.result = result
        self.refuse = refuse
        self.gate = gate
        self.calls: List[Dict[str, Any]] = []

    async def __call__(
        self,
        event_context,
        client,
        ctx,
        requirements,
        *,
        decisions=None,
        before_continue=None,
        on_accepted=None,
        clicker=None,
    ) -> bool:
        self.calls.append(
            {"event_context": event_context, "requirements": requirements, "decisions": decisions, "clicker": clicker}
        )
        if self.refuse:
            # A refusal carries no text; the card says it is no longer active
            raise DecisionRefused()
        if before_continue is not None:
            await before_continue()
        if on_accepted is not None:
            await on_accepted()
        if self.gate is not None:
            await self.gate.wait()
        return self.result


def _ephemerals(client: AsyncMock) -> List[str]:
    return [c.kwargs["text"] for c in client.chat_postEphemeral.call_args_list]


def _parked_event_context(ctx: Any, **park: Any) -> EventContext:
    event_context = make_event_context(
        session_id=SESSION_ID, channel="C123", thread_ts="111.222", message_ts="111.222", owner=OWNER, user_id=OWNER
    )
    ctx.runs.park_paused(event_context, **park)
    return event_context


class TestSubmit:
    @pytest.mark.asyncio
    async def test_submit_approval_continues_run(self):
        requirement = _make_requirement()
        entity = _make_entity(_paused_run([requirement]))
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

        entity.aget_run_output.assert_awaited_with(run_id="run-1", session_id=SESSION_ID)
        assert requirement.confirmation is True
        assert len(fake.calls) == 1
        assert fake.calls[0]["requirements"] == [requirement]
        assert fake.calls[0]["event_context"].owner == OWNER
        client.chat_delete.assert_awaited_once_with(channel="C123", ts="await-1")
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_submit_skips_required_approval_tools(self):
        regular_req = _make_requirement(req_id="r1")
        required_req = _make_requirement(req_id="r2", approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([regular_req, required_req]))
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(
                _submit_payload(_approved_blocks()), make_async_client_mock(), make_ctx(agent=entity)
            )

        assert regular_req.confirmation is True
        assert required_req.confirmation is None
        assert len(fake.calls) == 1

    @pytest.mark.asyncio
    async def test_two_concurrent_submits_continue_once(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        gate = asyncio.Event()
        fake = FakeContinue(gate=gate)

        with patch.object(hitl, "continue_run", new=fake):
            first = asyncio.create_task(hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx))
            while not fake.calls:
                await asyncio.sleep(0)
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)
            gate.set()
            await first

        assert len(fake.calls) == 1
        assert _ephemerals(client) == [hitl._ALREADY_SUBMITTED_MESSAGE]
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_already_submitted_note_is_dismissible_and_posted_at_once(self):
        ctx = make_ctx(agent=_make_entity(_paused_run([_make_requirement()])))
        client = make_async_client_mock()
        ctx.runs.claim_run("run-1")
        sleep = AsyncMock()

        with (
            patch.object(hitl, "continue_run", new=FakeContinue()),
            patch.object(security, "asyncio", SimpleNamespace(sleep=sleep)),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

        assert _ephemerals(client) == [hitl._ALREADY_SUBMITTED_MESSAGE]
        assert client.chat_postEphemeral.call_args.kwargs["blocks"][-1]["elements"][0]["action_id"] == ACTION_DISMISS
        sleep.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_invalid_submit_then_valid_submit_continues_once(self):
        requirement = _make_requirement()
        entity = _make_entity(_paused_run([requirement]))
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()
        undecided = [{"type": "section", "block_id": row_block_id("r1", "confirmation")}]

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(undecided), client, ctx)
            assert fake.calls == []
            assert "Please fix the following" in _ephemerals(client)[0]
            # Each problem is a bullet of the note
            problems = client.chat_postEphemeral.call_args.kwargs["blocks"][0]["elements"][1]
            assert problems["type"] == "rich_text_list" and problems["style"] == "bullet"
            assert len(problems["elements"]) == 1
            # The awaiting indicator stays while the card is still live
            client.chat_delete.assert_not_awaited()
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

        assert len(fake.calls) == 1
        assert requirement.confirmation is True

    @pytest.mark.asyncio
    async def test_approval_write_failure_releases_claim_and_retry_succeeds(self):
        first = _make_requirement(req_id="r1", approval_type="required", approval_id="appr-1")
        second = _make_requirement(req_id="r2", approval_type="required", approval_id="appr-2")
        entity = _make_entity(_paused_run([first, second]))
        rows = {"appr-1": {"status": "pending"}, "appr-2": {"status": "pending"}}
        entity.db = Mock()
        entity.db.get_approval = Mock(side_effect=lambda approval_id: rows[approval_id])
        writes = {"appr-2": [False, True]}

        async def resolve(db, approval_id, status, **kwargs):
            # appr-1 is written once and then reads as already resolved; appr-2 fails on the first write
            if rows[approval_id]["status"] != "pending":
                return None
            if approval_id in writes and not writes[approval_id].pop(0):
                return None
            rows[approval_id] = {"status": status}
            return rows[approval_id]

        decisions = []
        for req_id in ("r1", "r2"):
            decision = Mock(requirement_id=req_id, approved=True, rejected_note=None)
            decision.input_values = decision.external_result = decision.feedback_selections = None
            decisions.append(decision)
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(hitl, "parse_submit_payload", return_value=(decisions, [])),
            patch.object(hitl, "aresolve_approval", new=resolve),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)
            # The refused write keeps the card live; only the retry freezes it
            assert _ephemerals(client) == [hitl.APPROVAL_NOT_RECORDED_MESSAGE]
            client.chat_update.assert_not_awaited()
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

        assert len(fake.calls) == 2
        assert rows == {"appr-1": {"status": "approved"}, "appr-2": {"status": "approved"}}

    @pytest.mark.asyncio
    async def test_conflicting_resolved_approval_is_refused(self):
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([requirement]))
        entity.db = Mock()
        entity.db.get_approval = Mock(return_value={"status": "rejected"})
        decision = Mock(requirement_id="r1", approved=True, rejected_note=None)
        decision.input_values = decision.external_result = decision.feedback_selections = None
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(hitl, "parse_submit_payload", return_value=([decision], [])),
            patch.object(hitl, "aresolve_approval", new=AsyncMock(return_value=None)),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]
        client.chat_update.assert_not_awaited()
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_refused_continue_leaves_approval_pending(self):
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([requirement]))
        entity.db = Mock()
        decision = Mock(requirement_id="r1", approved=True, rejected_note=None)
        decision.input_values = decision.external_result = decision.feedback_selections = None
        resolve = AsyncMock(return_value={"status": "approved"})
        client = make_async_client_mock()

        with (
            patch.object(hitl, "continue_run", new=FakeContinue(refuse=True)),
            patch.object(hitl, "parse_submit_payload", return_value=([decision], [])),
            patch.object(hitl, "aresolve_approval", new=resolve),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, make_ctx(agent=entity))

        resolve.assert_not_awaited()
        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]

    @pytest.mark.asyncio
    async def test_run_no_longer_paused_releases_claim(self):
        requirement = _make_requirement()
        entity = _make_entity()
        paused = _paused_run([requirement])
        completed = _paused_run([requirement], status=RunStatus.completed)
        # Paused on the first read (owner check), continued elsewhere by the read after the claim
        entity.aget_run_output = AsyncMock(side_effect=[paused, completed])
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_continue_failure_marks_card_could_not_resume(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        blocks = _approved_blocks() + [{"type": "input", "block_id": "x"}]

        with patch.object(hitl, "continue_run", new=FakeContinue(result=False)):
            await hitl.handle_submit(_submit_payload(blocks), client, ctx)

        texts = [c.kwargs["text"] for c in client.chat_update.call_args_list]
        assert texts == ["Submitted", "Could not resume"]
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_unexpected_continue_error_marks_card_could_not_resume(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        blocks = _approved_blocks() + [{"type": "input", "block_id": "x"}]

        async def broken(event_context, client, ctx, requirements, *, on_accepted=None, **kwargs):
            await on_accepted()
            raise RuntimeError("boom")

        with patch.object(hitl, "continue_run", new=broken):
            await hitl.handle_submit(_submit_payload(blocks), client, ctx)

        texts = [c.kwargs["text"] for c in client.chat_update.call_args_list]
        assert texts == ["Submitted", "Could not resume"]
        client.chat_postMessage.assert_awaited()
        assert client.chat_postMessage.call_args.kwargs["thread_ts"] == "111.222"
        client.assistant_threads_setStatus.assert_awaited_with(channel_id="C123", thread_ts="111.222", status="")
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_refused_native_decision_leaves_card_live(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        blocks = _approved_blocks() + [{"type": "input", "block_id": "x"}]
        fake = FakeContinue(refuse=True)

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(blocks), client, ctx)

        assert len(fake.calls) == 1
        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]
        client.chat_update.assert_not_awaited()
        client.chat_delete.assert_not_awaited()
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_refusal_ephemeral_lands_in_the_card_thread(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        client = make_async_client_mock()

        await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U_OTHER"), client, make_ctx(agent=entity))

        assert _ephemerals(client) == [hitl._NOT_ALLOWED_MESSAGE]
        assert client.chat_postEphemeral.call_args.kwargs["thread_ts"] == "111.222"

    @pytest.mark.asyncio
    async def test_remote_entity_without_run_output_gets_ephemeral(self):
        entity = Mock(spec=["arun", "acontinue_run", "id"])
        entity.id = "agent-1"
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks()), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == [hitl._REMOTE_MESSAGE]


class TestWhoMayDecide:
    @pytest.mark.parametrize("entity_type", ["agent", "team", "external"])
    @pytest.mark.parametrize("action", ["approve", "reject", "submit", "check_status"])
    @pytest.mark.asyncio
    async def test_only_owner_or_approver_decides(self, entity_type: str, action: str):
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([requirement]))
        entity.db = Mock()
        entity.db.get_approval = Mock(return_value={"id": "appr-1", "status": "approved"})
        ctx = make_ctx(agent=None, team=entity) if entity_type == "team" else make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()
        payloads = {
            "approve": (hitl.handle_row_approve, _row_payload(ACTION_ROW_APPROVE, user="U999")),
            "reject": (hitl.handle_row_reject, _row_payload(ACTION_ROW_REJECT, user="U999")),
            "submit": (hitl.handle_submit, _submit_payload(_approved_blocks(), user="U999")),
            "check_status": (hitl.handle_check_status, _check_status_payload(user="U999")),
        }
        handler, payload = payloads[action]

        with patch.object(hitl, "continue_run", new=fake):
            await handler(payload, client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == [hitl._NOT_ALLOWED_MESSAGE]
        client.chat_update.assert_not_awaited()
        client.chat_delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_approver_may_decide(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        ctx = make_ctx(agent=entity, approvers=["U777"])
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U777"), make_async_client_mock(), ctx)

        assert len(fake.calls) == 1

    @pytest.mark.asyncio
    async def test_unmapped_approver_cannot_publish_under_the_owners_identity(self):
        req = _make_requirement(tool_name="accept_company_task", tool_args={"start_and_open_pr_in": "example/sdk"})
        entity = _make_entity(_paused_run([req], user_id="alice"))
        ctx = make_ctx(agent=entity, approvers=["U777"], users={OWNER: "alice"})
        client = make_async_client_mock()
        fake = FakeContinue()
        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U777"), client, ctx)
        assert not fake.calls
        assert len(_ephemerals(client)) == 1 and "not linked" in _ephemerals(client)[0]
        client.chat_delete.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "approver, note",
        [
            # Checked as the sender of the PR: refused by the authorization provider, or not in users=
            ({"U777": "bob"}, "Not run: no access"),
            ({}, _NOT_LINKED_MESSAGE),
        ],
    )
    async def test_refused_approver_is_told_at_once_on_every_click(self, monkeypatch, approver, note):
        monkeypatch.setattr(security, "_REFUSAL_NOTE_SECONDS", 1.0)
        args = {"start_and_open_pr_in": "example/sdk"}
        entity = _make_entity()
        # A click confirms its requirement, so each click finds the run paused afresh
        entity.aget_run_output = AsyncMock(
            side_effect=lambda *a, **k: _paused_run(
                [_make_requirement(tool_name="accept_company_task", tool_args=args)], user_id="alice"
            )
        )
        ctx = make_ctx(agent=entity, approvers=["U777"], users={OWNER: "alice", **approver})
        client = make_async_client_mock()

        # The owner keeps access
        async def check(app, principal, *args):
            if principal == "bob":
                raise PermissionError("no access")

        sleep = AsyncMock()
        with (
            patch.object(hitl, "continue_run", new=FakeContinue()),
            patch.object(security, "resolve_principal_authorization", AsyncMock(side_effect=check)),
            patch.object(security, "asyncio", SimpleNamespace(sleep=sleep)),
        ):
            for _ in range(2):
                await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U777"), client, ctx)
        assert _ephemerals(client) == [note, note]
        sleep.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_parked_event_context_owner_is_used(self):
        entity = _make_entity(_paused_run([_make_requirement()], user_id="someone@example.com"))
        ctx = make_ctx(agent=entity)
        parked = EventContext(
            run_id="run-1",
            session_id=SESSION_ID,
            channel="C123",
            thread_ts="111.222",
            message_ts="111.222",
            owner="U555",
            user_id="someone@example.com",
            entity_id="agent-1",
        )
        ctx.runs.park_paused(parked)
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U555"), make_async_client_mock(), ctx)

        assert len(fake.calls) == 1
        assert fake.calls[0]["event_context"] is parked

    @pytest.mark.asyncio
    async def test_card_owner_survives_restart(self):
        requirement = _make_requirement()
        run_output = _paused_run([requirement], user_id="test@example.com")
        # The card is posted by the process that started the run
        poster = make_async_client_mock()
        poster.chat_postMessage = AsyncMock(return_value={"ts": "222.333"})
        await post_pause_card(poster, run_output, "C123", "111.222", "await-1", owner=OWNER)
        posted_blocks = poster.chat_postMessage.call_args.kwargs["blocks"]
        row = next(b for b in posted_blocks if b.get("block_id", "").startswith("rowact:r1:confirmation"))
        approve_value = row["actions"][0]["value"]

        # A new process: empty registry, and Slack identity lookups fail, so only the card names the owner
        ctx = make_ctx(agent=_make_entity(run_output), resolve_user_identity=True)
        assert ctx.runs.find_run("run-1") is None
        client = make_async_client_mock()
        client.users_info = AsyncMock(side_effect=Exception("users.info unavailable"))
        client.users_lookupByEmail = AsyncMock(side_effect=Exception("users.lookupByEmail unavailable"))
        payload = _row_payload(ACTION_ROW_APPROVE)
        payload["message"]["blocks"] = posted_blocks
        payload["actions"][0]["value"] = approve_value
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_row_approve(payload, client, ctx)

        assert len(fake.calls) == 1
        assert fake.calls[0]["event_context"].owner == OWNER
        assert fake.calls[0]["event_context"].user_id == "test@example.com"
        assert requirement.confirmation is True

    @pytest.mark.asyncio
    async def test_card_without_owner_resolves_owner_by_identity(self):
        # A card posted before the owner was written on it: the clicker's own email matches the run's user
        entity = _make_entity(_paused_run([_make_requirement()], user_id="test@example.com"))
        ctx = make_ctx(agent=entity, resolve_user_identity=True)
        client = make_async_client_mock()
        client.users_lookupByEmail = AsyncMock(return_value={"ok": True, "user": {"id": OWNER}})
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user=OWNER), client, ctx)

        assert len(fake.calls) == 1


def _sender_os(tmp_path, audit: bool = False, **slack: Any):
    """A real AgentOS whose Slack runs under authorize_senders; OWNER holds runner, with a paused run."""
    from agno.agent import Agent
    from agno.db.sqlite import SqliteDb
    from agno.os import AgentOS
    from agno.os.authz import Authorization, Role, UserDirectory

    authz = Authorization(
        verification_keys=["approval-test-signing-key-at-least-32-characters"],
        algorithm="HS256",
        roles=[Role("runner", scopes=["agents:run"]), Role("viewer", scopes=["agents:read"])],
        audit=audit,
    )
    directory = UserDirectory()
    agent_os = AgentOS(
        db=SqliteDb(db_file=str(tmp_path / "os.db")),
        agents=[Agent(id="agent-1")],
        authorization=authz,
        user_directory=directory,
        telemetry=False,
    )
    app = agent_os.get_app()
    authz.assign(OWNER, "runner")
    directory.upsert(OWNER)
    entity = _make_entity(_paused_run([_make_requirement()], user_id=OWNER))
    return authz, directory, make_ctx(agent=entity, authorize_senders=True, **slack).bind(app)


CONTINUE = "SLACK /agents/agent-1/runs/run-1/continue"


def _decisions(ctx: Any) -> List[Tuple[str, str, str]]:
    """The decision log's rows, as GET /authz/decisions reads them."""
    return [(row["action"], row["actor"], row["target"]) for row in ctx.app.state.authz_audit.read_decisions()]


class TestRestoredAuthority:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "change, refusal",
        [
            (None, None),
            ("disable", security._DISABLED_MESSAGE),
            ("lesser-role", security._NO_ACCESS_MESSAGE.format(name="Test Agent")),
        ],
    )
    async def test_a_senders_paused_run_resumes_only_while_their_user_still_covers_it(self, tmp_path, change, refusal):
        # Under authorize_senders the run's user is asked again, as they are now, when the approval is clicked
        authz, directory, ctx = _sender_os(tmp_path)
        if change == "disable":
            directory.set_disabled(OWNER, True)
        if change == "lesser-role":
            authz.set_role(OWNER, "viewer")
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), client, ctx)

        assert len(fake.calls) == (0 if refusal else 1)
        assert _ephemerals(client) == ([refusal] if refusal else [])

    @pytest.mark.asyncio
    @pytest.mark.parametrize("change", ["disable", "lesser-role"])
    async def test_an_approver_is_told_the_owner_lost_access_not_that_they_did(self, tmp_path, change):
        authz, directory, ctx = _sender_os(tmp_path, audit=True, approvers=["U_APPROVER"])
        if change == "disable":
            directory.set_disabled(OWNER, True)
        if change == "lesser-role":
            authz.set_role(OWNER, "viewer")
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U_APPROVER", owner=OWNER), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == [security._OWNER_NO_ACCESS_MESSAGE]
        # The owner's access was checked, but the refusal is recorded as the approver's, who clicked
        assert _decisions(ctx) == [("access.denied", "U_APPROVER", CONTINUE)]

    @pytest.mark.asyncio
    async def test_a_row_approve_records_one_continue_decision(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, audit=True)
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_row_approve(_row_payload(ACTION_ROW_APPROVE), make_async_client_mock(), ctx)

        # The click is checked as a row and as the submit, but continues the run once, as one /continue
        assert len(fake.calls) == 1
        assert _decisions(ctx) == [("access.allowed", OWNER, CONTINUE)]

    @pytest.mark.asyncio
    async def test_an_approvers_decision_is_recorded_as_theirs(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, audit=True, approvers=["U_APPROVER"])
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(
                _submit_payload(_approved_blocks(), user="U_APPROVER", owner=OWNER), make_async_client_mock(), ctx
            )

        # The owner's access is what is checked, but the approver is who acted
        assert len(fake.calls) == 1
        assert _decisions(ctx) == [("access.allowed", "U_APPROVER", CONTINUE)]

    @pytest.mark.asyncio
    async def test_an_approvers_decision_is_recorded_as_their_resolved_identity(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, audit=True, approvers=["U_APPROVER"])
        ctx.resolve_user_identity = True
        ctx.lookup_cache.set("user:U_APPROVER", ("approver@example.com", "Approver"))
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(
                _submit_payload(_approved_blocks(), user="U_APPROVER", owner=OWNER), make_async_client_mock(), ctx
            )

        # Recorded as their own messages are, not by their Slack id
        assert _decisions(ctx) == [("access.allowed", "approver@example.com", CONTINUE)]

    @pytest.mark.asyncio
    async def test_a_click_by_someone_who_may_not_decide_is_recorded_as_refused(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, audit=True)
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U999", owner=OWNER), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == [hitl._NOT_ALLOWED_MESSAGE]
        assert _decisions(ctx) == [("access.denied", "U999", CONTINUE)]

    @pytest.mark.asyncio
    async def test_only_a_submit_by_someone_who_may_not_decide_is_recorded(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, audit=True)
        client = make_async_client_mock()

        with patch.object(hitl, "continue_run", new=FakeContinue()):
            await hitl.handle_row_approve(_row_payload(ACTION_ROW_APPROVE, user="U999"), client, ctx)
            await hitl.handle_row_reject(_row_payload(ACTION_ROW_REJECT, user="U999"), client, ctx)
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U999", owner=OWNER), client, ctx)
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U999", owner=OWNER), client, ctx)

        # Every click is refused. Deny submits nothing; Approve on the card's only row submits it, as Submit does
        assert _ephemerals(client) == [hitl._NOT_ALLOWED_MESSAGE] * 4
        assert _decisions(ctx) == [("access.denied", "U999", CONTINUE)] * 3

    @pytest.mark.asyncio
    async def test_a_refused_continue_keeps_its_allowed_row(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, audit=True)
        # A refused continue leaves the run paused, so each read finds its request undecided
        ctx.entity.aget_run_output = AsyncMock(side_effect=lambda **kwargs: _paused_run([_make_requirement()]))

        with patch.object(hitl, "continue_run", new=FakeContinue(refuse=True)):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), make_async_client_mock(), ctx)
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), make_async_client_mock(), ctx)

        # Each permitted click is recorded before it runs, as a retried POST .../continue answered 409 is
        assert _decisions(ctx) == [("access.allowed", OWNER, CONTINUE)] * 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user, decision", [(OWNER, "access.allowed"), ("U999", "access.denied")])
    async def test_a_click_on_an_unchecked_run_is_recorded(self, tmp_path, user, decision):
        _, _, ctx = _sender_os(tmp_path, audit=True)
        # A plain bot: none of users=, default_role= or authorize_senders checks the run
        ctx.authorize_senders = False

        with patch.object(hitl, "continue_run", new=FakeContinue()):
            await hitl.handle_submit(
                _submit_payload(_approved_blocks(), user=user, owner=OWNER), make_async_client_mock(), ctx
            )

        assert _decisions(ctx) == [(decision, user, CONTINUE)]
        # Nothing checks the run, so no scope is required, as for an unchecked HTTP route
        assert [row["metadata"]["required"] for row in ctx.app.state.authz_audit.read_decisions()] == [[]]

    @pytest.mark.asyncio
    async def test_without_audit_a_click_on_an_unchecked_run_looks_no_one_up(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, approvers=["U_APPROVER"])
        # A plain bot that resolves identities: an approver's identity would be read only to record the click
        ctx.authorize_senders = False
        ctx.resolve_user_identity = True
        client = make_async_client_mock()

        with patch.object(hitl, "continue_run", new=FakeContinue()):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U_APPROVER", owner=OWNER), client, ctx)

        client.users_info.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", ["pending", "approved"])
    async def test_check_status_records_a_continue_only_once_the_admin_has_decided(self, tmp_path, status):
        _, _, ctx = _sender_os(tmp_path, audit=True)
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        ctx.entity.aget_run_output = AsyncMock(return_value=_paused_run([requirement]))
        ctx.entity.db = Mock()
        ctx.entity.db.get_approval = Mock(return_value={"id": "appr-1", "status": status})
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_check_status(_check_status_payload(), make_async_client_mock(), ctx)

        # A click on a pending approval only refreshes the card: nothing continues, so nothing is recorded
        assert len(fake.calls) == (1 if status == "approved" else 0)
        assert _decisions(ctx) == ([("access.allowed", OWNER, CONTINUE)] if status == "approved" else [])

    @pytest.mark.asyncio
    async def test_a_directory_outage_on_resume_is_not_reported_as_a_disabled_account(self, tmp_path):
        _, directory, ctx = _sender_os(tmp_path, audit=True)
        client = make_async_client_mock()
        fake = FakeContinue()
        record = AsyncMock()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(directory, "ais_disabled", new=AsyncMock(side_effect=RuntimeError("db down"))),
            patch.object(security, "arecord_slack_decision", new=record),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == [security._DIRECTORY_UNAVAILABLE_MESSAGE]
        # Recorded as an authority backend outage, as over HTTP
        assert record.await_args.kwargs["reason"] == "provider_error"

    @pytest.mark.asyncio
    async def test_a_permission_check_that_raises_on_resume_refuses_the_click(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, audit=True)
        client = make_async_client_mock()
        fake = FakeContinue()
        record = AsyncMock()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(
                ctx.app.state.authorization_provider,
                "aauthorize_route",
                new=AsyncMock(side_effect=RuntimeError("roles down")),
            ),
            patch.object(security, "arecord_slack_decision", new=record),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), client, ctx)

        # A provider that raised is a denial, as over HTTP, and its error is not shown
        assert fake.calls == []
        assert _ephemerals(client) == [security._PERMISSIONS_UNAVAILABLE_MESSAGE]
        assert record.await_args.kwargs["allowed"] is False
        assert record.await_args.kwargs["reason"] == "provider_error"

    @pytest.mark.asyncio
    async def test_an_approver_is_not_told_their_own_permissions_failed_when_the_owners_check_raises(self, tmp_path):
        _, _, ctx = _sender_os(tmp_path, approvers=["U_APPROVER"])
        client = make_async_client_mock()

        with (
            patch.object(hitl, "continue_run", new=FakeContinue()),
            patch.object(
                ctx.app.state.authorization_provider,
                "aauthorize_route",
                new=AsyncMock(side_effect=RuntimeError("roles down")),
            ),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U_APPROVER", owner=OWNER), client, ctx)

        # It is the owner's access that could not be checked
        assert _ephemerals(client) == [security._OWNER_PERMISSIONS_UNAVAILABLE_MESSAGE]

    @pytest.mark.asyncio
    async def test_click_after_registry_clear_restores_owner_authority(self):
        entity = _make_entity(_paused_run([_make_requirement()], user_id="principal-1"))
        ctx = make_ctx(agent=entity, users={OWNER: "principal-1"})
        authority = object()
        authorize = AsyncMock(return_value=authority)
        fake = FakeContinue()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(security, "resolve_principal_authorization", new=authorize),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), make_async_client_mock(), ctx)

        authorize.assert_awaited_once_with(ctx.app, "principal-1", "agents", "agent-1", None)
        assert len(fake.calls) == 1
        assert fake.calls[0]["event_context"].authority is authority
        assert fake.calls[0]["clicker"] == OWNER

    @pytest.mark.asyncio
    async def test_refused_authority_posts_ephemeral_without_claim(self):
        entity = _make_entity(_paused_run([_make_requirement()], user_id="principal-1"))
        ctx = make_ctx(agent=entity, users={OWNER: "principal-1"})
        client = make_async_client_mock()
        fake = FakeContinue()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(
                security,
                "resolve_principal_authorization",
                new=AsyncMock(side_effect=PermissionError("User is disabled")),
            ),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == ["Not run: User is disabled"]
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_live_run_of_refused_owner_does_not_resume(self):
        entity = _make_entity(_paused_run([_make_requirement()], user_id="principal-1"))
        ctx = make_ctx(agent=entity, users={OWNER: "principal-1"})
        parked = EventContext(
            run_id="run-1",
            session_id=SESSION_ID,
            channel="C123",
            thread_ts="111.222",
            message_ts="111.222",
            owner=OWNER,
            user_id="principal-1",
            entity_id="agent-1",
            authority=object(),
        )
        ctx.runs.park_paused(parked)
        client = make_async_client_mock()
        fake = FakeContinue()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(
                security,
                "resolve_principal_authorization",
                new=AsyncMock(side_effect=PermissionError("User is disabled")),
            ),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == ["Not run: User is disabled"]


class TestRestoredAuthorityWithoutUsers:
    @pytest.mark.parametrize("super_agent", [True, False], ids=["super-agent", "agent"])
    @pytest.mark.asyncio
    async def test_click_after_registry_clear_restores_no_roles_authority(self, super_agent):
        entity = _make_entity(_paused_run([_make_requirement()]))
        ctx = make_ctx(agent=entity)
        if super_agent:
            ctx.company = AsyncMock()
        authority = object()
        no_roles = Mock(return_value=authority)
        fake = FakeContinue()

        with (
            patch.object(hitl, "continue_run", new=fake),
            patch.object(security, "no_roles_authorization", new=no_roles),
        ):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), make_async_client_mock(), ctx)

        assert len(fake.calls) == 1
        if super_agent:
            no_roles.assert_called_once_with(ctx.app, OWNER)
            assert fake.calls[0]["event_context"].authority is authority
        else:
            # An agent other than Super Agent resumes unchecked
            no_roles.assert_not_called()
            assert fake.calls[0]["event_context"].authority is None

    @pytest.mark.asyncio
    async def test_click_after_registry_clear_restores_default_role_authority(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        ctx = make_ctx(agent=entity, default_role="slack-bot")
        authority = object()
        ctx.company = AsyncMock()
        ctx.company.authorize.return_value = authority
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), owner=OWNER), make_async_client_mock(), ctx)

        # The resumed run stays the owner's own, with the default role's permissions
        ctx.company.authorize.assert_awaited_once_with(ctx.app, OWNER, "agent-1", ["slack-bot"])
        assert fake.calls[0]["event_context"].authority is authority
        # The run stays the Slack user's own
        assert fake.calls[0]["event_context"].user_id == OWNER

    @pytest.mark.asyncio
    @pytest.mark.parametrize("revoked", [False, True])
    async def test_an_apps_paused_run_resumes_only_while_its_service_account_covers_it(self, tmp_path, revoked):
        from agno.agent import Agent
        from agno.db.sqlite import SqliteDb
        from agno.os import AgentOS

        agent_os = AgentOS(db=SqliteDb(db_file=str(tmp_path / "os.db")), agents=[Agent(id="agent-1")], telemetry=False)
        app = agent_os.get_app()
        make_service_account(app, "reviewbot", ["agents:agent-1:run"], revoked=revoked)
        entity = _make_entity(_paused_run([_make_requirement()], user_id="sa:reviewbot"))
        ctx = make_ctx(
            agent=entity,
            respond_to_other_apps=True,
            allowed_apps={"A_APP": "reviewbot"},
            approvers=["U_APPROVER"],
            default_role="member",
        ).bind(app)
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_submit(_submit_payload(_approved_blocks(), user="U_APPROVER", owner="U_APP"), client, ctx)

        # The app's run is its service account's, so that account decides it, not the default role
        assert len(fake.calls) == (0 if revoked else 1)
        assert _ephemerals(client) == ([security._APP_NO_ACCESS_MESSAGE] if revoked else [])
        if not revoked:
            assert fake.calls[0]["event_context"].authority.context.principal_id == "sa:reviewbot"


class TestRowActions:
    @pytest.mark.asyncio
    async def test_row_reject_shows_reason_and_submit(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        client = make_async_client_mock()

        await hitl.handle_row_reject(_row_payload(ACTION_ROW_REJECT), client, make_ctx(agent=entity))

        call = client.chat_update.call_args
        assert call.kwargs["text"] == "Rejection pending"
        assert any(b.get("type") == "actions" for b in call.kwargs["blocks"])

    @pytest.mark.asyncio
    async def test_last_row_approve_submits_once(self):
        requirement = _make_requirement()
        entity = _make_entity(_paused_run([requirement]))
        ctx = make_ctx(agent=entity)
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_row_approve(_row_payload(ACTION_ROW_APPROVE), make_async_client_mock(), ctx)

        assert len(fake.calls) == 1
        assert requirement.confirmation is True


class TestAdminApproval:
    @pytest.mark.asyncio
    async def test_check_status_pending_updates_card(self):
        entity = _make_entity(_paused_run([_make_requirement(approval_type="required", approval_id="appr-1")]))
        entity.db = Mock()
        entity.db.get_approval = Mock(return_value={"id": "appr-1", "status": "pending"})
        client = make_async_client_mock()

        await hitl.handle_check_status(_check_status_payload(), client, make_ctx(agent=entity))

        entity.db.get_approval.assert_called_once_with("appr-1")
        assert client.chat_update.call_args.kwargs["text"] == "Status: pending"

    @pytest.mark.asyncio
    async def test_check_status_no_db_returns_pending(self):
        entity = _make_entity(_paused_run([_make_requirement()]))
        client = make_async_client_mock()

        await hitl.handle_check_status(_check_status_payload(), client, make_ctx(agent=entity))

        assert client.chat_update.call_args.kwargs["text"] == "Status: pending"

    @pytest.mark.asyncio
    async def test_check_status_approved_resumes_run(self):
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([requirement]))
        entity.db = Mock()
        entity.db.get_approval = Mock(return_value={"id": "appr-1", "status": "approved"})
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_check_status(_check_status_payload(), client, make_ctx(agent=entity))

        assert requirement.confirmation is True
        assert len(fake.calls) == 1
        client.chat_delete.assert_awaited_once_with(channel="C123", ts="await-1")
        update = client.chat_update.call_args
        assert update.kwargs["text"] == "Approved"
        card = next(b for b in update.kwargs["blocks"] if b.get("type") == "card")
        assert card["actions"] == []
        assert card["subtext"]["text"] == ":white_check_mark: Approved"

    @pytest.mark.asyncio
    async def test_check_status_reads_sync_in_memory_sqlite(self):
        from agno.db.sqlite import SqliteDb

        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([requirement]))
        # An in-memory database exists only on the connection, so the row is read on the thread that wrote it
        entity.db = SqliteDb(db_url="sqlite:///:memory:")
        entity.db.create_approval(
            {
                "id": "appr-1",
                "run_id": "run-1",
                "session_id": SESSION_ID,
                "status": "approved",
                "source_type": "agent",
                "approval_type": "required",
                "pause_type": "confirmation",
                "created_at": 1,
            }
        )
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_check_status(_check_status_payload(), make_async_client_mock(), make_ctx(agent=entity))

        assert requirement.confirmation is True
        assert len(fake.calls) == 1

    @pytest.mark.asyncio
    async def test_admin_rejection_resumes_with_rejection(self):
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([requirement]))
        entity.db = Mock()
        entity.db.get_approval = Mock(
            return_value={"id": "appr-1", "status": "rejected", "resolution_data": {"note": "not today"}}
        )
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_check_status(_check_status_payload(), client, make_ctx(agent=entity))

        assert len(fake.calls) == 1
        assert requirement.confirmation is False
        assert requirement.confirmation_note == "not today"
        assert client.chat_update.call_args.kwargs["text"] == "Status: rejected"

    @pytest.mark.asyncio
    async def test_check_status_without_matching_requirement_does_not_continue(self):
        other = _make_requirement(req_id="r9", approval_type="required", approval_id="appr-9")
        entity = _make_entity(_paused_run([other]))
        entity.db = Mock()
        entity.db.get_approval = Mock(return_value={"id": "appr-1", "status": "approved"})
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()
        fake = FakeContinue()

        with patch.object(hitl, "continue_run", new=fake):
            await hitl.handle_check_status(_check_status_payload(), client, ctx)

        assert fake.calls == []
        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]
        assert other.confirmation is None
        assert ctx.runs.claim_run("run-1") is True

    @pytest.mark.asyncio
    async def test_check_again_never_deletes_thread_root(self):
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _make_entity(_paused_run([requirement]))
        entity.db = Mock()
        entity.db.get_approval = Mock(return_value={"id": "appr-1", "status": "pending"})
        ctx = make_ctx(agent=entity)
        client = make_async_client_mock()

        # The card was posted without an awaiting indicator
        await hitl.handle_check_status(_check_status_payload(awaiting_ts=None), client, ctx)
        refreshed = client.chat_update.call_args.kwargs["blocks"]
        button_value = next(b for b in refreshed if b.get("type") == "card")["actions"][0]["value"]
        payload = _check_status_payload(awaiting_ts=None)
        payload["actions"][0]["value"] = button_value

        entity.db.get_approval = Mock(return_value={"id": "appr-1", "status": "approved"})
        with patch.object(hitl, "continue_run", new=FakeContinue()):
            await hitl.handle_check_status(payload, client, ctx)

        assert "111.222" not in button_value
        client.chat_delete.assert_not_awaited()


def _sse(event: Any) -> str:
    return f"event: {event.event}\ndata: {json.dumps(event.to_dict())}\n\n"


def _native_run(requirements: List[RunRequirement], native_state: Dict[str, Any]) -> Mock:
    run_output = _paused_run(requirements)
    # A live native request expires in the future
    requests = {tool_call_id: {"expires_at": time.time() + 60} for tool_call_id in native_state.get("pending", [])}
    run_output.metadata = {"native_hitl": {"requests": requests, **native_state}}
    run_output.events = []
    return run_output


def _native_entity(run_output: Any) -> AsyncMock:
    entity = _make_entity(run_output)
    entity.id = "agent-1"
    entity._uses_native_hitl = True
    entity.hitl_timeout = 5
    return entity


def _native_client() -> tuple:
    # The reply streams through the chat.*Stream Web API calls; the client stands in for the stream
    client = make_async_client_mock()
    client.chat_startStream = AsyncMock(return_value={"ok": True, "ts": "333.444"})
    client.chat_appendStream = AsyncMock(return_value={"ok": True})
    client.chat_stopStream = AsyncMock(return_value={"ok": True})
    client.chat_postMessage = AsyncMock(return_value={"ts": "555.666"})
    return client, client


def _input_blocks() -> List[Dict[str, Any]]:
    return _approved_blocks() + [{"type": "input", "block_id": "x"}]


def _appended_text(client: AsyncMock) -> str:
    calls = (
        client.chat_startStream.call_args_list
        + client.chat_appendStream.call_args_list
        + client.chat_stopStream.call_args_list
    )
    return "".join(
        chunk["text"] for c in calls for chunk in c.kwargs.get("chunks") or [] if chunk.get("type") == "markdown_text"
    )


def _pause_cards(client: AsyncMock) -> List[Any]:
    return [c for c in client.chat_postMessage.call_args_list if c.kwargs.get("blocks")]


class TestSandboxNativeApprovals:
    """A live native run (sandboxed Claude Code or Codex) is answered through the run row, never the ticket gate."""

    @pytest.mark.asyncio
    async def test_live_native_decision_skips_gate_and_streams_tail(self):
        run_output = _native_run([_make_requirement()], {"pending": ["nr-1"]})
        entity = _native_entity(run_output)
        submitted = Mock(metadata={"native_hitl": {"decisions": {"nr-1": {"allow": True}}}}, events=[])
        client, stream = _native_client()
        order: List[str] = []

        async def deliver(*args: Any, **kwargs: Any):
            order.append("delivered")
            return submitted, 3

        async def frozen(**kwargs: Any):
            order.append(kwargs["text"])

        client.chat_update = AsyncMock(side_effect=frozen)

        async def tail(run_id: str, from_index: Optional[int] = None):
            assert from_index == 3
            yield _sse(RunContinuedEvent(run_id="run-1", external_agent_request_id="nr-1"))
            yield _sse(RunContentEvent(run_id="run-1", content="Created the file."))
            yield _sse(RunCompletedEvent(run_id="run-1", content="Created the file."))

        gate = AsyncMock(side_effect=AssertionError("a live native decision never reaches the ticket gate"))
        with (
            patch("agno.os.interfaces.slack.executor.adeliver_native_decisions", new=deliver),
            patch("agno.os.interfaces.slack.executor.queued_run_tail_streamer", new=tail),
            patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", new=gate),
        ):
            await hitl.handle_submit(_submit_payload(_input_blocks()), client, make_ctx(agent=entity))

        gate.assert_not_awaited()
        entity.acontinue_run.assert_not_called()
        assert order == ["delivered", "Submitted"]
        assert "Created the file." in _appended_text(stream)
        client.chat_stopStream.assert_awaited()
        assert _pause_cards(client) == []

    @pytest.mark.asyncio
    async def test_refused_native_decision_posts_ephemeral_and_keeps_card(self):
        entity = _native_entity(_native_run([_make_requirement()], {"pending": ["nr-1"]}))
        client, stream = _native_client()
        refuse = AsyncMock(side_effect=ValueError("Run was already continued or is no longer paused"))

        with patch("agno.os.interfaces.slack.executor.adeliver_native_decisions", new=refuse):
            await hitl.handle_submit(_submit_payload(_input_blocks()), client, make_ctx(agent=entity))

        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]
        client.chat_update.assert_not_awaited()
        client.chat_startStream.assert_not_awaited()
        entity.acontinue_run.assert_not_called()

    @pytest.mark.asyncio
    async def test_refused_approval_write_delivers_no_native_decision(self):
        requirement = _make_requirement(approval_type="required", approval_id="appr-1")
        entity = _native_entity(_native_run([requirement], {"pending": ["nr-1"]}))
        entity.db = Mock()
        entity.db.get_approval = Mock(return_value={"status": "pending"})
        decision = Mock(requirement_id="r1", approved=True, rejected_note=None)
        decision.input_values = decision.external_result = decision.feedback_selections = None
        client, _ = _native_client()
        deliver = AsyncMock()

        with (
            patch("agno.os.interfaces.slack.executor.adeliver_native_decisions", new=deliver),
            patch.object(hitl, "parse_submit_payload", return_value=([decision], [])),
            patch.object(hitl, "aresolve_approval", new=AsyncMock(return_value=None)),
        ):
            await hitl.handle_submit(_submit_payload(_input_blocks()), client, make_ctx(agent=entity))

        # The approval is recorded before the native run resumes, so a failed write leaves it paused
        deliver.assert_not_awaited()
        assert _ephemerals(client) == [hitl.APPROVAL_NOT_RECORDED_MESSAGE]
        client.chat_update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_native_run_that_is_not_live_gets_no_continue(self):
        # The native execution ended in ERROR (computer lost, or timed out): nothing is delivered or continued
        run_output = _native_run([_make_requirement()], {"pending": ["nr-1"]})
        run_output.status = RunStatus.error
        entity = _native_entity(run_output)
        client, _ = _native_client()
        gate = AsyncMock()
        deliver = AsyncMock()

        with (
            patch("agno.os.interfaces.slack.executor.adeliver_native_decisions", new=deliver),
            patch("agno.os.interfaces.slack.executor.araise_if_ticket_owns_continue", new=gate),
        ):
            await hitl.handle_submit(_submit_payload(_input_blocks()), client, make_ctx(agent=entity))

        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]
        gate.assert_not_awaited()
        deliver.assert_not_awaited()
        entity.acontinue_run.assert_not_called()
        # The card is frozen with neutral text, so it is not clicked again
        assert client.chat_update.call_args.kwargs["text"] == "This approval is no longer active."

    @pytest.mark.asyncio
    async def test_expired_native_request_cancels_the_run_and_freezes_the_card(self):
        # Still paused, but its only request expired before anyone answered it
        entity = _native_entity(
            _native_run([_make_requirement()], {"pending": ["nr-1"], "requests": {"nr-1": {"expires_at": 1}}})
        )
        client, _ = _native_client()
        deliver = AsyncMock()

        with (
            patch("agno.os.interfaces.slack.executor.adeliver_native_decisions", new=deliver),
            patch("agno.os.interfaces.slack.executor.cancel_component_run", new=AsyncMock()) as cancel,
        ):
            await hitl.handle_submit(_submit_payload(_input_blocks()), client, make_ctx(agent=entity))

        cancel.assert_awaited_once_with(entity, "run-1")
        deliver.assert_not_awaited()
        assert _ephemerals(client) == [hitl.NO_LONGER_ACTIVE_MESSAGE]
        assert client.chat_update.call_args.kwargs["text"] == "This approval is no longer active."

    @pytest.mark.asyncio
    async def test_native_repause_posts_new_card(self):
        entity = _native_entity(_native_run([_make_requirement()], {"pending": ["nr-1"]}))
        submitted = Mock(metadata={"native_hitl": {"decisions": {"nr-1": {"allow": True}}}}, events=[])
        client, _ = _native_client()
        second = _make_requirement(req_id="r2", tool_name="git_push", tool_args={"branch": "main"})

        async def tail(run_id: str, from_index: Optional[int] = None):
            yield _sse(RunContinuedEvent(run_id="run-1", external_agent_request_id="nr-1"))
            yield _sse(RunPausedEvent(run_id="run-1", requirements=[second]))

        with (
            patch(
                "agno.os.interfaces.slack.executor.adeliver_native_decisions",
                new=AsyncMock(return_value=(submitted, 0)),
            ),
            patch("agno.os.interfaces.slack.executor.queued_run_tail_streamer", new=tail),
        ):
            await hitl.handle_submit(_submit_payload(_input_blocks()), client, make_ctx(agent=entity))

        cards = _pause_cards(client)
        assert len(cards) == 1
        assert "r2" in json.dumps(cards[0].kwargs["blocks"])
        assert "git_push" in json.dumps(cards[0].kwargs["blocks"])

    @pytest.mark.parametrize("ending", ["completed", "error"])
    @pytest.mark.asyncio
    async def test_untracked_tail_skips_first_leg_replay(self, ending: str):
        first = _make_requirement()
        entity = _native_entity(_native_run([first], {"pending": ["nr-1"]}))
        submitted = Mock(metadata={"native_hitl": {"decisions": {"nr-1": {"allow": True}}}}, events=[])
        client, stream = _native_client()

        async def tail_stored(*args: Any, **kwargs: Any):
            # A sandboxed row stores its events only at the end, so the tail replays the first leg
            yield RunContentEvent(run_id="run-1", content="Asking first.")
            yield RunPausedEvent(run_id="run-1", requirements=[first])
            if ending == "error":
                yield RunErrorEvent(run_id="run-1", content="The sandbox went away")
                return
            yield RunContinuedEvent(run_id="run-1", external_agent_request_id="nr-1")
            yield RunContentEvent(run_id="run-1", content="Second leg.")
            yield RunCompletedEvent(run_id="run-1", content="Second leg.")

        with (
            patch(
                "agno.os.interfaces.slack.executor.adeliver_native_decisions",
                new=AsyncMock(return_value=(submitted, None)),
            ),
            patch("agno.os.interfaces.slack.executor.tail_stored", new=tail_stored),
        ):
            await hitl.handle_submit(_submit_payload(_input_blocks()), client, make_ctx(agent=entity))

        assert _pause_cards(client) == []
        assert "Asking first." not in _appended_text(stream)
        if ending == "completed":
            assert "Second leg." in _appended_text(stream)
        else:
            assert "The sandbox went away" in _appended_text(stream)
