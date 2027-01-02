"""Persist reusable checks independently of the target selected at execution time."""

import hashlib
import json
from functools import partial
from typing import Any, Awaitable, Callable, Dict, Optional, Union
from uuid import uuid4

from anyio import CapacityLimiter, to_thread
from anyio.lowlevel import RunVar
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from agno.db.base import AsyncBaseDb, BaseDb
from agno.db.schemas.evals import EvalSuiteConflict
from agno.eval.utils import _is_thread_affine_db
from agno.os.auth import INTERNAL_SCHEDULER_USER_ID
from agno.os.middleware.user_scope import _schedule_owner_from_header, get_scoped_user_id
from agno.os.routers.evals.schemas import (
    EvalSchema,
    EvalSuiteCaseInput,
    EvalSuiteInput,
    SavedEvalSuite,
    SavedEvalSuiteDefinition,
    SavedEvalSuiteRunInput,
    SavedEvalSuiteSummary,
)
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.os.utils import get_db
from agno.remote.base import RemoteDb

_Db = Union[BaseDb, AsyncBaseDb]
_db_limiter: RunVar[CapacityLimiter] = RunVar("saved_eval_db_limiter")


def suite_run_input_snapshot(body: EvalSuiteInput) -> Dict[str, Any]:
    """Keep the exact definition in the run even after the saved suite is edited or deleted."""
    saved = body._saved_definition
    # Generated sessions belong to the execution, never to a replay or idempotency check.
    excluded = {"dependencies", "session_id"} if saved else {"dependencies"}
    snapshot = body.model_dump(exclude={"cases": {"__all__": excluded}})
    if saved is not None:
        snapshot.update(
            suite_id=saved.id,
            suite_revision=saved.revision,
            suite_definition=saved._definition_payload(),
        )
    return snapshot


def saved_case_fingerprints(definition: Dict[str, Any]) -> Dict[str, str]:
    """Match executable checks across revisions, including the prompts leading up to each turn."""
    history: Dict[str, str] = {}
    fingerprints = {}
    for case in definition["cases"]:
        label = case["conversation"]
        previous = history.get(label) if label else None
        # Compare what the target was asked and how its answer was scored. Timeouts
        # already surface as errors and reliability matches a set of tool names.
        checks = {"input": case["input"]}
        if case["expected_tool_calls"]:
            checks["expected_tool_calls"] = sorted(set(case["expected_tool_calls"]))
            checks["allow_additional_tool_calls"] = case["allow_additional_tool_calls"]
        if case["criteria"]:
            for key in ("criteria", "judge_mode", "judge_model_provider", "judge_model_id"):
                checks[key] = case[key]
            if case["judge_mode"] == "numeric":
                checks["judge_threshold"] = case["judge_threshold"]
        payload = json.dumps([previous, checks], sort_keys=True)
        fingerprints[case["name"]] = hashlib.sha256(payload.encode()).hexdigest()
        if label:
            # Changing an earlier grader does not change the conversation seen by the target.
            history[label] = hashlib.sha256(json.dumps([previous, case["input"]]).encode()).hexdigest()
    return fingerprints


def _bind_target(saved: SavedEvalSuite, target: SavedEvalSuiteRunInput) -> EvalSuiteInput:
    if target.revision != saved.revision:
        raise HTTPException(status_code=409, detail="The suite has changed. Read the current revision and try again.")
    options: Dict[str, Any] = {}
    if target.version is not None:
        if "version" not in EvalSuiteInput.model_fields:
            raise HTTPException(status_code=422, detail="This server does not support versioned eval targets")
        options["version"] = target.version
    sessions: Dict[str, str] = {}
    cases = []
    for case in target._select(saved):
        # A conversation label never resolves to an existing session. Unlabelled cases get
        # the runner's usual independent session.
        session_id = None
        if case.conversation:
            session_id = sessions.setdefault(case.conversation, f"eval-{uuid4()}")
        cases.append(
            EvalSuiteCaseInput(
                **case.model_dump(exclude={"conversation", "sources"}),
                agent_id=target.agent_id,
                team_id=target.team_id,
                session_id=session_id,
            )
        )
    if not cases:
        raise HTTPException(status_code=400, detail="No cases match the given tag or name")
    body = EvalSuiteInput(
        name=saved.name,
        cases=cases,
        default_timeout=saved.default_timeout,
        tag=target.tag,
        case_name=target.case_name,
        **options,
    )
    body._saved_definition = saved
    return body


async def _call(db: _Db, operation: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    try:
        if isinstance(db, AsyncBaseDb):
            return await operation(*args, **kwargs)
        if _is_thread_affine_db(db):
            return operation(*args, **kwargs)
        # Sync FastAPI handlers can occupy every default worker slot while waiting
        # for EvalTools on this loop. Give their DB calls an independent, bounded pool.
        limiter = _db_limiter.get(None)
        if limiter is None:
            limiter = CapacityLimiter(to_thread.current_default_thread_limiter().total_tokens)
            _db_limiter.set(limiter)
        return await to_thread.run_sync(partial(operation, *args, **kwargs), limiter=limiter)
    except EvalSuiteConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except NotImplementedError as exc:
        raise HTTPException(status_code=501, detail="This database does not support saved eval suites") from exc


def _suite(row: Optional[Dict[str, Any]]) -> SavedEvalSuite:
    if row is None:
        raise HTTPException(status_code=404, detail="Saved eval suite not found")
    return SavedEvalSuite.model_validate(row)


def attach_saved_eval_routes(
    router: APIRouter,
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]],
    run_posted_suite: Callable[..., Awaitable[EvalSchema]],
) -> None:
    async def _database(db_id: Optional[str] = None, table: Optional[str] = None) -> _Db:
        db = await get_db(dbs, db_id, table)
        if isinstance(db, RemoteDb):
            raise HTTPException(status_code=501, detail="Manage saved eval suites on the remote server directly")
        return db

    @router.post("/saved-eval-suites", status_code=201, operation_id="create_saved_eval_suite")
    async def create_saved_eval_suite(
        request: Request, definition: SavedEvalSuiteDefinition, db: _Db = Depends(_database)
    ) -> SavedEvalSuite:
        principal = getattr(request.state, "user_id", None)
        owner = get_scoped_user_id(request) or (
            _schedule_owner_from_header(request) if principal == INTERNAL_SCHEDULER_USER_ID else principal
        )
        return _suite(await _call(db, db.create_eval_suite, definition.model_dump(), user_id=owner))

    @router.get("/saved-eval-suites", operation_id="list_saved_eval_suites")
    async def list_saved_eval_suites(
        request: Request, limit: int = Query(20, ge=1, le=100), page: int = Query(1, ge=1), db: _Db = Depends(_database)
    ) -> PaginatedResponse[SavedEvalSuiteSummary]:
        rows, total = await _call(db, db.get_eval_suites, user_id=get_scoped_user_id(request), limit=limit, page=page)
        return PaginatedResponse[SavedEvalSuiteSummary](
            data=[SavedEvalSuiteSummary.model_validate(row) for row in rows],
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    @router.get("/saved-eval-suites/{suite_id}", operation_id="get_saved_eval_suite")
    async def get_saved_eval_suite(request: Request, suite_id: str, db: _Db = Depends(_database)) -> SavedEvalSuite:
        return _suite(await _call(db, db.get_eval_suite, suite_id, user_id=get_scoped_user_id(request)))

    @router.put("/saved-eval-suites/{suite_id}", operation_id="update_saved_eval_suite")
    async def update_saved_eval_suite(
        request: Request,
        suite_id: str,
        definition: SavedEvalSuiteDefinition,
        expected_revision: int = Query(..., ge=1, le=2**31 - 1),
        db: _Db = Depends(_database),
    ) -> SavedEvalSuite:
        return _suite(
            await _call(
                db,
                db.update_eval_suite,
                suite_id,
                definition.model_dump(),
                expected_revision=expected_revision,
                user_id=get_scoped_user_id(request),
            )
        )

    @router.delete("/saved-eval-suites/{suite_id}", status_code=204, operation_id="delete_saved_eval_suite")
    async def delete_saved_eval_suite(
        request: Request,
        suite_id: str,
        expected_revision: int = Query(..., ge=1, le=2**31 - 1),
        db: _Db = Depends(_database),
    ) -> Response:
        if not await _call(
            db, db.delete_eval_suite, suite_id, expected_revision=expected_revision, user_id=get_scoped_user_id(request)
        ):
            raise HTTPException(status_code=404, detail="Saved eval suite not found")
        return Response(status_code=204)

    @router.post(
        "/saved-eval-suites/{suite_id}/runs",
        operation_id="run_saved_eval_suite",
        responses={202: {"model": EvalSchema, "description": "Accepted for background execution"}},
    )
    async def run_saved_eval_suite(
        request: Request,
        response: Response,
        suite_id: str,
        target: SavedEvalSuiteRunInput,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        background: bool = False,
    ) -> EvalSchema:
        """Run the current revision in fresh sessions. With background=true, poll GET /eval-runs/{id}."""
        if getattr(request.state, "session_id", None) is not None:
            raise HTTPException(status_code=403, detail="Saved suites require fresh sessions")
        saved = await get_saved_eval_suite(request, suite_id, db=await _database(db_id, table))
        return await run_posted_suite(
            request=request,
            response=response,
            eval_suite_input=_bind_target(saved, target),
            db_id=db_id,
            table=table,
            background=background,
        )
