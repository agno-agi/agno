"""Save, run and compare reusable AgentOS eval suites in conversation."""

import asyncio
import atexit
import hashlib
import json
from collections.abc import Coroutine
from contextlib import ExitStack
from dataclasses import dataclass
from functools import partial
from threading import Lock, local
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional
from uuid import uuid4
from weakref import finalize, ref

from anyio.from_thread import BlockingPortal, start_blocking_portal
from fastapi import HTTPException, Request, Response
from pydantic import ValidationError

from agno.db.base import BaseDb
from agno.db.schemas.evals import EvalType
from agno.eval.comparison import _evidence, compare_runs
from agno.eval.utils import _is_thread_affine_db
from agno.os.middleware.user_scope import get_scoped_user_id
from agno.os.routers.evals.saved import _call, _suite
from agno.os.routers.evals.schemas import (
    SavedEvalCase,
    SavedEvalSuite,
    SavedEvalSuiteDefinition,
    SavedEvalSuiteRunInput,
)
from agno.run import RunContext
from agno.run.authorization import requires_permission
from agno.tools.function import UserInputField
from agno.tools.input_required import ToolInputRequired, tool_resume
from agno.tools.toolkit import Toolkit
from agno.utils.log import log_error

if TYPE_CHECKING:
    from agno.os import AgentOS


class _EvalInputError(ValueError):
    """An actionable message intended for the caller."""


class _ThreadLoop:
    """Reuse clients on the thread that owns an in-memory SQLite database."""

    def __init__(self) -> None:
        self.loop = asyncio.new_event_loop()
        finalize(self, self.loop.close)


_sqlite = local()
_portal: Optional[BlockingPortal] = None
_portal_lock = Lock()


def _sync_portal() -> BlockingPortal:
    """Keep cached async target clients on one loop across sync runs and toolkit copies.

    AnyIO copies the caller's context into each call, including its authorization.
    """
    global _portal
    with _portal_lock:
        if _portal is None:
            stack = ExitStack()
            _portal = stack.enter_context(start_blocking_portal())
            atexit.register(stack.close)
        return _portal


@dataclass
class _Access:
    db: Any
    request: Request
    owner: Optional[str]

    async def call(self, method: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        return await _call(self.db, method, *args, user_id=self.owner, **kwargs)

    async def run(self, run_id: str) -> Dict[str, Any]:
        row = await self.call(self.db.get_eval_run, eval_run_id=run_id, deserialize=False)
        if not row or row["eval_type"] != EvalType.SUITE:
            raise _EvalInputError("Suite run not found.")
        return row


def _apply_claims(request: Request) -> None:
    """Forward only overrides from trusted claims, never the conversation's session or dependencies."""
    from agno.os.authz.run_context import _request_overrides
    from agno.os.middleware.jwt import JWTMiddleware
    from agno.os.utils import resolve_ws_jwt_config

    live = _request_overrides.get()
    if live is not None:
        overrides = live()
        if overrides:
            if overrides["user_id"] != request.state.user_id:
                raise PermissionError("The evaluation caller does not match the verified request identity.")
            if overrides["values"].get("session_id") is not None:
                raise PermissionError("Saved suites require fresh sessions.")
            for key, value in overrides["values"].items():
                setattr(request.state, key, value)
            return

    # Direct Python calls and workers can carry a verified authority without a live request.
    claims = request.state.claims
    if not claims:
        return
    validator = resolve_ws_jwt_config(request.app)["validator"]
    session_claim = getattr(validator, "session_id_claim", "session_id")
    if claims.get(session_claim) is not None:
        raise PermissionError("Saved suites require fresh sessions.")
    for entry in request.app.user_middleware:
        if entry.cls is JWTMiddleware:
            for field in ("dependencies", "session_state"):
                keys = entry.kwargs.get(field + "_claims") or []
                values = {key: claims[key] for key in keys if key in claims}
                if values:
                    setattr(request.state, field, values)


def _summary(row: Dict[str, Any]) -> Dict[str, Any]:
    inputs = row.get("eval_input") or {}
    data = row["eval_data"]
    return {
        "run_id": row["run_id"],
        "name": row.get("name"),
        "suite_id": inputs.get("suite_id"),
        "revision": inputs.get("suite_revision"),
        "agent_id": row.get("agent_id"),
        "team_id": row.get("team_id"),
        "version": inputs.get("version"),
        "summary": data["summary"],
    }


def _case_checks(row: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    # Use the run snapshot so subsequent suite edits cannot change the evidence.
    return {
        case["name"]: {
            "expected_tool_calls": case.get("expected_tool_calls"),
            "allow_additional_tool_calls": case.get("allow_additional_tool_calls"),
        }
        for case in (row.get("eval_input") or {}).get("cases", [])
    }


def _check_baseline(row: Dict[str, Any], suite_id: str, revision: int) -> None:
    info = _summary(row)
    if not revision or not info["revision"] or info["suite_id"] != suite_id:
        raise _EvalInputError("Compare runs of the same saved suite.")
    if info["summary"]["status"] not in ("PASS", "FAIL"):
        raise _EvalInputError("Choose a completed baseline.")


def _compare(row: Dict[str, Any], baseline: Dict[str, Any]) -> Dict[str, Any]:
    info = _summary(row)
    _check_baseline(baseline, info["suite_id"], info["revision"])
    if row["run_id"] == baseline["run_id"]:
        raise _EvalInputError("Select two distinct suite runs.")
    diff = compare_runs(
        row["run_id"], row["eval_data"], baseline["run_id"], baseline["eval_data"], suite_id=info["suite_id"]
    )
    # Outcome compares verdicts. Numeric scores can move even when both answers pass.
    before = {c["name"]: c.get("judge_score") for c in baseline["eval_data"]["cases"]}
    after = {c["name"]: c.get("judge_score") for c in row["eval_data"]["cases"]}
    changes = []
    for case in diff.cases:
        change: Dict[str, Any] = {"name": case.name, "outcome": case.outcome}
        if before.get(case.name) is not None or after.get(case.name) is not None:
            change.update(baseline_score=before.get(case.name), candidate_score=after.get(case.name))
        changes.append(change)
    return {
        "baseline": _summary(baseline),
        "summary": diff.summary.model_dump(),
        "cases": changes,
    }


def _protected_changes(current: SavedEvalSuite, proposed: SavedEvalSuiteDefinition) -> List[Dict[str, Any]]:
    """Independent additions preserve existing checks, order and conversation boundaries."""
    before = {c.name: c for c in current.cases}
    after = {c.name: c for c in proposed.cases}
    labels = {c.conversation for c in current.cases if c.conversation}
    changes: List[Dict[str, Any]] = []
    old_order = [k for k in before if k in after]
    new_order = [k for k in after if k in before]
    if old_order != new_order:
        changes.append({"order_before": old_order, "order_after": new_order})
    for name, case in before.items():
        if name not in after:
            changes.append({"removed": case.model_dump(exclude_none=True)})
        elif case != after[name]:
            old, new = case.model_dump(), after[name].model_dump()
            changes.append(
                {"case": name, "changes": {k: {"before": old[k], "after": new[k]} for k in old if old[k] != new[k]}}
            )
    added = [c for c in proposed.cases if c.name not in before]
    if changes or any(c.conversation in labels for c in added):
        for position, item in enumerate(proposed.cases, 1):
            if item.name not in before:
                changes.append({"added_at": position, "case": item.model_dump(exclude_none=True)})
    return changes


def _require_edit_approval(
    current: SavedEvalSuite, proposed: SavedEvalSuiteDefinition, ctx: Optional[RunContext], user: Optional[str]
) -> None:
    changes = _protected_changes(current, proposed)
    resume = tool_resume.get()
    if not changes and resume is None:
        return
    if ctx is None:
        raise _EvalInputError("Changing existing checks requires an interactive approval.")
    # Resume state comes from the stored requirement, never a model argument.
    binding = {
        "suite_id": current.id,
        "revision": current.revision,
        "user_id": user,
        "session_id": ctx.session_id,
        "run_id": ctx.run_id,
        "proposal": hashlib.sha256(proposed.model_dump_json().encode()).hexdigest(),
    }
    if resume is not None:
        if resume.declined or resume.answers.get("approve_eval_edit") is not True or resume.state != binding:
            raise _EvalInputError(
                "Eval update not approved. The suite was not changed. Stop here. "
                "If the user later requests a new review, read the current suite and call save_eval_suite again "
                "to open a new approval."
            )
        return
    summary = {"suite": current.name, "proposed_name": proposed.name, "revision": current.revision, "changes": changes}
    raise ToolInputRequired(
        source="eval_suite_edit",
        pause_id=uuid4().hex,
        resume_state=binding,
        user_input_schema=[
            UserInputField(
                name="approve_eval_edit",
                field_type=bool,
                description="Approve all changes to this saved eval?\n"
                + json.dumps(summary, ensure_ascii=True, indent=2),
            )
        ],
    )


async def _answer(action: Awaitable[Dict[str, Any]]) -> str:
    try:
        return json.dumps({"ok": True, **await action}, default=str)
    except (PermissionError, ToolInputRequired):
        raise
    except HTTPException as exc:
        if exc.status_code == 403:
            raise PermissionError("Access denied for this evaluation.") from exc
        message = str(exc.detail) if exc.status_code < 500 else "Evaluation service unavailable."
    except ValidationError as exc:
        message = str(exc.errors(include_input=False, include_url=False, include_context=False))
    except _EvalInputError as exc:
        message = str(exc)
    except Exception as exc:
        log_error(f"Eval operation failed: {type(exc).__name__}. Set AGNO_LOG_TRACEBACKS=true for details.")
        message = "Evaluation failed. Check the AgentOS logs."
    return json.dumps({"ok": False, "error": message})


class EvalTools(Toolkit):
    """Give a builder access to saved suites on a local AgentOS. Use targets safe for test traffic.

    The case limit bounds work per run. A fresh session does not prevent a target's tools from making writes.
    """

    def __init__(self, agent_os: "AgentOS", *, max_cases: int = 20, **kwargs: Any):
        self._os = ref(agent_os)
        self.max_cases = max_cases
        super().__init__(
            name="evals",
            tools=[self.get_evals, self.save_eval_suite, self.run_eval_suite],
            async_tools=[
                (self.aget_evals, "get_evals"),
                (self.asave_eval_suite, "save_eval_suite"),
                (self.arun_eval_suite, "run_eval_suite"),
            ],
            **kwargs,
        )

    def _call_sync(self, method: Callable[..., Coroutine[Any, Any, str]], *args: Any, **kwargs: Any) -> str:
        """Keep database connections and model clients on the same event loop as REST."""
        server = self._os()
        loop = server._serving_loop if server is not None else None
        try:
            caller_loop = asyncio.get_running_loop()
        except RuntimeError:
            caller_loop = None
        if loop is not None:
            if caller_loop is loop:
                raise RuntimeError(f"Use await {method.__name__}() on the AgentOS serving loop.")
            return asyncio.run_coroutine_threadsafe(method(*args, **kwargs), loop).result()
        if server is not None and isinstance(server.db, BaseDb) and _is_thread_affine_db(server.db):
            if caller_loop is not None:
                raise RuntimeError(f"Use await {method.__name__}() on the SQLite thread's event loop.")
            if not hasattr(_sqlite, "runner"):
                _sqlite.runner = _ThreadLoop()
            return _sqlite.runner.loop.run_until_complete(method(*args, **kwargs))
        return _sync_portal().call(partial(method, *args, **kwargs))

    async def _access(self, ctx: Optional[RunContext], method: str, path: str, *actions: str) -> _Access:
        from agno.company.routines import _person_request
        from agno.os._public_context import _public_request
        from agno.os.auth import _authorization_enforced
        from agno.os.manager.company_tasks import _run_context_identity, _unsigned
        from agno.tools.company import _require_human_creation

        server = self._os()
        if server is None or server.db is None:
            raise _EvalInputError("A local AgentOS database is required.")
        if _public_request.get() is not None:
            raise PermissionError("Public runs cannot manage evals.")
        _require_human_creation(ctx, "manage evals")
        authority, user = _run_context_identity(ctx)
        app = server._manager_app or server._schedule_app or server.get_app()
        if _unsigned(server, authority, user) or (authority is None and _authorization_enforced(app)):
            raise PermissionError("Sign in to manage evals.")
        if authority:
            for action in actions:
                await authority.arequire("evals", action)
        request = _person_request(app, authority, user, method, path)
        if authority is None and user is None:
            # Draft preview distinguishes a local deployment without authentication
            # from an authenticated user who has no scopes.
            del request.state.scopes
        return _Access(server.db, request, get_scoped_user_id(request))

    @requires_permission()
    def get_evals(
        self,
        suite_id: Optional[str] = None,
        run_id: Optional[str] = None,
        compare_with: Optional[str] = None,
        agent_id: Optional[str] = None,
        limit: int = 10,
        page: int = 1,
        _agno_run_context: Optional[RunContext] = None,
        team_id: Optional[str] = None,
    ) -> str:
        """Call without filters to list saved suites. suite_id returns a suite and recent runs. Use agent_id or team_id to filter runs by target. Pass run_id for answers, optionally compare_with a baseline run ID. With run_id, any suite_id, agent_id or team_id filter must match the run. Each case's tools_called comes from that turn's run, including nested team members. Pages start at 1, limit 1 to 50."""
        return self._call_sync(
            self.aget_evals, suite_id, run_id, compare_with, agent_id, limit, page, _agno_run_context, team_id
        )

    @requires_permission()
    async def aget_evals(
        self,
        suite_id: Optional[str] = None,
        run_id: Optional[str] = None,
        compare_with: Optional[str] = None,
        agent_id: Optional[str] = None,
        limit: int = 10,
        page: int = 1,
        _agno_run_context: Optional[RunContext] = None,
        team_id: Optional[str] = None,
    ) -> str:
        return await _answer(
            self._get(suite_id, run_id, compare_with, agent_id, team_id, limit, page, _agno_run_context)
        )

    async def _get(
        self,
        suite_id: Optional[str],
        run_id: Optional[str],
        compare_with: Optional[str],
        agent_id: Optional[str],
        team_id: Optional[str],
        limit: int,
        page: int,
        ctx: Optional[RunContext],
    ) -> Dict[str, Any]:
        access = await self._access(
            ctx, "GET", "/eval-runs" if run_id or agent_id or team_id else "/saved-eval-suites", "read"
        )
        db = access.db
        if agent_id and team_id:
            raise _EvalInputError("Choose one agent_id or team_id.")
        if run_id:
            row = await access.run(run_id)
            result = _summary(row)
            if (
                (suite_id and result["suite_id"] != suite_id)
                or (agent_id and result["agent_id"] != agent_id)
                or (team_id and result["team_id"] != team_id)
            ):
                raise _EvalInputError("The selected run does not match the requested suite or target.")
            checks = _case_checks(row)
            result["cases"] = [
                {
                    **{
                        k: c[k]
                        for k in (
                            "name",
                            "passed",
                            "error",
                            "judge_score",
                            "question",
                            "output",
                            "tools_called",
                            "timed_out",
                            "skipped",
                        )
                        if k in c
                    },
                    **checks.get(c["name"], {}),
                    "reason": _evidence(c, result["summary"]["status"]).reason,
                }
                for c in row["eval_data"]["cases"]
            ]
            if compare_with:
                result["comparison"] = _compare(row, await access.run(compare_with))
            return result
        if compare_with or not 1 <= limit <= 50 or page < 1:
            raise _EvalInputError("compare_with requires run_id. Use limit 1–50 and page >= 1.")
        if not suite_id and not agent_id and not team_id:
            suites, total = await access.call(db.get_eval_suites, limit=limit, page=page)
            return {"suites": suites, "total": total}
        result = {}
        if suite_id:
            saved = _suite(await access.call(db.get_eval_suite, suite_id))
            result["suite"] = saved.model_dump(exclude={"user_id"}, exclude_defaults=True)
        rows, total = await access.call(
            db.get_eval_runs,
            suite_id=suite_id,
            agent_id=agent_id,
            team_id=team_id,
            eval_type=[EvalType.SUITE],
            limit=limit,
            page=page,
            deserialize=False,
        )
        return {**result, "runs": [_summary(row) for row in rows], "total": total}

    @requires_permission()
    def save_eval_suite(
        self,
        name: str,
        cases: List[SavedEvalCase],
        suite_id: Optional[str] = None,
        expected_revision: Optional[int] = None,
        _agno_run_context: Optional[RunContext] = None,
    ) -> str:
        """Create a saved suite or replace all cases using suite_id and expected_revision. Keep existing cases intact for additions. Editing or removing a case, reordering turns or extending an existing conversation pauses for one maintainer approval. Every case including controls needs name, input and either nonempty expected_tool_calls or criteria. Use expected_tool_calls alone for tool checks. Set allow_additional_tool_calls=false to fail if other tools are called. Adding criteria invokes a model judge. Each case sends exactly one user turn. Split follow-ups into separate cases with the same conversation label. Omit the label for independent cases."""
        try:
            return self._call_sync(self.asave_eval_suite, name, cases, suite_id, expected_revision, _agno_run_context)
        except ToolInputRequired:
            return json.dumps(
                {"ok": False, "error": "Existing checks require approval in an async chat. Nothing changed."}
            )

    @requires_permission()
    async def asave_eval_suite(
        self,
        name: str,
        cases: List[SavedEvalCase],
        suite_id: Optional[str] = None,
        expected_revision: Optional[int] = None,
        _agno_run_context: Optional[RunContext] = None,
    ) -> str:
        return await _answer(self._save(name, cases, suite_id, expected_revision, _agno_run_context))

    async def _save(
        self,
        name: str,
        cases: List[SavedEvalCase],
        suite_id: Optional[str],
        expected_revision: Optional[int],
        ctx: Optional[RunContext],
    ) -> Dict[str, Any]:
        if (suite_id is None) != (expected_revision is None) or suite_id == "":
            raise _EvalInputError("Provide both suite_id and expected_revision to edit an existing suite.")
        definition = SavedEvalSuiteDefinition(name=name, cases=cases)
        if suite_id:
            access = await self._access(ctx, "PUT", f"/saved-eval-suites/{suite_id}", "read", "write")
            current = _suite(await access.call(access.db.get_eval_suite, suite_id))
            if expected_revision != current.revision:
                raise _EvalInputError("The suite has changed. Read the current revision and try again.")
            definition.default_timeout = current.default_timeout
            _require_edit_approval(current, definition, ctx, getattr(access.request.state, "user_id", None))
            row = await access.call(
                access.db.update_eval_suite, suite_id, definition.model_dump(), expected_revision=expected_revision
            )
        else:
            access = await self._access(ctx, "POST", "/saved-eval-suites", "write")
            row = await _call(
                access.db, access.db.create_eval_suite, definition.model_dump(), user_id=access.request.state.user_id
            )
        saved = _suite(row)
        return {
            "suite_id": saved.id,
            "revision": saved.revision,
            "name": saved.name,
            "case_count": len(saved.cases),
            "status": "saved",
            "publication_required": False,
        }

    @requires_permission()
    def run_eval_suite(
        self,
        suite_id: str,
        revision: int,
        agent_id: Optional[str] = None,
        version: Optional[int] = None,
        compare_with: Optional[str] = None,
        team_id: Optional[str] = None,
        _agno_run_context: Optional[RunContext] = None,
        *,
        tag: Optional[str] = None,
        case_name: Optional[str] = None,
    ) -> str:
        """Run the exact saved revision on one agent_id or team_id. Omit version for code-defined targets. Pin an exact version for Studio targets when supported. Use tag or case_name to select cases, including their earlier conversation turns. compare_with accepts a completed baseline run ID from any revision of this suite. Each case reports expected tools, whether extras were allowed and tools_called from that turn's run, including nested team members. The target's tools really execute."""
        return self._call_sync(
            self.arun_eval_suite,
            suite_id,
            revision,
            agent_id,
            version,
            compare_with,
            team_id,
            _agno_run_context,
            tag=tag,
            case_name=case_name,
        )

    @requires_permission()
    async def arun_eval_suite(
        self,
        suite_id: str,
        revision: int,
        agent_id: Optional[str] = None,
        version: Optional[int] = None,
        compare_with: Optional[str] = None,
        team_id: Optional[str] = None,
        _agno_run_context: Optional[RunContext] = None,
        *,
        tag: Optional[str] = None,
        case_name: Optional[str] = None,
    ) -> str:
        return await _answer(
            self._run(suite_id, revision, agent_id, version, compare_with, team_id, _agno_run_context, tag, case_name)
        )

    async def _run(
        self,
        suite_id: str,
        revision: int,
        agent_id: Optional[str],
        version: Optional[int],
        compare_with: Optional[str],
        team_id: Optional[str],
        ctx: Optional[RunContext],
        tag: Optional[str],
        case_name: Optional[str],
    ) -> Dict[str, Any]:
        from agno.os.utils import flatten_routes
        from agno.registry._reserved import RESERVED_MANAGER_IDS

        access = await self._access(ctx, "POST", f"/saved-eval-suites/{suite_id}/runs", "read", "write")
        _apply_claims(access.request)
        target = SavedEvalSuiteRunInput(
            agent_id=agent_id, team_id=team_id, revision=revision, version=version, tag=tag, case_name=case_name
        )
        if (agent_id or team_id) in RESERVED_MANAGER_IDS:
            raise _EvalInputError("Choose a user agent or team.")
        suite = _suite(await access.call(access.db.get_eval_suite, suite_id))
        if len(target._select(suite)) > self.max_cases:
            raise _EvalInputError(
                f"This chat can run up to {self.max_cases} cases at once, including earlier turns. Select a smaller set with tag or case_name."
            )
        baseline = await access.run(compare_with) if compare_with else None
        if baseline:
            _check_baseline(baseline, suite_id, revision)
        # Use the local route's target checks, fresh sessions, exact version resolution and persistence.
        for route in flatten_routes(access.request.app.routes):
            if getattr(route, "operation_id", None) == "run_saved_eval_suite":
                report = await route.endpoint(
                    request=access.request,
                    response=Response(),
                    suite_id=suite_id,
                    target=target,
                    db_id=access.db.id,
                    # The definition table already exists even before the first run creates its results table.
                    table=access.db.eval_suites_table_name,
                )
                break
        else:
            raise _EvalInputError("Saved eval runs are unavailable on this AgentOS.")
        # The route returns the completed report even when saving it failed. Never discard
        # that result or prompt the caller to repeat a run with real side effects.
        row = {**report.model_dump(), "run_id": report.id}
        result = _summary(row)
        try:
            await access.run(report.id)
        except PermissionError:
            raise
        except Exception:
            result["warning"] = "The target ran, but the saved report is unavailable. Do not retry automatically."
        checks = _case_checks(row)
        result["cases"] = [
            {
                **{k: c[k] for k in ("name", "passed", "judge_score", "tools_called") if c.get(k) is not None},
                **checks.get(c["name"], {}),
            }
            for c in row["eval_data"]["cases"]
        ]
        if baseline:
            result["comparison"] = _compare(row, baseline)
        return result


EvalTools.aget_evals.__doc__ = EvalTools.get_evals.__doc__
EvalTools.asave_eval_suite.__doc__ = EvalTools.save_eval_suite.__doc__
EvalTools.arun_eval_suite.__doc__ = EvalTools.run_eval_suite.__doc__
