"""Schedule executor -- fires HTTP requests for due schedules."""

import asyncio
import json
import time
from contextvars import ContextVar
from inspect import signature
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import parse_qsl, quote, urlsplit

from agno.db.schemas.scheduler import (
    EVAL_SUITE_FROM_BODY_ENDPOINT_RE,
    EVAL_SUITE_RUN_ENDPOINT_RE,
    RESERVED_RUN_METADATA_KEYS,
    RUN_ENDPOINT_RE,
    SAVED_EVAL_SUITE_RUN_ENDPOINT_RE,
    SCHEDULE_ID_HEADER,
    SCHEDULE_OWNER_HEADER,
    SCHEDULED_RUN_METADATA_KEY,
    Schedule,
    match_run_endpoint,
)
from agno.scheduler.run_id import new_schedule_run_id
from agno.utils.log import log_error, log_info, log_warning

try:
    import httpx
except ImportError:
    httpx = None  # type: ignore[assignment]

# Terminal run statuses (RunStatus enum values from agno.run.base)
_TERMINAL_STATUSES = {"COMPLETED", "CANCELLED", "ERROR", "PAUSED"}

# Default polling interval in seconds for background run status checks
_DEFAULT_POLL_INTERVAL = 30


def _to_form_value(v: Any) -> str:
    """Convert a payload value to a JSON-safe form string."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return str(v)


# A safety margin past a run's timeout before nothing is left to record its final status.
RUN_DEADLINE_MARGIN_SECONDS = 300


def run_deadline(triggered_at: int, timeout_seconds: int) -> int:
    """When the executor has stopped waiting on a run, plus the safety margin."""
    return triggered_at + timeout_seconds + RUN_DEADLINE_MARGIN_SECONDS


def terminal_run_status(data: Dict[str, Any], company_routine: bool) -> Optional[Tuple[str, Optional[str]]]:
    """Map a finished component run to its schedule run status and error; None while it has not finished."""
    result = terminal_run_result(data, company_routine)
    return (result["status"], result["error"]) if result else None


def _http_failure(resp: Any) -> str:
    """Like the Source readers' "request failed with status", plus the JSON ``detail`` when the body has one."""
    message = f"Executor request failed with status {resp.status_code}"
    try:
        detail = resp.json().get("detail")
    except Exception:
        detail = None
    return f"{message}: {detail}" if isinstance(detail, str) and detail else message


def terminal_run_result(data: Dict[str, Any], company_routine: bool) -> Optional[Dict[str, Any]]:
    """Fields persisted when polling or settling a finished run during cancellation."""
    run_status = data.get("status")
    if run_status not in _TERMINAL_STATUSES:
        return None
    output = ScheduleExecutor._extract_output(data)
    error = None
    if run_status == "PAUSED":
        status = "paused"
    elif run_status == "CANCELLED":
        status, error = "cancelled", data.get("error") or "Run was cancelled"
    else:
        if company_routine:
            from agno.company.routines import _routine_result

            error, report = _routine_result(data)
            if report:
                output = {**(output or {}), **report}
        if run_status == "ERROR" and not error:
            error = data.get("error") or f"Run failed with status {run_status}"
        status = "failed" if error else "success"
    return {"status": status, "error": error, "output": output}


def terminal_eval_suite_result(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Map a finished eval suite run to its schedule run status and error; None while it is RUNNING.

    A FAIL is a failed run, as a Company routine that completed but failed its check is.
    """
    eval_data = data.get("eval_data") or {}
    summary = eval_data.get("summary") or {}
    suite_status = summary.get("status")
    if suite_status == "RUNNING":
        return None
    if suite_status == "PASS":
        return {"status": "success", "error": None}
    if suite_status == "FAIL":
        # Failed checks are a verdict, which a retry would only repeat. A case with an error did not get one.
        errored = any(case.get("error") and not case.get("skipped") for case in eval_data.get("cases") or [])
        error = f"{summary.get('failed')} of {summary.get('total')} cases failed"
        return {"status": "failed", "error": error, "retryable": errored}
    if suite_status == "CANCELLED":
        # A cancelled suite run was stopped on purpose, so it is neither a failure nor retried.
        return {"status": "cancelled", "error": eval_data.get("error") or "Eval suite run was cancelled"}
    error = eval_data.get("error") or f"Eval suite run ended with status {suite_status}"
    return {"status": "failed", "error": error}


_active_schedule_run: ContextVar[Optional[tuple]] = ContextVar("active_schedule_run", default=None)


def _preserve_updated_at(db: Any, method: str, schedule: Schedule) -> Dict[str, Any]:
    """Keyword for a ``db.<method>`` write that keeps a Company routine's last-edit time.

    An adapter that does not name the parameter still gets the write: skipping a release or a disable
    would leave a failing schedule stuck or armed. Its updated_at advances, and a warning is logged.
    """
    if schedule.managed_by == "company":
        if "preserve_updated_at" in signature(getattr(db, method)).parameters:
            return {"preserve_updated_at": True}
        log_warning(
            f"{type(db).__name__}.{method} does not accept preserve_updated_at; "
            f"schedule {schedule.id} will have its updated_at advanced"
        )
    return {}


class ScheduleExecutor:
    """Execute a schedule by calling its endpoint on the AgentOS server.

    For run endpoints (``/agents/*/runs``, ``/teams/*/runs``, etc.) the executor
    submits a background run (``background=true``), then polls the run status
    endpoint until it reaches a terminal state (COMPLETED, ERROR, CANCELLED, PAUSED).

    For all other endpoints a simple request/response cycle is used.
    """

    def __init__(
        self,
        base_url: str,
        internal_service_token: str,
        timeout: int = 3600,
        poll_interval: int = _DEFAULT_POLL_INTERVAL,
    ) -> None:
        if httpx is None:
            raise ImportError("`httpx` not installed. Please install it using `pip install httpx`")
        self.base_url = base_url.rstrip("/")
        self.internal_service_token = internal_service_token
        self.timeout = timeout
        self.poll_interval = poll_interval
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create the shared httpx.AsyncClient."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=httpx.Timeout(self.timeout))
        return self._client

    async def close(self) -> None:
        """Close the shared httpx client."""
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def _manual_run_options(self, schedule: Schedule, db: Any) -> Dict[str, Any]:
        """Additional conditions for inserting a manually triggered run."""
        return {}

    # ------------------------------------------------------------------
    async def execute(
        self,
        schedule: Union[Schedule, Dict[str, Any]],
        db: Any,
        release_schedule: bool = True,
    ) -> Dict[str, Any]:
        """Execute *schedule* and persist run records.

        Args:
            schedule: Schedule object or dict (from DB).
            db: The DB adapter instance (must have scheduler methods).
            release_schedule: Whether to release the lock after execution.

        Returns:
            The ScheduleRun dict.
        """
        from agno.scheduler.cron import next_run_for

        # Normalize to Schedule dataclass for typed access
        sched = Schedule.from_dict(schedule) if isinstance(schedule, dict) else schedule

        schedule_id: Optional[str] = None
        run_id_value: Optional[str] = None
        session_id_value: Optional[str] = None
        last_status = "failed"
        last_status_code: Optional[int] = None
        last_error: Optional[str] = None
        last_input: Optional[Dict[str, Any]] = None
        last_output: Optional[Dict[str, Any]] = None
        last_requirements: Optional[List[Dict[str, Any]]] = None
        run_record_id: Optional[str] = None
        run_dict: Dict[str, Any] = {}

        try:
            schedule_id = sched.id
            # A control-plane-managed schedule must fire the exact component its
            # provenance names: a repointed endpoint under an old target is
            # refused rather than executed. The refusal must be visible, so it
            # is recorded as a failed run and the schedule is disabled with a
            # reason instead of silently re-arming on every tick.
            if sched.managed_by is not None and sched.target_type and sched.target_id:
                if not match_run_endpoint(sched.endpoint, sched.target_type, sched.target_id):
                    last_error = (
                        f"Schedule {sched.id} endpoint {sched.endpoint!r} does not match its "
                        f"provenance target {sched.target_type}:{sched.target_id}; refusing to execute"
                    )
                    log_error(last_error)

                    run_record_id = new_schedule_run_id()
                    now = int(time.time())
                    run_dict = {
                        "id": run_record_id,
                        "schedule_id": schedule_id,
                        "attempt": 1,
                        "triggered_at": now,
                        "completed_at": None,
                        "status": "running",
                        "status_code": None,
                        "run_id": None,
                        "session_id": None,
                        "error": None,
                        "input": None,
                        "output": None,
                        "requirements": None,
                        # Denormalised from the parent Schedule so the runs router can scope without a JOIN
                        "user_id": sched.user_id,
                        "created_at": now,
                    }
                    if asyncio.iscoroutinefunction(getattr(db, "create_schedule_run", None)):
                        await db.create_schedule_run(run_dict)
                    else:
                        db.create_schedule_run(run_dict)

                    drift_updates: Dict[str, Any] = {
                        "completed_at": int(time.time()),
                        "status": "failed",
                        "error": last_error,
                    }
                    if asyncio.iscoroutinefunction(getattr(db, "update_schedule_run", None)):
                        await db.update_schedule_run(run_record_id, **drift_updates)
                    else:
                        db.update_schedule_run(run_record_id, **drift_updates)

                    disabled_reason = f"endpoint_drift:{sched.endpoint}!={sched.target_type}:{sched.target_id}"
                    try:
                        disable = {
                            "enabled": False,
                            "disabled_reason": disabled_reason,
                            **_preserve_updated_at(db, "update_schedule", sched),
                        }
                        if asyncio.iscoroutinefunction(getattr(db, "update_schedule", None)):
                            await db.update_schedule(schedule_id, **disable)
                        else:
                            db.update_schedule(schedule_id, **disable)
                    except Exception as exc:
                        log_error(f"Failed to disable schedule {schedule_id} after endpoint drift: {exc}")

                    final_run = dict(run_dict)
                    final_run.update(drift_updates)
                    return final_run
            max_attempts = max(1, (sched.max_retries or 0) + 1)
            retry_delay = sched.retry_delay_seconds or 60
            for attempt in range(1, max_attempts + 1):
                run_record_id = new_schedule_run_id()
                now = int(time.time())

                run_dict = {
                    "id": run_record_id,
                    "schedule_id": schedule_id,
                    "attempt": attempt,
                    "triggered_at": now,
                    "completed_at": None,
                    "status": "running",
                    "status_code": None,
                    "run_id": None,
                    "session_id": None,
                    "error": None,
                    "input": None,
                    "output": None,
                    "requirements": None,
                    # Denormalised from the parent Schedule so the runs router can scope without a JOIN
                    "user_id": sched.user_id,
                    "created_at": now,
                }

                run_kwargs = {} if release_schedule else self._manual_run_options(sched, db)
                if asyncio.iscoroutinefunction(getattr(db, "create_schedule_run", None)):
                    await db.create_schedule_run(run_dict, **run_kwargs)
                else:
                    db.create_schedule_run(run_dict, **run_kwargs)

                try:
                    token = _active_schedule_run.set((db, run_record_id))
                    try:
                        result = await self._call_endpoint(sched)
                    finally:
                        _active_schedule_run.reset(token)
                    last_status = result.get("status", "success")
                    last_status_code = result.get("status_code")
                    last_error = result.get("error")
                    run_id_value = result.get("run_id") or run_id_value
                    session_id_value = result.get("session_id") or session_id_value
                    last_input = result.get("input")
                    last_output = result.get("output")
                    last_requirements = result.get("requirements")

                    updates: Dict[str, Any] = {
                        "completed_at": int(time.time()),
                        "status": last_status,
                        "status_code": last_status_code,
                        "run_id": run_id_value,
                        "session_id": session_id_value,
                        "error": last_error,
                        "input": last_input,
                        "output": last_output,
                        "requirements": last_requirements,
                    }
                    retryable = result.get("retryable", True)
                except Exception as exc:
                    last_status = "failed"
                    last_error = str(exc)
                    log_error(f"Schedule {schedule_id} attempt {attempt} failed: {exc}")

                    updates = {
                        "completed_at": int(time.time()),
                        "status": "failed",
                        "error": last_error,
                    }
                    retryable = True

                if asyncio.iscoroutinefunction(getattr(db, "update_schedule_run", None)):
                    await db.update_schedule_run(run_record_id, **updates)
                else:
                    db.update_schedule_run(run_record_id, **updates)
                if last_status in ("success", "paused", "cancelled") or not retryable:
                    break

                if attempt < max_attempts:
                    log_info(f"Schedule {schedule_id}: retrying in {retry_delay}s (attempt {attempt}/{max_attempts})")
                    await asyncio.sleep(retry_delay)

            # Build final snapshot for the caller
            final_run = dict(run_dict)
            final_run["status"] = last_status
            final_run["status_code"] = last_status_code
            final_run["error"] = last_error
            final_run["run_id"] = run_id_value
            final_run["session_id"] = session_id_value
            final_run["input"] = last_input
            final_run["output"] = last_output
            final_run["requirements"] = last_requirements
            final_run["completed_at"] = int(time.time())

            return final_run

        except asyncio.CancelledError as e:
            log_warning(f"Schedule {schedule_id} execution cancelled: {str(e)}")
            if run_record_id is not None:
                cancel_updates: Dict[str, Any] = {
                    "completed_at": int(time.time()),
                    "status": "cancelled",
                    "error": "Execution cancelled during shutdown",
                }
                try:
                    if asyncio.iscoroutinefunction(getattr(db, "update_schedule_run", None)):
                        await db.update_schedule_run(run_record_id, **cancel_updates)
                    else:
                        db.update_schedule_run(run_record_id, **cancel_updates)
                except Exception:
                    pass
            raise

        finally:
            # Always release the schedule lock so it doesn't stay stuck
            if release_schedule and schedule_id is not None:
                try:
                    next_run_at = next_run_for(sched.cron, sched.timezone or "UTC")
                except Exception as e:
                    log_warning(
                        f"Failed to compute next_run_at for schedule {schedule_id}; "
                        f"disabling schedule to prevent it from becoming stuck: {e}",
                    )

                    next_run_at = None
                    try:
                        disable = {"enabled": False, **_preserve_updated_at(db, "update_schedule", sched)}
                        if asyncio.iscoroutinefunction(getattr(db, "update_schedule", None)):
                            await db.update_schedule(schedule_id, **disable)
                        else:
                            db.update_schedule(schedule_id, **disable)
                    except Exception as exc:
                        log_error(f"Failed to disable schedule {schedule_id} after cron failure: {exc}")

                try:
                    release_kwargs: Dict[str, Any] = {"next_run_at": next_run_at}
                    # A poller can reclaim with the same worker ID. Match the
                    # individual claim so an expired invocation cannot release it.
                    # Older custom adapters retain their existing release API.
                    parameters = signature(db.release_schedule).parameters
                    if sched.locked_by is not None and "worker_id" in parameters:
                        release_kwargs["worker_id"] = sched.locked_by
                    if sched.locked_at is not None and "locked_at" in parameters:
                        release_kwargs["locked_at"] = sched.locked_at
                    release_kwargs.update(_preserve_updated_at(db, "release_schedule", sched))
                    if asyncio.iscoroutinefunction(getattr(db, "release_schedule", None)):
                        await db.release_schedule(schedule_id, **release_kwargs)
                    else:
                        db.release_schedule(schedule_id, **release_kwargs)
                except Exception as exc:
                    log_error(f"Failed to release schedule {schedule_id}: {exc}")

    # ------------------------------------------------------------------
    async def _call_endpoint(self, schedule: Schedule) -> Dict[str, Any]:
        """Make the HTTP call to the schedule's endpoint."""
        method = (schedule.method or "POST").upper()
        endpoint = schedule.endpoint
        from agno.run.authorization import AUTHORIZATION_HEADER, AUTHORIZATION_KEY

        payload = dict(schedule.payload or {})
        payload.pop("_agno_company_acceptance", None)
        has_authority = AUTHORIZATION_KEY in payload
        snapshot = payload.pop(AUTHORIZATION_KEY, None)
        if schedule.managed_by == "company":
            unscoped = snapshot is None
            snapshot = dict(
                snapshot
                or {"context": {"principal_id": schedule.user_id}, "service_account": True, "enforce_tools": True}
            )
            snapshot["company_routine_unscoped"] = unscoped
            snapshot["company_routine_id"] = schedule.id
            metadata = payload.get("metadata") or {}
            snapshot["company_goal_id"] = metadata.get("goal_id")
            snapshot["company_routine"] = True
            # One allowance across every member and step of this Routine execution.
            active = _active_schedule_run.get()
            skills = metadata.get("skills") or []
            snapshot.pop("company_finding_run_id", None)
            snapshot.pop("company_findings_only", None)
            if active and isinstance(skills, list) and "report-finding" in skills:
                from agno.company.routines import _findings_only_config

                snapshot["company_finding_run_id"] = active[1]
                snapshot["company_findings_only"] = _findings_only_config(metadata)
            has_authority = True
        elif snapshot is not None:
            # The saved authority is the creator's, and nobody is present when the schedule fires.
            snapshot = {**snapshot, "scheduled": True}
        timeout_seconds = schedule.timeout_seconds or self.timeout
        url = f"{self.base_url}{endpoint}"

        match = RUN_ENDPOINT_RE.match(endpoint)
        is_run_endpoint = match is not None and method == "POST"

        headers: Dict[str, str] = {
            "Authorization": f"Bearer {self.internal_service_token}",
        }
        if schedule.managed_by != "company":
            headers[SCHEDULE_ID_HEADER] = quote(schedule.id, safe="")
        if has_authority:
            # Loaded from the schedule, where it was stored when a person saved it. It is None when the
            # schedule was saved with authorization off, and is forwarded as it is.
            saved = {**snapshot, "saved": True} if snapshot is not None else None
            headers[AUTHORIZATION_HEADER] = json.dumps(saved, ensure_ascii=True)
        if schedule.user_id is not None:
            # Percent-encoded: header values must be latin-1, and padded ids stay distinct from bare ones
            headers[SCHEDULE_OWNER_HEADER] = quote(schedule.user_id, safe="")

        client = await self._get_client()

        if is_run_endpoint and match is not None:
            # "version" is stripped: schedules always fire the live published
            # version, so a payload-smuggled pin must not turn a schedule into
            # a draft-preview channel. The same draft pin also rides in run
            # metadata (``agno_component_version``), which the run-start route
            # carries onto the run, so scrub it from any forwarded metadata -
            # and from the top level - or a crafted schedule smuggles a draft
            # preview the lifecycle routes would then re-resolve. The other
            # runtime-owned keys (the dispatch lineage pair) get the same
            # scrub: schedule payloads are builder-writable, so they are an
            # inbound channel for a forged chain.
            sanitized_payload = dict(payload)
            raw_metadata = sanitized_payload.get("metadata")
            if isinstance(raw_metadata, str):
                try:
                    raw_metadata = json.loads(raw_metadata)
                except (ValueError, TypeError):
                    raw_metadata = None
            if isinstance(raw_metadata, dict):
                sanitized_payload["metadata"] = {
                    k: v for k, v in raw_metadata.items() if k not in RESERVED_RUN_METADATA_KEYS
                }
            elif "metadata" in sanitized_payload:
                # The run routes accept only a JSON object here and answer 4xx
                # for anything else. A schedule stored with a non-object
                # metadata would then fail on every attempt of every tick,
                # forever, with no tick able to repair it - so drop the field
                # rather than fire a request that can only fail.
                sanitized_payload.pop("metadata")
                log_warning(
                    f"Schedule {schedule.id}: dropping non-object metadata from the payload; "
                    "run endpoints accept a JSON object."
                )
            form_payload = {
                k: _to_form_value(v)
                for k, v in sanitized_payload.items()
                if k not in ("stream", "background", "version", *RESERVED_RUN_METADATA_KEYS)
            }
            form_payload["stream"] = "false"
            form_payload["background"] = "true"
            if snapshot is None:
                # With a saved authority the run carries "scheduled" on it. With none, or with one
                # saved empty where authorization is off, the run's metadata is the only place left
                # to say that nobody is present. Written after the payload's own metadata, so a
                # schedule cannot leave it out.
                kept = sanitized_payload.get("metadata")
                marked = {**(kept if isinstance(kept, dict) else {}), SCHEDULED_RUN_METADATA_KEY: True}
                form_payload["metadata"] = _to_form_value(marked)

            # The owner wins over the user-controlled payload: a crafted schedule must not run as another user
            form_payload.pop("user_id", None)
            if schedule.user_id is not None:
                form_payload["user_id"] = schedule.user_id

            resource_type = match.group(1)
            resource_id = match.group(2)

            return await self._background_run(
                client,
                url,
                headers,
                form_payload,
                resource_type,
                resource_id,
                timeout_seconds,
            )
        elif method == "POST" and (
            EVAL_SUITE_RUN_ENDPOINT_RE.match(endpoint)
            or SAVED_EVAL_SUITE_RUN_ENDPOINT_RE.match(endpoint)
            or EVAL_SUITE_FROM_BODY_ENDPOINT_RE.match(endpoint)
        ):
            headers["Content-Type"] = "application/json"
            return await self._eval_suite_run(client, url, headers, payload if payload else None, timeout_seconds)
        else:
            headers["Content-Type"] = "application/json"
            return await self._simple_request(client, method, url, headers, payload if payload else None)

    async def _simple_request(
        self,
        client: Any,
        method: str,
        url: str,
        headers: Dict[str, str],
        payload: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Non-streaming request/response."""
        kwargs: Dict[str, Any] = {"headers": headers}
        if payload is not None:
            kwargs["json"] = payload

        resp = await client.request(method, url, **kwargs)

        status = "success" if 200 <= resp.status_code < 300 else "failed"
        error = _http_failure(resp) if status == "failed" else None
        return {
            "status": status,
            "status_code": resp.status_code,
            "error": error,
            "run_id": None,
            "session_id": None,
            "input": None,
            "output": None,
            "requirements": None,
        }

    async def _eval_suite_run(
        self,
        client: Any,
        url: str,
        headers: Dict[str, str],
        payload: Optional[Dict[str, Any]],
        timeout_seconds: int,
    ) -> Dict[str, Any]:
        """Start an eval suite run in the background and poll it until it finishes."""
        # httpx replaces the URL's query with params, so the endpoint's own query is carried in them.
        query = dict(parse_qsl(urlsplit(url).query))
        kwargs: Dict[str, Any] = {"headers": headers, "params": {**query, "background": "true"}}
        if payload is not None:
            kwargs["json"] = payload

        resp = await client.request("POST", url, **kwargs)

        if resp.status_code >= 400:
            return {
                "status": "failed",
                "status_code": resp.status_code,
                "error": resp.text,
                "run_id": None,
                "session_id": None,
                "input": None,
                "output": None,
                "requirements": None,
            }

        try:
            body = resp.json()
        except (json.JSONDecodeError, ValueError):
            return {
                "status": "failed",
                "status_code": resp.status_code,
                "error": f"Invalid JSON in eval suite run response: {resp.text[:500]}",
                "run_id": None,
                "session_id": None,
                "input": None,
                "output": None,
                "requirements": None,
            }

        run_id = body.get("id")
        if not run_id:
            return {
                "status": "failed",
                "status_code": resp.status_code,
                "error": f"Missing id in eval suite run response: {body}",
                "run_id": None,
                "session_id": None,
                "input": None,
                "output": None,
                "requirements": None,
            }

        active = _active_schedule_run.get()
        if active is not None:
            db, record_id = active
            if asyncio.iscoroutinefunction(db.update_schedule_run):
                await db.update_schedule_run(record_id, run_id=run_id, session_id=None)
            else:
                await asyncio.to_thread(db.update_schedule_run, record_id, run_id=run_id, session_id=None)

        # The run route's db_id and table, so the poll reads the database the run is stored in.
        poll_params = {k: v for k, v in query.items() if k in ("db_id", "table")}
        return await self._poll_eval_suite_run(client, headers, run_id, timeout_seconds, poll_params)

    async def _poll_eval_suite_run(
        self,
        client: Any,
        headers: Dict[str, str],
        run_id: str,
        timeout_seconds: int,
        params: Dict[str, str],
    ) -> Dict[str, Any]:
        """Poll an eval run until its suite is no longer RUNNING."""
        poll_url = f"{self.base_url}/eval-runs/{run_id}"
        deadline = time.monotonic() + timeout_seconds

        while True:
            if time.monotonic() >= deadline:
                return {
                    "status": "failed",
                    "retryable": False,
                    "status_code": None,
                    "error": f"Polling timed out after {timeout_seconds}s for eval run {run_id}",
                    "run_id": run_id,
                    "session_id": None,
                    "input": None,
                    "output": None,
                    "requirements": None,
                }

            # Unlike _poll_run, a retried poll waits poll_interval first, so a dropped request does
            # not spin until the deadline.
            try:
                resp = await client.request("GET", poll_url, headers=headers, params=params)
            except Exception as exc:
                log_warning(f"Poll request failed for eval run {run_id}: {exc}")
                await asyncio.sleep(self.poll_interval)
                continue

            if resp.status_code >= 500:
                # The suite goes on while its row cannot be read.
                log_warning(f"Poll request failed for eval run {run_id}: {_http_failure(resp)}")
                await asyncio.sleep(self.poll_interval)
                continue

            if resp.status_code == 404:
                # The row is stored before the run is accepted, so a missing one was deleted.
                return {
                    "status": "cancelled",
                    "status_code": resp.status_code,
                    "error": f"Eval run {run_id} was deleted before the schedule read its result",
                    "run_id": run_id,
                    "session_id": None,
                    "input": None,
                    "output": None,
                    "requirements": None,
                }

            if resp.status_code >= 400:
                return {
                    "status": "failed",
                    "retryable": False,
                    "status_code": resp.status_code,
                    "error": resp.text,
                    "run_id": run_id,
                    "session_id": None,
                    "input": None,
                    "output": None,
                    "requirements": None,
                }

            try:
                data = resp.json()
            except (json.JSONDecodeError, ValueError) as e:
                log_warning(f"Invalid JSON in poll response for eval run {run_id}: {str(e)}")
                await asyncio.sleep(self.poll_interval)
                continue

            settled = terminal_eval_suite_result(data)
            if settled is not None:
                return {
                    **settled,
                    "status_code": resp.status_code,
                    "run_id": run_id,
                    "session_id": None,
                    "input": None,
                    "output": None,
                    "requirements": None,
                }

            await asyncio.sleep(self.poll_interval)

    async def _background_run(
        self,
        client: Any,
        url: str,
        headers: Dict[str, str],
        payload: Dict[str, str],
        resource_type: str,
        resource_id: str,
        timeout_seconds: int,
    ) -> Dict[str, Any]:
        """Submit a background run and poll until completion."""
        kwargs: Dict[str, Any] = {"headers": headers}
        if payload is not None:
            kwargs["data"] = payload

        resp = await client.request("POST", url, **kwargs)

        if resp.status_code >= 400:
            return {
                "status": "failed",
                "status_code": resp.status_code,
                "error": _http_failure(resp),
                "run_id": None,
                "session_id": None,
                "input": None,
                "output": None,
                "requirements": None,
            }

        try:
            body = resp.json()
        except (json.JSONDecodeError, ValueError):
            return {
                "status": "failed",
                "retryable": False,
                "status_code": resp.status_code,
                "error": f"Invalid JSON in background run response: {resp.text[:500]}",
                "run_id": None,
                "session_id": None,
                "input": None,
                "output": None,
                "requirements": None,
            }

        run_id = body.get("run_id") if isinstance(body, dict) else None
        session_id = body.get("session_id") if isinstance(body, dict) else None

        if not run_id or not session_id:
            return {
                "status": "failed",
                "retryable": False,
                "status_code": resp.status_code,
                "error": f"Missing run_id or session_id in background run response: {body}",
                "run_id": run_id,
                "session_id": session_id,
                "input": None,
                "output": None,
                "requirements": None,
            }

        try:
            active = _active_schedule_run.get()
            if active is not None:
                db, record_id = active
                if asyncio.iscoroutinefunction(db.update_schedule_run):
                    await db.update_schedule_run(record_id, run_id=run_id, session_id=session_id)
                else:
                    await asyncio.to_thread(db.update_schedule_run, record_id, run_id=run_id, session_id=session_id)

            return await self._poll_run(
                client,
                headers,
                resource_type,
                resource_id,
                run_id,
                session_id,
                timeout_seconds,
            )
        except Exception as exc:
            # The server already accepted the run. Preserve its identity if observation fails.
            return {
                "status": "failed",
                "retryable": False,
                "error": str(exc),
                "run_id": run_id,
                "session_id": session_id,
            }

    async def _poll_run(
        self,
        client: Any,
        headers: Dict[str, str],
        resource_type: str,
        resource_id: str,
        run_id: str,
        session_id: str,
        timeout_seconds: int,
    ) -> Dict[str, Any]:
        """Poll a run status endpoint until the run reaches a terminal state."""
        from agno.run.authorization import AUTHORIZATION_HEADER

        poll_url = f"{self.base_url}/{resource_type}/{resource_id}/runs/{run_id}"
        deadline = time.monotonic() + timeout_seconds
        company_routine = bool(json.loads(headers.get(AUTHORIZATION_HEADER, "{}")).get("company_routine"))

        while True:
            if time.monotonic() >= deadline:
                return {
                    "status": "failed",
                    "retryable": False,
                    "status_code": None,
                    "error": f"Polling timed out after {timeout_seconds}s for run {run_id}",
                    "run_id": run_id,
                    "session_id": session_id,
                    "input": None,
                    "output": None,
                    "requirements": None,
                }

            try:
                resp = await client.request(
                    "GET",
                    poll_url,
                    headers=headers,
                    params={"session_id": session_id},
                )
            except Exception as exc:
                log_warning(f"Poll request failed for run {run_id}: {exc}")
                continue

            if resp.status_code == 404:
                continue

            if resp.status_code >= 400:
                return {
                    "status": "failed",
                    "retryable": False,
                    "status_code": resp.status_code,
                    "error": _http_failure(resp),
                    "run_id": run_id,
                    "session_id": session_id,
                    "input": None,
                    "output": None,
                    "requirements": None,
                }

            try:
                data = resp.json()
            except (json.JSONDecodeError, ValueError) as e:
                log_warning(f"Invalid JSON in poll response for run {run_id}: {str(e)}")
                continue

            run_status = data.get("status")
            settled = terminal_run_result(data, company_routine)
            if settled is not None:
                run_input = data.get("input") if isinstance(data.get("input"), dict) else None
                run_requirements = self._extract_requirements(data) if run_status == "PAUSED" else None

                return {
                    **settled,
                    "status_code": resp.status_code,
                    "run_id": run_id,
                    "session_id": session_id,
                    "input": run_input,
                    "requirements": run_requirements,
                }

            await asyncio.sleep(self.poll_interval)

    # ------------------------------------------------------------------
    @staticmethod
    def _extract_output(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Build a structured output dict from RunOutput data."""
        content = data.get("content")
        if content is None:
            return None
        return {
            "content": content,
            "content_type": data.get("content_type"),
        }

    @staticmethod
    def _extract_requirements(data: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
        """Extract HITL requirements from RunOutput data."""
        raw = data.get("requirements")
        if raw and isinstance(raw, list):
            return raw
        return None
