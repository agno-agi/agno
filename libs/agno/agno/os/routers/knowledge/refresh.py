"""A private workflow for refreshing registered shared collections."""

import asyncio
import json
import time
from dataclasses import replace
from typing import Any, AsyncIterator, Dict, List, Optional, Union
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ValidationError

from agno.db.base import AsyncBaseDb
from agno.db.schemas.service_accounts import ServiceAccount
from agno.knowledge._page_knowledge import _PageKnowledge
from agno.knowledge.page import SyncReport
from agno.os._public_context import _public_request
from agno.os.auth import _authorization_enforced
from agno.os.authz.run_context import _refresh_credential_role
from agno.os.job_queue import (
    NonRetryableJobError,
    _ainsert_session_if_absent,
    aaccept_queued_run,
    normalize_idempotency_key,
)
from agno.os.routers.knowledge.refresh_schemas import (
    CollectionRefresh,
    CollectionStatus,
    RefreshHistory,
    RefreshPreview,
    RefreshReceipt,
    RefreshReport,
    RefreshRequest,
    RefreshRun,
)
from agno.os.services.knowledge import _Request, _run_operation, _target
from agno.os.utils import _knowledge_by_id
from agno.run import RunContext
from agno.run.authorization import authorization_scope, current_authorization
from agno.run.base import RunStatus
from agno.run.cancel import acancel_run, acleanup_run
from agno.run.workflow import WorkflowRunOutput
from agno.session.workflow import WorkflowSession
from agno.tools.knowledge.management import _ToolInputError
from agno.utils.log import log_warning
from agno.utils.string import generate_id
from agno.workflow import HumanReview, OnError, Step, StepInput, StepOutput, Workflow
from agno.workflow.types import StepProgress


def _workflow_id(key: str, target: str) -> str:
    # The same catalog entry can point to a different site after a deployment.
    # Keep the previous source's runs addressable by ID but out of the new site's history.
    return "knowledge-refresh-" + generate_id(json.dumps([key, target]))


class _Job(BaseModel):
    knowledge_id: str
    target: str
    caller: str
    account_id: Optional[str] = None
    options: RefreshRequest
    submitted: float


def _inventory(os: Any, key: Optional[str] = None) -> Dict[str, _PageKnowledge]:
    return {
        ident: kb
        for ident, kb in _knowledge_by_id(os.knowledge_instances, key).items()
        if isinstance(kb, _PageKnowledge)
    }


def _history_db(os: Any) -> Any:
    if os.db is not None:
        return os.db
    # Use the collection catalog on a standalone server without a separate OS database.
    databases = {kb.db.id: kb.db for kb in _inventory(os).values() if kb.db is not None}
    return next(iter(databases.values())) if len(databases) == 1 else None


def _database(os: Any) -> Any:
    db = _history_db(os)
    if db is None:
        raise HTTPException(503, "Configure AgentOS(db=...) for refresh history.")
    return db


async def _db_call(db: Any, method: str, **kwargs: Any) -> Any:
    function = getattr(db, method)
    if isinstance(db, AsyncBaseDb):
        return await function(**kwargs)
    return await asyncio.to_thread(function, **kwargs)


def _caller() -> str:
    authority = current_authorization()
    if authority is None:
        return "local"
    principal = authority.context.principal_id
    if not principal:
        raise HTTPException(403, "Refresh requires an identified caller.")
    return ("service:" if authority.service_account else "user:") + principal


async def _allowed(os: Any, key: str, action: str) -> bool:
    if _public_request.get() is not None:
        return False
    authority = current_authorization()
    if authority is None:
        return not os.authorization
    ctx = replace(authority.context, resource_type="knowledge", resource_id=key, action=action)
    return await authority.aauthorizes_route(ctx, ["knowledge:" + action])


async def _actions(os: Any, key: str) -> List[str]:
    if _history_db(os) is None or not await _allowed(os, key, "refresh"):
        return []
    options = [a for a in ("force", "reindex") if await _allowed(os, key, a)]
    return ["refresh", *options, "cancel"]


async def _resolve(os: Any, key: Optional[str], options: RefreshRequest) -> _PageKnowledge:
    inventory = _inventory(os, key)
    eligible = {k: kb for k, kb in inventory.items() if (key is None or k == key) and await _allowed(os, k, "refresh")}
    if not inventory or (key is not None and key not in inventory):
        raise HTTPException(404, "No matching DocsKnowledge or WebsiteKnowledge collection.")
    if not eligible:
        raise HTTPException(403, "Permission to refresh this collection is required.")
    for action in ("force", "reindex"):
        if getattr(options, action):
            eligible = {k: kb for k, kb in eligible.items() if await _allowed(os, k, action)}
            if not eligible:
                raise HTTPException(403, f"Permission to {action} this collection is required.")
    if len(eligible) > 1:
        choices = ", ".join(f"{kb.name} ({k})" for k, kb in eligible.items())
        raise HTTPException(400, "Choose a knowledge_id: " + choices)
    return next(iter(eligible.values()))


async def _authorize_execution(os: Any, app: Any, job: _Job) -> _PageKnowledge:
    authority = current_authorization()
    if _caller() != job.caller or (authority is None and _authorization_enforced(app)):
        raise NonRetryableJobError("Refresh caller changed.")
    if authority is not None and "exp" in authority.context.claims:
        if float(authority.context.claims["exp"]) <= time.time():
            raise NonRetryableJobError("Refresh credential expired.")
    if authority is not None and authority.service_account:
        if authority.context._credential_id:
            valid = await _refresh_credential_role(app, authority.context)
        else:
            row = await _db_call(
                app.state.service_account_verifier.db, "get_service_account", service_account_id=job.account_id
            )
            account = ServiceAccount.from_dict(row) if row else None
            valid = bool(
                account
                and account.principal == authority.context.principal_id
                and not account.is_revoked()
                and not account.is_expired()
            )
            if account:
                authority.context.scopes = list(account.scopes)
        if not valid:
            raise NonRetryableJobError("Refresh credential revoked or expired.")
    try:
        # A request scope may reconstruct authority on every lookup. Use the live role just verified.
        with authorization_scope(lambda: authority):
            kb = await _resolve(os, job.knowledge_id, job.options)
    except HTTPException as exc:
        raise NonRetryableJobError(exc.detail) from None
    if job.target != _target(kb):
        raise NonRetryableJobError("Knowledge source changed after submission.")
    return kb


class _RefreshWorkflow(Workflow):
    async def _apersist_session_and_run(self, session: WorkflowSession, run: WorkflowRunOutput) -> None:
        await super()._apersist_session_and_run(session, run)
        # Workflow writes are best effort. Require a pollable receipt before starting in-process work.
        if run.status == RunStatus.pending and run.queue_attempt is None and run.run_id:
            try:
                saved = await _db_call(self.db, "get_run", run_id=run.run_id, deserialize=False)
            except (Exception, asyncio.CancelledError) as exc:
                # Dispatch hasn't started. Remove only this run so a retry cannot reuse a dead receipt.
                await acleanup_run(run.run_id)
                await _db_call(self.db, "delete_run", run_id=run.run_id)
                if isinstance(exc, asyncio.CancelledError):
                    raise
                raise HTTPException(503, "Could not verify the pending refresh.") from exc
            if not saved:
                await acleanup_run(run.run_id)
                raise HTTPException(503, "Could not persist the pending refresh.")


def _refresh_workflow(os: Any, app: Any, workflow_id: str) -> Workflow:
    db = _database(os)

    async def execute(
        step_input: StepInput, run_context: Optional[RunContext] = None
    ) -> AsyncIterator[Union[StepProgress, StepOutput]]:
        job = _Job.model_validate(step_input.input)
        if run_context is None or workflow_id != _workflow_id(job.knowledge_id, job.target):
            raise NonRetryableJobError("Invalid refresh target.")
        kb = await _authorize_execution(os, app, job)
        request = _Request(knowledge_id=job.knowledge_id, operation="refresh_knowledge")
        started = time.monotonic()
        stream = _run_operation(kb, request, run_context, db, force=job.options.force, reindex=job.options.reindex)
        try:
            async for item in stream:
                if isinstance(item, StepProgress):
                    yield item
                    continue
                assert isinstance(item, SyncReport)
                report = RefreshReport(
                    status=item.status,
                    discovered=item.discovered,
                    new=item.indexed,
                    changed=item.changed,
                    updated=item.updated,
                    removed=item.deleted,
                    skipped=item.skipped,
                    failed=item.failed,
                    uncertain=item.unknown,
                    elapsed_seconds=time.monotonic() - started,
                    errors=[e[:256] for e in item.errors[:20]],
                    failed_paths=[p[:256] for p in item.failed_paths[:20]],
                )
                if item.status == "partial":
                    raise NonRetryableJobError(report.model_dump_json())
                yield StepOutput(content=report.model_dump_json())
        except _ToolInputError as exc:
            raise NonRetryableJobError(str(exc)) from None
        finally:
            await stream.aclose()

    return _RefreshWorkflow(
        id=workflow_id,
        name="Refresh Knowledge",
        db=db,
        input_schema=_Job,
        telemetry=False,
        steps=[Step(name="refresh", executor=execute, max_retries=0, human_review=HumanReview(on_error=OnError.fail))],
    )


def _run_data(row: Dict[str, Any]) -> Dict[str, Any]:
    # SQL adapters wrap the persisted payload. In-memory sessions store it inline.
    return row.get("run_data", row)


def _job(row: Dict[str, Any]) -> _Job:
    try:
        job = _Job.model_validate(_run_data(row)["input"])
        if row["workflow_id"] == _workflow_id(job.knowledge_id, job.target) and row["user_id"] == job.caller:
            return job
    except (KeyError, TypeError, ValidationError):
        pass
    raise HTTPException(404, "Refresh run not found.")


def _result(row: Dict[str, Any]) -> RefreshRun:
    data = _run_data(row)
    run = RefreshRun(
        run_id=row["run_id"],
        knowledge_id=_job(row).knowledge_id,
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row.get("updated_at"),
        progress=data.get("knowledge_counts"),
    )
    if run.status in (RunStatus.completed, RunStatus.error):
        content = str(data.get("content") or "")
        try:
            run.report = RefreshReport.model_validate_json(content[content.index("{") :])
        except ValueError:
            run.status = RunStatus.error
            run.error = "Refresh failed. Check the server logs."
            for marker in (
                "Refresh would keep ",
                "Discovery returned ",
                "Knowledge source changed",
                "Refresh credential",
                "Permission to ",
            ):
                if marker in content:
                    run.error = content[content.index(marker) :][:512]
                    break
        else:
            if run.report.status == "partial":
                run.status = RunStatus.error
                run.error = "Partial refresh. Check failed pages and discovery before retrying."
    return run


def _public_source(kb: _PageKnowledge) -> str:
    # Without an explicit public URL, local development sources default to the private fetch origin.
    return "" if kb.public_url.startswith("http://") and kb.public_url == kb.url else kb.public_url


async def _refresh_history(db: Any, key: str, kb: _PageKnowledge) -> RefreshHistory:
    async def runs(status: Optional[RunStatus] = None, limit: Optional[int] = 32) -> List[RefreshRun]:
        rows, _ = await _db_call(
            db,
            "get_runs",
            workflow_id=_workflow_id(key, _target(kb)),
            status=status,
            limit=limit,
            sort_by="created_at",
            sort_order="desc",
            deserialize=False,
        )
        # Run timestamps are whole seconds. The submission timestamp breaks ties.
        rows.sort(key=lambda row: _job(row).submitted, reverse=True)
        return [_result(row) for row in (rows[:1] if limit else rows)]

    attempts = await runs()
    success = await runs(RunStatus.completed)
    active = await runs(RunStatus.pending, None) + await runs(RunStatus.running, None)
    return RefreshHistory(
        active=active,
        last_attempt=next(iter(attempts), None),
        last_success=next(iter(success), None),
    )


async def _collection_refresh(os: Any, kb: Any) -> Optional[CollectionRefresh]:
    if not isinstance(kb, _PageKnowledge):
        return None
    key = kb.id
    assert key is not None
    db = _history_db(os)
    if db is None or not await _allowed(os, key, "read"):
        return None
    history = await _refresh_history(db, key, kb)
    return CollectionRefresh(
        source=kb.public_url,
        page_count=await kb._apublished_page_count(),
        actions=await _actions(os, key),
        **history.model_dump(),
    )


async def _lookup(os: Any, run_id: str, *, cancel: bool = False) -> RefreshRun:
    row = await _db_call(_database(os), "get_run", run_id=run_id, deserialize=False)
    if not row:
        raise HTTPException(404, "Refresh run not found.")
    job = _job(row)
    key = job.knowledge_id
    if key not in _inventory(os, key):
        raise HTTPException(404, "Refresh collection not found.")
    can_refresh = await _allowed(os, key, "refresh")
    if cancel and not can_refresh:
        raise HTTPException(403, "Cannot cancel this refresh.")
    if not (await _allowed(os, key, "read") or (can_refresh and job.caller == _caller())):
        raise HTTPException(403, "Cannot inspect this refresh.")
    return _result(row)


def _attach_refresh(router: APIRouter, os: Any) -> None:
    submission_lock: Optional[asyncio.Lock] = None

    def check_query(request: Request, *, submission: bool = False) -> None:
        allowed = {"knowledge_id", "require_read"} if submission else {"knowledge_id"}
        if set(request.query_params) - allowed or any(len(request.query_params.getlist(key)) > 1 for key in allowed):
            raise HTTPException(422, "Unexpected or repeated query parameter.")

    @router.get("/knowledge/status", operation_id="get_knowledge_status")
    async def get_knowledge_status(request: Request, knowledge_id: Optional[str] = None) -> List[CollectionStatus]:
        """Return managed collections visible to the caller without contacting their sources."""
        check_query(request)
        inventory = _inventory(os, knowledge_id)
        if knowledge_id is not None and knowledge_id not in inventory:
            raise HTTPException(404, "No matching DocsKnowledge or WebsiteKnowledge collection.")
        results = []
        db = _history_db(os)
        for key, kb in inventory.items():
            if knowledge_id is not None and knowledge_id != key:
                continue
            if not await _allowed(os, key, "read"):
                continue
            # History and pages can live in different databases. Keep the readable
            # parts of each collection without returning database diagnostics.
            history = None
            errors = []
            if db is not None:
                try:
                    history = await _refresh_history(db, key, kb)
                except Exception as exc:
                    log_warning(f"Could not read refresh history for {key} ({type(exc).__name__})")
                    errors.append("Refresh history unavailable.")
            try:
                count = await kb._apublished_page_count()
            except Exception as exc:
                log_warning(f"Could not count published pages for {key} ({type(exc).__name__})")
                count = None
                errors.append("Published count unavailable.")
            results.append(
                CollectionStatus(
                    knowledge_id=key,
                    name=kb.name or key,
                    source=_public_source(kb),
                    page_count=count,
                    actions=await _actions(os, key),
                    history_available=history is not None,
                    error=" ".join(errors) or None,
                    **(history.model_dump() if history else {}),
                )
            )
        if knowledge_id is not None and not results:
            raise HTTPException(403, "Permission to read this collection is required.")
        return results

    @router.post("/knowledge/refresh/preview", operation_id="preview_knowledge_refresh")
    async def preview_knowledge_refresh(
        request: Request, body: Optional[RefreshRequest] = None, knowledge_id: Optional[str] = None
    ) -> RefreshPreview:
        """Compare index links with published paths. No workflow, page downloads or embeddings."""
        check_query(request)
        _caller()
        options = body or RefreshRequest()
        kb = await _resolve(os, knowledge_id, options)
        key = kb.id
        assert key is not None
        try:
            preview = await kb.apreview_refresh(force=options.force, reindex=options.reindex)
        except Exception as exc:
            # Source URLs and database diagnostics may contain credentials.
            log_warning(f"Knowledge preview failed for {key} ({type(exc).__name__})")
            if isinstance(exc, TimeoutError):
                raise HTTPException(503, "Knowledge preview timed out or is busy. Check index availability.") from None
            if isinstance(exc, ValueError):
                raise HTTPException(
                    409, "Cannot preview this collection. Check its source and storage configuration."
                ) from None
            raise HTTPException(503, "Could not inspect the knowledge catalog or discover its index.") from None
        return RefreshPreview(knowledge_id=key, name=kb.name or key, source=_public_source(kb), **preview.model_dump())

    @router.post("/knowledge/refresh", status_code=202, operation_id="refresh_knowledge")
    async def refresh_knowledge(
        request: Request,
        body: Optional[RefreshRequest] = None,
        knowledge_id: Optional[str] = None,
        require_read: bool = False,
        idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    ) -> RefreshReceipt:
        """Refresh a configured collection. Reindexing may incur additional embedding costs.

        Set require_read to check access for subsequent publication verification before submission.
        """
        check_query(request, submission=True)
        options = body or RefreshRequest()
        caller = _caller()
        token = normalize_idempotency_key(idempotency_key)
        session_id = generate_id(json.dumps(["knowledge_refresh", caller, token])) if token else str(uuid4())

        async def resolve_submission(selected: Optional[str]) -> _PageKnowledge:
            kb = await _resolve(os, selected, options)
            # Resolving first preserves the usual ambiguity check for multi-collection deployments.
            assert kb.id is not None
            if require_read and not await _allowed(os, kb.id, "read"):
                raise HTTPException(403, "Verification requires read access to this collection.")
            return kb

        async def prior_receipt() -> Optional[RefreshReceipt]:
            db = _history_db(os)
            if db is None:
                return None
            rows, _ = await _db_call(db, "get_runs", session_id=session_id, limit=1, deserialize=False)
            if not rows:
                return None
            previous = _job(rows[0])
            # A retry without an ID stays bound to the original collection, even
            # after registering another site. Check its current grants and source.
            key = previous.knowledge_id
            if previous.caller != caller or knowledge_id not in (None, key) or previous.options != options:
                raise HTTPException(409, "Idempotency-Key was used for another refresh request.")
            kb = await resolve_submission(key)
            if previous.target != _target(kb):
                raise HTTPException(409, "The knowledge source changed since the original refresh.")
            return RefreshReceipt(run_id=rows[0]["run_id"], knowledge_id=key, status=RunStatus.pending)

        async def wait_for_receipt() -> RefreshReceipt:
            # Another replica can reserve the session or queue ticket before its
            # pending run is readable. Only return a receipt the caller can poll.
            for _ in range(20):
                previous = await prior_receipt()
                if previous:
                    return previous
                await asyncio.sleep(0.05)
            raise HTTPException(409, "Concurrent refresh submission. Retry with the same key.")

        nonlocal submission_lock
        if submission_lock is None:
            # Python 3.9 binds locks to the loop that creates them.
            submission_lock = asyncio.Lock()
        async with submission_lock:
            if token:
                previous = await prior_receipt()
                if previous:
                    return previous
            kb = await resolve_submission(knowledge_id)
            key = kb.id
            assert key is not None
            work = _Job(
                knowledge_id=key,
                target=_target(kb),
                caller=caller,
                account_id=getattr(request.state, "_agno_account_id", None),
                options=options,
                submitted=time.time(),
            )
            workflow_id = _workflow_id(key, work.target)
            workflow = _refresh_workflow(os, request.app, workflow_id)
            worker = getattr(request.app.state, "queue_worker", None)
            payload = work.model_dump(mode="json")

            if worker is not None:
                run_id = str(uuid4())
                queue_key = session_id if token else None
                while True:
                    accepted = await aaccept_queued_run(
                        worker,
                        workflow,
                        "workflow",
                        workflow_id,
                        run_id=run_id,
                        session_id=session_id,
                        user_id=caller,
                        max_attempts=1,
                        idempotency_key=queue_key,
                        payload={"input": payload, "kwargs": {}, "scope": {"source": "knowledge_refresh"}},
                    )
                    if accepted["accepted"]:
                        break
                    if accepted["reason"] == "queue_full":
                        raise HTTPException(429, "Job queue is full.")
                    existing = accepted.get("job")
                    if not existing or existing["component_id"] != workflow_id or existing["user_id"] != caller:
                        raise HTTPException(409, "Conflicting refresh submission.")
                    if existing["status"] != "cancelled" or existing["attempt"]:
                        return await wait_for_receipt()
                    # A user cancellation has a run. A failed prepare leaves only a cancelled ticket.
                    previous = await prior_receipt()
                    if previous:
                        return previous
                    # All replicas retry the aborted submission under the same replacement key.
                    queue_key = generate_id(json.dumps([session_id, existing["id"]]))
            else:
                if getattr(os.queue, "durable", False):
                    raise HTTPException(503, "Durable queue is unavailable.")
                reserved: Optional[bool] = False
                if token and hasattr(workflow.db, "insert_session_if_absent"):
                    session = WorkflowSession(
                        session_id=session_id, user_id=caller, workflow_id=workflow_id, created_at=int(work.submitted)
                    )
                    reserved = await _ainsert_session_if_absent(workflow, session)
                    if reserved is None:
                        raise HTTPException(503, "Could not reserve a refresh session.")
                    if not reserved:
                        return await wait_for_receipt()
                try:
                    result = await workflow.arun(
                        input=payload, session_id=session_id, user_id=caller, background=True, stream=False
                    )
                    if not result.run_id:
                        raise HTTPException(500, "Missing refresh receipt.")
                except (Exception, asyncio.CancelledError):
                    if reserved and await prior_receipt() is None:
                        await _db_call(workflow.db, "delete_session", session_id=session_id, user_id=caller)
                    raise
                run_id = result.run_id
            return RefreshReceipt(run_id=run_id, knowledge_id=key, status=RunStatus.pending)

    @router.get("/knowledge/refresh/{run_id}", operation_id="get_knowledge_refresh")
    async def get_knowledge_refresh(run_id: str) -> RefreshRun:
        return await _lookup(os, run_id)

    @router.post("/knowledge/refresh/{run_id}/cancel", operation_id="cancel_knowledge_refresh")
    async def cancel_knowledge_refresh(request: Request, run_id: str) -> RefreshRun:
        run = await _lookup(os, run_id, cancel=True)
        if run.status in (RunStatus.running, RunStatus.pending):
            worker = getattr(request.app.state, "queue_worker", None)
            if worker is not None:
                await worker.acancel_queued(run_id)
            await acancel_run(run_id)
            return await _lookup(os, run_id)
        return run
