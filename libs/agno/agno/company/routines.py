"""Company schedule payloads and bundled Skills; the scheduler owns execution."""

import asyncio
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, get_args

from agno.company.declarations import Routine, RoutineSkill
from agno.company.execution import (
    _call,
    _ExecutorAuthorization,
    _registered_component,
    _unserved_executor_reason,
    _validate_executor_tools,
)
from agno.company.intake import _object, _reports_findings, intake_report, legacy_read_skip, scans_sources
from agno.company.scheduler import CompanyScheduleExecutor
from agno.db.schemas.scheduler import COMPANY_AUTOMATION_SCHEDULE_ID, RUN_ENDPOINT_RE
from agno.db.schemas.tasks import OPEN_TASK_STATUSES, CancelledProjectError, OpenTaskLimitError
from agno.guardrails.base import BaseGuardrail
from agno.skills import LocalSkills, Skills


def load_routine_skills() -> Skills:
    """Load the packaged Routine skills and templates through the standard loader."""
    return Skills(loaders=[LocalSkills(str(Path(__file__).parent / "skills"))])


@lru_cache(maxsize=1)
def routine_skill_choices() -> Tuple[Tuple[RoutineSkill, str], ...]:
    """The name and description of each skill a Routine can select, in declared order."""
    library = load_routine_skills()
    return tuple((name, library.get_skill(name).description) for name in get_args(RoutineSkill))  # type: ignore[union-attr]


async def aload_routine_skills() -> Skills:
    """Load Routine skills without blocking the event loop."""
    return await asyncio.to_thread(load_routine_skills)


async def _link_created_routine(db: Any, schedule_db: Any, goal_id: str, schedule_id: str) -> Dict[str, Any]:
    from agno.db.schemas.goals import GoalUnavailable

    try:
        return await _call(db, "add_goal_routine", goal_id, schedule_id)
    except GoalUnavailable:
        # Deletion can finish between the initial Goal read and the schedule insert.
        await _call(schedule_db, "delete_schedule", schedule_id)
        raise


def _routine_message(
    goal_id: str, instructions: Optional[str], skills: Sequence[str] = (), template: Optional[str] = None
) -> str:
    # Run metadata is not automatically visible in the model's messages.
    import json

    names = list(skills)
    if template and instructions is None:
        names.append(template)
    sections = ["Operate only on Goal " + json.dumps(goal_id) + "."]
    if names:
        library = load_routine_skills()
        for name in names:
            skill = library.get_skill(name)
            if skill is None:
                raise ValueError(f"Routine skill {name!r} is unavailable")
            sections.append(skill.instructions)
    if instructions is not None:
        if not instructions.strip():
            raise ValueError("Routine instructions must be nonempty")
        sections.append(instructions)
    if len(sections) == 1:
        raise ValueError("Routine instructions are required")
    return "\n\n".join(sections)


def _recovered_status_conflict(tool: Dict[str, Any], later_tools: List[Dict[str, Any]]) -> bool:
    """Only a later confirmed write to the same Goal can recover a status conflict."""
    import json
    import re

    # Persisted tool errors carry text, not the original VersionConflictError.
    # Recognize only the filesystem's conflict messages; permission errors stay fatal.
    result = tool.get("result")
    if not isinstance(result, str) or not (
        re.fullmatch(r"version conflict on status\.md: expected \d+, actual (?:\d+|None)", result)
        or result == "file already exists: status.md"
    ):
        return False
    goal_id = (tool.get("tool_args") or {}).get("goal_id")
    if not goal_id:
        return False
    for later in later_tools:
        args = later.get("tool_args") or {}
        if (
            later.get("tool_name") != "update_goal_status"
            or later.get("tool_call_error")
            or args.get("goal_id") != goal_id
            or not isinstance(args.get("expected_version"), int)
        ):
            continue
        try:
            metadata = json.loads(later.get("result") or "")
        except (ValueError, TypeError):
            continue
        if (
            isinstance(metadata, dict)
            and metadata.get("path") == "status.md"
            and metadata.get("version") == args["expected_version"] + 1
        ):
            return True
    return False


def _proposal(tool: Any) -> Any:
    """What an intake call proposed: its arguments without the evidence hashes and the ones left empty."""
    arguments = tool.get("tool_args") or {}
    return {key: value for key, value in arguments.items() if key != "evidence_hashes" and value is not None}


def _recovered_proposal(tool: Any, later_tools: Any) -> bool:
    """A corrected hash or a separate saved Task for every rejected Slack thread settles the refusal."""
    from agno.company.slack_source import _ONE_THREAD_PER_TASK

    if tool.get("result") == _ONE_THREAD_PER_TASK:
        args = tool.get("tool_args") or {}
        remaining = set(args.get("evidence_links") or [])
        if len(remaining) < 2 or not args.get("source_id"):
            return False
        for later in later_tools:
            if later.get("tool_name") != "intake_goal_source" or later.get("tool_call_error"):
                continue
            retry = later.get("tool_args") or {}
            links = retry.get("evidence_links") or []
            if retry.get("source_id") != args["source_id"] or len(links) != 1:
                continue
            if _object(later.get("result")).get("id"):
                remaining.discard(links[0])
        return not remaining

    # A hash retry must leave the rest of the proposal unchanged.
    if tool.get("result") != "Proposal evidence changed; read the Source again before proposing work":
        return False
    return any(
        later.get("tool_name") == "intake_goal_source"
        and not later.get("tool_call_error")
        and _proposal(later) == _proposal(tool)
        for later in later_tools
    )


def _recovered_finding(tool: Any, later_tools: Any) -> bool:
    from agno.company.findings import _INCOMPLETE_EVIDENCE

    if tool.get("result") != _INCOMPLETE_EVIDENCE:
        return False
    key = (tool.get("tool_args") or {}).get("key")
    if not isinstance(key, str):
        return False
    key = key.strip()
    for later in later_tools:
        if later.get("tool_name") == "report_finding" and not later.get("tool_call_error"):
            report = _object(later.get("result"))
            # A duplicate also confirms the Finding exists. Hitting the run limit does not.
            if report.get("id") and report.get("key") == key:
                return True
    return False


def _operation_failure(output: Any, *, intake: bool = False, reporting: bool = False) -> Optional[str]:
    """Read structured execution results, never infer success from model prose."""
    if hasattr(output, "to_dict"):
        output = output.to_dict()
    if isinstance(output, list):
        for child in output:
            error = _operation_failure(child, intake=intake, reporting=reporting)
            if error:
                return error
    elif isinstance(output, dict):
        tools = output.get("tools") or []
        for index, tool in enumerate(tools):
            if intake and legacy_read_skip(tool):
                continue
            if tool.get("tool_call_error") and (
                ((intake or reporting) and tool.get("tool_name") == "list_goal_sources")
                or (intake and tool.get("tool_name") == "propose_company_project")
            ):
                return tool["tool_name"] + " failed: " + str(tool.get("result") or "Company operation failed")
            if tool.get("tool_call_error") and tool.get("tool_name") in {
                "create_company_goal",
                "create_goal_routine",
                "add_goal_source",
                "read_goal_source",
                "intake_goal_source",
                "report_finding",
                "list_goal_findings",
                "acknowledge_goal_findings",
                "propose_company_task",
                "update_goal_status",
                "write_company_file",
                "summarize_company_goal",
                "refresh_company_goal",
            }:
                if tool["tool_name"] == "update_goal_status" and _recovered_status_conflict(tool, tools[index + 1 :]):
                    continue
                if tool["tool_name"] == "intake_goal_source" and _recovered_proposal(tool, tools[index + 1 :]):
                    continue
                if tool["tool_name"] == "report_finding" and _recovered_finding(tool, tools[index + 1 :]):
                    continue
                return str(tool["tool_name"]) + " failed: " + str(tool.get("result") or "Company operation failed")
            if tool.get("tool_name") in {"run_agent", "run_team", "run_workflow"}:
                # Studio dispatch returns a structured child result rather than
                # adding it to native Team member_responses.
                import json

                result = tool.get("result")
                if isinstance(result, str):
                    try:
                        result = json.loads(result)
                    except (ValueError, TypeError):
                        result = None
                if tool.get("tool_call_error") or (
                    isinstance(result, dict)
                    and (
                        result.get("error") or str(result.get("status", "")).upper() in {"ERROR", "FAILED", "CANCELLED"}
                    )
                ):
                    return str(tool["tool_name"]) + " failed: " + str(result or "Routine delegation failed")
        # A call past the run's tool call limit is answered with an error and never run, and the run
        # still completes. A Routine that was cut off did not finish its work.
        skipped = [
            str(message.get("tool_name"))
            for message in output.get("messages") or []
            if message.get("role") == "tool"
            and message.get("tool_call_error")
            and not message.get("from_history")
            and str(message.get("content") or "").startswith("Tool call limit reached.")
        ]
        if skipped:
            return (
                f"Routine incomplete: it stopped at its limit of {len(tools)} tool calls before it finished. "
                f"Not run: {', '.join(dict.fromkeys(skipped))}. What it did before the limit is saved."
            )
        if output.get("success") is False:
            return str(output.get("error") or "Routine step failed")
        for key in ("member_responses", "step_results", "steps", "step_executor_runs"):
            error = _operation_failure(output.get(key), intake=intake, reporting=reporting)
            if error:
                return error
        # Native delegation can return a failed child as a successful tool call.
        # Its structured terminal status remains authoritative even without tools.
        status = str(output.get("status", "")).upper()
        if status in {"ERROR", "FAILED", "CANCELLED"}:
            return str(output.get("error") or output.get("content") or "Routine execution failed with status " + status)
    return None


def _routine_result(output, *, child_run=False):
    if hasattr(output, "to_dict"):
        output = output.to_dict()
    # A Team member or Workflow step can list Sources for another component to read.
    # Its guardrail checks refusals. The enclosing run checks coverage.
    metadata = (output.get("metadata") or {}) if isinstance(output, dict) else {}
    scanning = scans_sources(metadata)
    if child_run and scanning:
        return _operation_failure(output, intake=True), None
    report = intake_report(output) if isinstance(output, dict) else None
    error = _operation_failure(output, intake=scanning, reporting=_reports_findings(metadata))
    if scanning and report is not None:
        if error:
            report["outcome"] = "failed"
            if error != report["content"]:
                report["content"] = error + "\n\n" + report["content"]
        if report["outcome"] == "failed":
            # Why it failed, in one paragraph; the report with the whole picture stays the run's output.
            error = error or report["content"].split("\n\n", 1)[0]
        elif metadata.get("template") != "intake":
            # Only the Intake template replaces the executor's answer with its formatted report.
            del report["content"]
    return error, report


def _routine_failure(output: Any) -> Optional[str]:
    return _routine_result(output)[0]


class _RoutineResultGuardrail(BaseGuardrail):
    """Use the runtime's blocking output-check path for failed Company operations."""

    def check(self, run_input: Any = None, run_output: Any = None, run_context: Any = None) -> None:
        from agno.exceptions import OutputCheckError
        from agno.run.authorization import current_authorization

        if isinstance(current_authorization(), _RoutineAuthorization):
            error, report = _routine_result(
                run_output,
                child_run=bool(getattr(run_context, "workflow_id", None) or getattr(run_output, "parent_run_id", None)),
            )
            # The run keeps the whole report as its answer; the schedule run's error is the one-line why.
            has_report = bool(report) and "content" in report
            if has_report:
                run_output.content = report["content"]
            if error:
                if not has_report:
                    run_output.content = error
                raise OutputCheckError(error)

    async def async_check(self, run_input: Any = None, run_output: Any = None, run_context: Any = None) -> None:
        self.check(run_input, run_output, run_context)


def _reporting_routine(run_context: Any = None) -> Optional["_RoutineAuthorization"]:
    from agno.run.authorization import current_authorization

    authority = current_authorization() or getattr(run_context, "authorization", None)
    return authority if isinstance(authority, _RoutineAuthorization) and authority.finding_run_id else None


def _findings_only_config(metadata: Dict[str, Any]) -> bool:
    """Use the same rule when choosing the default policy and the tools available at run time."""
    skills = metadata.get("skills") or []
    # Custom instructions replace the template in the Routine message.
    uses_template = metadata.get("template") and not metadata.get("instructions")
    return "report-finding" in skills and "propose-task" not in skills and not uses_template


def _findings_only(run_context: Any = None) -> bool:
    routine = _reporting_routine(run_context)
    return routine is not None and routine.findings_only


def _run_kind(run_context: Any = None) -> Optional[str]:
    """ "routine" for a Routine run, "task" for a run that executes an accepted Task, None for every other run."""
    from agno.run.authorization import current_authorization

    authority = current_authorization() or getattr(run_context, "authorization", None)
    if isinstance(authority, _RoutineAuthorization):
        return "routine"
    if isinstance(authority, _ExecutorAuthorization) and authority.task_id:
        return "task"
    return None


class _RoutineBoundary(BaseGuardrail):
    """Keep unattended Company runs on Mini Agent, and every other run off it.

    A Routine runs on untrusted Sources with proposal-only authority. With routine=True the component
    accepts only Routine runs and runs that execute an accepted Task. With routine=False it refuses
    Routine runs.
    """

    def __init__(self, routine: bool):
        self.routine = routine

    def check(self, run_input: Any = None) -> None:
        from agno.exceptions import InputCheckError

        kind = _run_kind()
        if self.routine and kind is None:
            raise InputCheckError("Mini Agent runs Company Routines and Tasks only")
        if not self.routine and kind == "routine":
            raise InputCheckError("Company Routines run on Mini Agent")

    async def async_check(self, run_input: Any = None) -> None:
        self.check(run_input)


def _failed_routines(db: Any, goals: Any) -> int:
    from agno.scheduler import ScheduleManager

    schedules = ScheduleManager(db)
    failed = 0
    for goal in goals:
        for routine_id in (goal.get("metadata") or {}).get("routine_ids", []):
            schedule = schedules.get(routine_id)
            # Archived Routines are hidden from counts.
            if (
                schedule is None
                or schedule.managed_by != "company"
                or (schedule.payload or {}).get("metadata", {}).get("deleted_at") is not None
            ):
                continue
            runs = schedules.get_runs(routine_id, limit=1)
            failed += bool(runs and runs[0].status == "failed")
    return failed


async def _afailed_routines(db: Any, goals: Any) -> int:
    from agno.scheduler import ScheduleManager

    schedules = ScheduleManager(db)
    failed = 0
    for goal in goals:
        for routine_id in (goal.get("metadata") or {}).get("routine_ids", []):
            schedule = await schedules.aget(routine_id)
            # Archived Routines are hidden from counts.
            if (
                schedule is None
                or schedule.managed_by != "company"
                or (schedule.payload or {}).get("metadata", {}).get("deleted_at") is not None
            ):
                continue
            runs = await schedules.aget_runs(routine_id, limit=1)
            failed += bool(runs and runs[0].status == "failed")
    return failed


def _routine_executor_endpoint(executor_type: str, executor_id: str, registry: Any, *, agent_os: Any = None) -> str:
    from agno.registry._reserved import MINI_AGENT_ID, RESERVED_MANAGER_IDS

    if executor_id == MINI_AGENT_ID:
        if executor_type != "agent":
            raise ValueError("Mini Agent Routine executor_type must be 'agent'")
        component = getattr(agent_os, "_mini_agent", None)
        if component is None:
            reason = getattr(agent_os, "_mini_agent_unavailable_reason", None)
            raise ValueError(reason or "Mini Agent unavailable: configure Goals on the owning AgentOS")
    elif executor_id in RESERVED_MANAGER_IDS:
        # Super Agent and Platform Builder can edit the platform; Routines run unattended on untrusted Sources.
        raise ValueError(
            f"Among framework agents, only Mini Agent runs Routines: name agent '{MINI_AGENT_ID}' or leave the executor out"
        )
    else:
        component = _registered_component(registry, executor_type, executor_id)
        if component is None:
            raise ValueError("Routine executor is missing from the registry")
        reason = _unserved_executor_reason(agent_os, executor_type, executor_id)
        if reason:
            raise ValueError(reason)
    _validate_executor_tools(component)
    endpoint = f"/{executor_type}s/{executor_id}/runs"
    if RUN_ENDPOINT_RE.fullmatch(endpoint) is None:
        raise ValueError("Invalid Routine executor id")
    return endpoint


def _schedule_fields(
    goal_id: str, routine: Routine, registry: Any, *, agent_os: Any = None, trusted: bool = False
) -> Dict[str, Any]:
    endpoint = _routine_executor_endpoint(routine.executor_type, routine.executor_id, registry, agent_os=agent_os)
    fields: Dict[str, Any] = dict(
        name=goal_id + "." + routine.name,
        cron_expr=routine.cron or "",
        endpoint=endpoint,
        timezone=routine.timezone,
        payload={
            "message": _routine_message(goal_id, routine.instructions, routine.skills, routine.template),
            "metadata": {
                "goal_id": goal_id,
                "template": routine.template,
                **({"skills": routine.skills, "instructions": routine.instructions or ""} if routine.skills else {}),
                "auto_accept": False,
                "routine_origin": "deployment" if trusted else "caller",
            },
        },
    )

    if routine.service_account:
        fields["payload"]["metadata"]["service_account"] = routine.service_account

    # Reuse scheduler validation for the composed identity on every creation path.
    from agno.os.routers.schedules.schema import ScheduleCreate

    ScheduleCreate.model_validate(fields)
    return fields


# The grant of a policy declared in code or YAML. Only the startup declaration path writes it.
_DECLARED = {"declared": True}


def _executor_kind(registry: Any, executor_id: str) -> str:
    """The kind of the one registered component with this id. A policy names executors by id only.

    Studio components cannot share an id across kinds. Code-defined ones can, and such an id is
    refused here: the kind is never guessed.
    """
    from agno.registry._reserved import MINI_AGENT_ID

    if executor_id == MINI_AGENT_ID:
        return "agent"
    kinds = []
    for kind in ("agent", "team", "workflow"):
        try:
            if _registered_component(registry, kind, executor_id) is not None:
                kinds.append(kind)
        except ValueError:
            continue
    if len(kinds) > 1:
        raise ValueError(f"Executor ID '{executor_id}' is shared by {' and '.join(kinds)}. Give each its own ID")
    if not kinds:
        raise ValueError(f"Executor '{executor_id}' is not a registered agent, team or workflow")
    return kinds[0]


def _require_sent_executor_type(registry: Any, policy: Any) -> None:
    """Refuse a policy sent with an executor_type that is not the kind of its default executor."""
    sent = policy._sent_executor_type
    if sent is None:
        return
    if sent not in ("agent", "team", "workflow"):
        raise ValueError("executor_type is agent, team or workflow")
    kind = _executor_kind(registry, policy.default_executor)
    if kind != sent:
        raise ValueError(f"executor_type '{sent}' does not match {kind} '{policy.default_executor}'")


def _may_suggest(registry: Any, policy: Any, suggested: Any) -> bool:
    """Whether a proposal may name this executor: any, unless the policy lists executors."""
    from agno.registry._reserved import MINI_AGENT_ID

    if policy.executors is None:
        return True
    try:
        return (
            suggested[1] in {*policy.executors, MINI_AGENT_ID}
            and _executor_kind(registry, suggested[1]) == suggested[0]
        )
    except ValueError:
        return False


def _policy_executors(registry: Any, policy: Any, *, agent_os: Any = None) -> List[str]:
    """The run endpoints of a policy's default and listed executors, after the executor checks."""
    endpoints = []
    for executor_id in dict.fromkeys([policy.default_executor, *(policy.executors or [])]):
        kind = _executor_kind(registry, executor_id)
        _automatic_executor(registry, kind, executor_id, agent_os=agent_os)
        endpoints.append(f"/{kind}s/{executor_id}/runs")
    return endpoints


def _declared_schedule_fields(
    goal_id: str, routine: Routine, registry: Any, *, agent_os: Any = None, trusted: bool = False
) -> Dict[str, Any]:
    """Schedule fields for a declared Routine.

    Only the deployment's own declarations (trusted=True) may carry auto_accept. A Routine declared
    through a request or a chat tool needs the Routine API's authorization for it.
    """
    if routine.service_account and not trusted:
        raise ValueError("Select a Routine service account in deployment configuration or through the Routine API")
    if routine.auto_accept and not trusted:
        raise ValueError("Authorize automatic acceptance through the Routine API")
    fields = _schedule_fields(goal_id, routine, registry, agent_os=agent_os, trusted=trusted)
    if routine.auto_accept:
        policy = routine.auto_accept
        _require_sent_executor_type(registry, policy)
        _policy_executors(registry, policy, agent_os=agent_os)
        if agent_os is not None and any(name not in _acceptance_checks(agent_os) for name in policy.required_checks):
            raise ValueError("Unknown automatic acceptance check")
        fields["payload"]["metadata"]["auto_accept"] = policy.model_dump()
    return fields


class _RoutineAuthorization(_ExecutorAuthorization):
    """Routine authority permits proposals, never acceptance or schedule edits."""

    def __init__(self, original: Any, routine_id: Optional[str] = None, goal_id: Optional[str] = None):
        super().__init__(original)
        self.routine_id = routine_id
        self.service_account_name: Optional[str] = None
        self.finding_run_id: Optional[str] = None
        self.findings_only = False
        self.goal_id = goal_id

    def snapshot(self) -> Dict[str, Any]:
        return {
            **super().snapshot(),
            "company_routine": True,
            **({"company_finding_run_id": self.finding_run_id} if self.finding_run_id else {}),
            **({"company_findings_only": True} if self.findings_only else {}),
            **({"routine_service_account": self.service_account_name} if self.service_account_name else {}),
            "company_routine_unscoped": self.original is None,
            "company_routine_id": self.routine_id,
            "company_goal_id": self.goal_id,
        }


async def _authorize_auto_accept(request, policy, agent_os=None):
    import time

    from fastapi import HTTPException

    from agno.company.declarations import AutoAccept
    from agno.company.execution import _ExecutorAuthorization
    from agno.os.routers.run_permissions import _require_endpoint_permission
    from agno.run.authorization import current_authorization

    authority = current_authorization()
    if (
        isinstance(authority, _ExecutorAuthorization)
        or (authority is not None and authority.service_account)
        or getattr(request.state, "is_internal_service", False)
    ):
        raise HTTPException(403, "Only a human may authorize automatic acceptance")
    if authority is not None:
        try:
            await authority.arequire("schedules", "write")
            if policy:
                await authority.arequire("tasks", "write")
                await authority.arequire("wiki", "read")
        except PermissionError as exc:
            raise HTTPException(403, str(exc))
    if policy:
        try:
            parsed = AutoAccept.model_validate(policy)
            if parsed.limits is not None and parsed.limits.expires_at <= int(time.time()):
                raise ValueError("Automatic acceptance expiry must be in the future")
            endpoints = _policy_executors(getattr(agent_os, "registry", None), parsed, agent_os=agent_os)
            if agent_os is not None:
                if any(name not in _acceptance_checks(agent_os) for name in parsed.required_checks):
                    raise ValueError("Unknown automatic acceptance check")
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        if (parsed.complete_projects or parsed.approve_projects) and authority is not None:
            try:
                await authority.arequire("projects", "write")
            except PermissionError as exc:
                raise HTTPException(403, str(exc))
        # The author must be allowed to run the default executor and each listed one themselves.
        for endpoint in endpoints:
            await _require_endpoint_permission(request, endpoint, "POST", action="accept")


def _only_turns_auto_accept_off(stored, payload):
    """Whether a Routine payload differs from the stored one only by having no auto_accept policy."""

    def rest(value):
        value = {key: item for key, item in (value or {}).items() if key != "_agno_company_acceptance"}
        metadata = value.get("metadata") or {}
        return {
            **value,
            "metadata": {
                key: item
                for key, item in metadata.items()
                if key not in {"auto_accept", "approved_source_destinations"}
            },
        }

    return not ((payload or {}).get("metadata") or {}).get("auto_accept") and rest(stored) == rest(payload)


async def _stamp_auto_accept(request, payload, agent_os=None, stored=None):
    """Give a Routine payload the grant its auto_accept policy runs under.

    stored is the Routine's payload before this edit. A payload that carries the stored declared
    marker and the stored policy comes from an edit that does not set auto_accept. Where
    authorization is on, that policy has no person behind it, and it stays that way.
    """
    from agno.run.authorization import AUTHORIZATION_KEY, authorization_snapshot

    payload = dict(payload or {})
    metadata = dict(payload.get("metadata") or {})
    carried = payload.pop("_agno_company_acceptance", None)
    policy = metadata.get("auto_accept")
    if policy:
        stored = stored or {}
        if (
            getattr(agent_os, "authorization", None)
            and carried == _DECLARED
            and stored.get("_agno_company_acceptance") == _DECLARED
            and policy == (stored.get("metadata") or {}).get("auto_accept")
        ):
            payload["_agno_company_acceptance"] = dict(_DECLARED)
        else:
            await _authorize_auto_accept(request, policy, agent_os)
            # Even in an unauthenticated local deployment this grant is generated
            # here, never copied from a supplied payload. Executor snapshots cannot
            # pass the human boundary above.
            payload["_agno_company_acceptance"] = {
                AUTHORIZATION_KEY: authorization_snapshot(),
                "user_id": getattr(request.state, "user_id", None),
            }
    payload["metadata"] = metadata
    return payload


def _person_request(app: Any, authority: Any, user_id: Any, method: str, path: str) -> Any:
    """An API request from a person in chat, as the API's middleware would describe it."""
    from starlette.requests import Request

    from agno.os.utils import resolve_ws_deployment_scope_config

    _, user_isolation = resolve_ws_deployment_scope_config(app)
    context = authority.context if authority is not None else None
    state = {
        "user_id": user_id,
        "authenticated": authority is not None,
        "authorization_enabled": authority is not None,
        "scopes": list(context.scopes or []) if context is not None else [],
        "roles": context.roles if context is not None else None,
        "claims": dict(context.claims or {}) if context is not None else {},
        "admin_scope": context.admin_scope if context is not None else None,
        "user_isolation_enabled": user_isolation,
        "is_internal_service": False,
    }
    return Request(
        {"type": "http", "method": method, "path": path, "headers": [], "query_string": b"", "app": app, "state": state}
    )


def _person_routine_request(agent_os: Any, authority: Any, user_id: Any, method: str, routine_id: str) -> Any:
    """A Routine API request from a person in chat, as the API's middleware would describe it."""
    app = getattr(agent_os, "_company_app", None)
    if app is None or getattr(agent_os, "_routine_api_update", None) is None:
        raise LookupError("The Routine API is not running here. Change the Routine from AgentOS.")
    return _person_request(app, authority, user_id, method, f"/company/routines/{routine_id}")


async def _set_auto_accept_as(agent_os: Any, authority: Any, user_id: Any, routine_id: str, auto_accept: Any) -> Any:
    """Change a Routine's auto_accept through the Routine API's own PATCH handler, as a person in chat.

    The caller has already established that a person is asking. The handler authorizes the policy
    under that person's permissions and stamps their grant, as it does for an HTTP request.
    """
    from dataclasses import replace

    from agno.os.routers.company.heartbeat import RoutineUpdate
    from agno.run.authorization import authorization_scope

    request = _person_routine_request(agent_os, authority, user_id, "PATCH", routine_id)
    if authority is not None:
        # The route's own scope, checked by the API before its handler runs.
        await authority.arequire("routines", "write")
    saved = replace(authority, enforce_tools=False) if authority is not None else None
    with authorization_scope(lambda: saved):
        return await agent_os._routine_api_update(routine_id, RoutineUpdate(auto_accept=auto_accept), request)


_FINDINGS_ONLY_NOTE = "Auto-accept is off. This Routine only reports Findings and cannot propose Tasks."


def _auto_accept_note(policy: Any, reason: Optional[str], turn_off: str, turn_on: str) -> str:
    """What a person is told about a new Routine's auto-accept: on with its limits, or off and why."""
    if policy:
        bound = (
            f"at most {policy.max_open} open at once"
            if policy.limits is None
            else f"at most {policy.limits.max_acceptances} in all"
        )
        return (
            f"Auto-accept is on: this Routine's proposals are accepted and run with no person, on "
            f"{policy.default_executor} unless a proposal names another executor, {bound}, and finished "
            f"work waits In review. Proposals with no Project wait for a person. {turn_off}"
        )
    why = f": {reason.rstrip('.')}" if reason else ""
    return f"Auto-accept is off{why}. This Routine's proposals wait for a person. {turn_on}"


def _stored_policy(raw):
    """A stored policy, and whether it was saved before this form (it names executor_type and executor_id).

    Such a policy allows that one executor and uses it by default. It keeps the rest of what it was
    saved under: it approves no Project, and its lifetime count and expiry are its only limits.
    """
    from agno.company.declarations import AutoAccept

    return AutoAccept.model_validate(raw), "executor_type" in raw and "default_executor" not in raw


def _policy_fingerprint(schedule):
    import hashlib
    import json

    policy = ((schedule.get("payload") or {}).get("metadata") or {}).get("auto_accept")
    content: Any = False
    if policy:
        parsed, legacy = _stored_policy(policy)
        content = parsed.model_dump()
        scope = content.get("work_scope")
        if scope is not None:
            # Acceptance receipts on Tasks store this fingerprint. The Goal ids are hashed under
            # "product_ids", the key those receipts were computed with.
            content["work_scope"] = {"product_ids": scope["goal_ids"], "project_ids": scope["project_ids"]}
        if legacy:
            # The version it was saved with, so its budget does not change.
            kept = ("source_ids", "work_scope", "required_checks", "limits", "complete_projects")
            saved = {"executor_type": policy["executor_type"], "executor_id": policy["executor_id"]}
            content = {**saved, **{key: content[key] for key in kept}}
        if not content["complete_projects"]:
            content.pop("complete_projects")
    return hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


_OPEN_STATUSES = OPEN_TASK_STATUSES


def _open_tasks(tasks, routine_id):
    """How many of a Routine's Tasks are accepted and not yet Done or Cancelled.

    A Task whose run failed waits in review, so it counts until a person completes it, returns it to
    Backlog or cancels it. A retry keeps it open.
    """
    return sum(1 for task in tasks if task.get("routine_id") == routine_id and task["status"] in _OPEN_STATUSES)


async def _check_automatic_policy(schedule_db, task):
    receipts = [
        entry["auto_accept"]
        for entry in task.get("transitions", [])
        if entry.get("target") == "ready" and entry.get("auto_accept")
    ]
    # Only the most recent acceptance owns this attempt. A later human
    # acceptance supersedes a Routine's old receipt.
    acceptances = [entry for entry in task.get("transitions", []) if entry.get("target") == "ready"]
    if not receipts or not acceptances[-1].get("auto_accept"):
        return
    receipt = acceptances[-1]["auto_accept"]
    schedule = await _call(schedule_db, "get_schedule", receipt["routine_id"]) if schedule_db else None
    if (
        schedule is None
        or not schedule["enabled"]
        or schedule.get("managed_by") != "company"
        or ((schedule.get("payload") or {}).get("metadata") or {}).get("goal_id") != task["goal_id"]
        or _policy_fingerprint(schedule) != receipt["policy"]
        # A declared policy that a person has since replaced no longer runs as the deployment.
        or (receipt.get("declared") and schedule["payload"].get("_agno_company_acceptance") != _DECLARED)
    ):
        raise ValueError("Routine automatic acceptance was changed or revoked")
    import time

    policy, _ = _stored_policy(schedule["payload"]["metadata"]["auto_accept"])
    if policy.limits is not None and int(time.time()) >= policy.limits.expires_at:
        raise ValueError("Routine automatic acceptance expired")


async def _manager_call(manager, method, *args, **kwargs):
    import inspect

    fn = getattr(manager, method)
    return (
        await fn(*args, **kwargs) if inspect.iscoroutinefunction(fn) else await asyncio.to_thread(fn, *args, **kwargs)
    )


async def _project_active(task, manager):
    project = await _manager_call(manager, "get_project", task["project_id"]) if task.get("project_id") else None
    return bool(project and project["goal_id"] == task["goal_id"] and project["status"] == "active")


def _evidence_for_check(task):
    evidence = task.get("evidence") or []
    verified = (task.get("metadata") or {}).get("revalidated_hashes") or {}
    if not verified:
        return evidence
    return [
        {**item, "content_hash": verified[item["content_hash"]]}
        if isinstance(item, dict) and isinstance(item.get("content_hash"), str) and item["content_hash"] in verified
        else item
        for item in evidence
    ]


async def _has_source_evidence(task, manager):
    evidence = _evidence_for_check(task)
    if not evidence:
        return False
    for item in evidence:
        _check_automation_deadline()
        if not isinstance(item, dict) or not all(
            item.get(key) for key in ("source_id", "content_hash", "link", "run_id")
        ):
            return False
        source = await _manager_call(manager, "get_source", item["source_id"])
        if not source or source["goal_id"] != task["goal_id"]:
            return False
        _check_automation_deadline()
        # The check is against the Source as it is now, not as the proposing run fetched it.
        current = await _manager_call(
            manager, "read_source", item["source_id"], item["run_id"], links=[item["link"]], fresh=True
        )
        _check_automation_deadline()
        if not any(row["content_hash"] == item["content_hash"] and row["link"] == item["link"] for row in current):
            return False
    return True


# Sources that hold what anyone can write, an issue or a message in a channel, as a refusal names them.
_OPEN_SOURCES = {"github": "a GitHub repository", "slack": "a Slack channel"}


def _destination_revision(source):
    return ((source.get("config") or {}).get("metadata") or {}).get("destination_revision")


async def _approve_source_destinations(db, metadata):
    """Record retargeted Sources when the policy is explicitly granted. Older grants cover the original destinations."""
    metadata.pop("approved_source_destinations", None)
    policy = metadata.get("auto_accept") or {}
    approved = {}
    for source_id in set(policy.get("source_ids") or []):
        source = await _call(db, "get_source", source_id, include_deleted=True)
        if source and source["goal_id"] == metadata["goal_id"] and (revision := _destination_revision(source)):
            approved[source_id] = revision
    if approved:
        metadata["approved_source_destinations"] = approved


async def _open_source_hold(task, manager, metadata):
    """Why a Task waits for a person under the Routine's Source policy, or None."""
    named = metadata["auto_accept"].get("source_ids")
    approved = metadata.get("approved_source_destinations") or {}
    for item in (task.get("evidence") or []) if named is None else []:
        source_id = item.get("source_id") if isinstance(item, dict) else None
        # A Source that was deleted since still decides what its proposals wait for.
        source = await _manager_call(manager, "get_source", source_id, include_deleted=True) if source_id else None
        if source and source["type"] in _OPEN_SOURCES:
            return (
                f"A proposal from {_OPEN_SOURCES[source['type']]} waits for a person to accept it. "
                "A policy accepts with no person only from the Sources its source_ids names"
            )
    page = 1
    while task.get("goal_id"):
        rows, total = await _manager_call(manager, "list_sources", goal_id=task["goal_id"], limit=100, page=page)
        for source in rows:
            if source["type"] not in _OPEN_SOURCES:
                continue
            if source["id"] not in (named or []):
                # A Routine acts on what it reads, so an issue can shape a Task that cites another Source.
                return (
                    f"This Task's Goal reads {_OPEN_SOURCES[source['type']]} that the policy does not name, so its "
                    "proposals wait for a person. A policy accepts with no person only when its source_ids names "
                    "every such Source of the Goal"
                )
            if _destination_revision(source) != approved.get(source["id"]):
                return (
                    f"Source {source['id']} now reads {source['reference']}. "
                    "Review the Source and save this Routine's auto-accept policy again."
                )
        if not rows or page * 100 >= total:
            break
        page += 1
    return None


async def _executor_registered(task, manager):
    from agno.company.execution import _executor

    _executor(manager.registry, task.get("executor_type"), task.get("executor_id"), accepting=True)
    return True


def _automatic_executor(registry, executor_type, executor_id, *, agent_os=None):
    from agno.company.execution import _executor

    component = _executor(registry, executor_type, executor_id, agent_os=agent_os)
    if getattr(component, "db", None) is None:
        raise ValueError("Automatic Task executor requires a database for durable runs")
    return component


def _acceptance_checks(agent_os):
    checks = {
        "project_active": _project_active,
        "has_source_evidence": _has_source_evidence,
        "executor_registered": _executor_registered,
    }
    custom = agent_os.company.acceptance_checks
    if set(checks).intersection(custom):
        raise ValueError("Application acceptance checks cannot replace built-in checks")
    return {**checks, **custom}


_AUTOMATION_SCHEDULE_ID = COMPANY_AUTOMATION_SCHEDULE_ID
_AUTOMATION_CRON = "0 * * * *"
_AUTOMATION_TICK_SECONDS = 240
_automation_deadline: ContextVar[Optional[float]] = ContextVar("company_tick_deadline", default=None)


def _check_automation_deadline():
    import time

    deadline = _automation_deadline.get()
    if deadline is not None and time.time() >= deadline:
        raise TimeoutError("Company automation tick exhausted its claim budget")


async def _ensure_automation_schedule(db, *, enabled=True, cron_expr=_AUTOMATION_CRON, preserve_cron=False):
    """Reconcile the runtime-owned schedule with the deployment configuration."""
    import time

    from agno.db.schemas.scheduler import Schedule
    from agno.db.utils import is_unique_violation
    from agno.scheduler.cron import is_on_demand, next_run_for, validate_cron_expr

    if is_on_demand(cron_expr) or not validate_cron_expr(cron_expr):
        raise ValueError(f"Invalid cron expression: {cron_expr}")
    existing = await _call(db, "get_schedule", _AUTOMATION_SCHEDULE_ID)
    if existing is None:
        if not enabled:
            return None
        row = Schedule(
            id=_AUTOMATION_SCHEDULE_ID,
            name="Company automation",
            cron=cron_expr,
            endpoint="/company/attention",
            method="GET",
            managed_by="company",
            next_run_at=int(time.time()),
            created_at=int(time.time()),
        ).to_dict()
        try:
            await _call(db, "create_schedule", row)
        except Exception as exc:
            if not is_unique_violation(exc):
                raise
        existing = await _call(db, "get_schedule", _AUTOMATION_SCHEDULE_ID)
    if (
        existing is None
        or existing.get("managed_by") != "company"
        or existing["endpoint"] != "/company/attention"
        or existing["method"] != "GET"
    ):
        raise ValueError("Company automation schedule identity is already in use")
    # Keep the configured cadence across implicit startup and temporary removal.
    # Only a framework pause carries company_off. An operator pause stays in effect.
    if enabled and not preserve_cron and existing["cron_expr"] != cron_expr:
        next_run_at = next_run_for(cron_expr, existing.get("timezone") or "UTC")
        existing = await _call(
            db, "update_schedule", _AUTOMATION_SCHEDULE_ID, cron_expr=cron_expr, next_run_at=next_run_at
        )
    if enabled and not existing["enabled"] and existing.get("disabled_reason") == "company_off":
        existing = await _call(db, "update_schedule", _AUTOMATION_SCHEDULE_ID, enabled=True, disabled_reason=None)
    elif not enabled and existing["enabled"]:
        existing = await _call(
            db, "update_schedule", _AUTOMATION_SCHEDULE_ID, enabled=False, disabled_reason="company_off"
        )
    return existing


class _AutomationSkip(ValueError):
    """An expected policy refusal or concurrent change with no work to record."""


class _CompanyScheduleExecutor(CompanyScheduleExecutor):
    """Run the existing scheduler's claimed Company tick, without another loop."""

    def __init__(self, agent_os, app, **kwargs):
        kwargs.setdefault("company_db", agent_os._company_db)
        kwargs.setdefault("schedule_db", agent_os.db)
        super().__init__(**kwargs)
        self.agent_os = agent_os
        self.app = app

    async def execute(self, schedule, db, release_schedule=True):
        """Persist automation history only after work or an execution failure."""
        import time

        from agno.db.schemas.scheduler import Schedule, ScheduleRun
        from agno.scheduler.cron import next_run_for
        from agno.scheduler.run_id import new_schedule_run_id
        from agno.utils.log import log_error, log_warning

        sched = Schedule.from_dict(schedule) if isinstance(schedule, dict) else schedule
        if sched.id != _AUTOMATION_SCHEDULE_ID:
            return await super().execute(self._service_account_run(sched), db, release_schedule=release_schedule)
        schedule_id = sched.id
        started_at = int(time.time())
        try:
            try:
                result = await self._call_endpoint(sched)
            except asyncio.CancelledError:
                await _call(
                    db,
                    "create_schedule_run",
                    ScheduleRun(
                        id=new_schedule_run_id(),
                        schedule_id=schedule_id,
                        triggered_at=started_at,
                        completed_at=int(time.time()),
                        status="cancelled",
                        error="Execution cancelled during shutdown",
                        user_id=sched.user_id,
                    ).to_dict(),
                )
                raise
            except Exception as exc:
                result = {"status": "failed", "error": str(exc)}
            outcomes = (result.get("output") or {}).get("tasks", [])
            from agno.company.automation_history import _record_task_failures

            await _record_task_failures(db, self.agent_os._company_db, outcomes)
            active = any(
                item.get("status") in {"accepted", "done"} or item.get("action") in {"submitted", "reconciled"}
                for item in outcomes
            )
            other_failure = result["status"] == "failed" and (
                not outcomes or any(item.get("status") == "failed" and not item.get("task_id") for item in outcomes)
            )
            task_failures = any(item.get("status") == "failed" and item.get("task_id") for item in outcomes)
            if other_failure or active:
                history_outcomes = [
                    item for item in outcomes if not (item.get("status") == "failed" and item.get("task_id"))
                ]
                history_error = (
                    "; ".join(item["reason"] for item in history_outcomes if item.get("status") == "failed")
                    if outcomes
                    else result.get("error")
                )
                run = ScheduleRun(
                    id=new_schedule_run_id(),
                    schedule_id=schedule_id,
                    triggered_at=started_at,
                    completed_at=int(time.time()),
                    status="failed" if other_failure else "success",
                    error=history_error if other_failure else None,
                    output={"tasks": history_outcomes} if outcomes else result.get("output"),
                    user_id=sched.user_id,
                ).to_dict()
                await _call(db, "create_schedule_run", run)
                return result if task_failures else run
            return result
        finally:
            # Always release the schedule lock so it doesn't stay stuck
            if release_schedule and schedule_id is not None:
                try:
                    next_run_at = next_run_for(
                        sched.cron,
                        sched.timezone or "UTC",
                    )
                except Exception as e:
                    log_warning(
                        f"Failed to compute next_run_at for schedule {schedule_id}; "
                        f"disabling schedule to prevent it from becoming stuck: {e}",
                    )

                    next_run_at = None
                    try:
                        if asyncio.iscoroutinefunction(getattr(db, "update_schedule", None)):
                            await db.update_schedule(schedule_id, enabled=False)
                        else:
                            db.update_schedule(schedule_id, enabled=False)
                    except Exception as exc:
                        log_error(f"Failed to disable schedule {schedule_id} after cron failure: {exc}")

                try:
                    from inspect import signature

                    release_kwargs: Dict[str, Any] = {"next_run_at": next_run_at}
                    # An expired worker must not release a newer worker's claim.
                    parameters = signature(db.release_schedule).parameters
                    if sched.locked_by is not None and "worker_id" in parameters:
                        release_kwargs["worker_id"] = sched.locked_by
                    if sched.locked_at is not None and "locked_at" in parameters:
                        release_kwargs["locked_at"] = sched.locked_at
                    if asyncio.iscoroutinefunction(getattr(db, "release_schedule", None)):
                        await db.release_schedule(schedule_id, **release_kwargs)
                    else:
                        db.release_schedule(schedule_id, **release_kwargs)
                except Exception as exc:
                    log_error(f"Failed to release schedule {schedule_id}: {exc}")

    def _service_account_run(self, schedule):
        """Select the account explicitly bound by startup or by an authorized Routine API write."""
        from dataclasses import replace

        from agno.company.routine_binding import bound_account, stored_binding
        from agno.os.service_accounts import get_principal
        from agno.run.authorization import AUTHORIZATION_KEY

        if not getattr(self.agent_os, "authorization", False):
            if schedule.managed_by == "company" and stored_binding(schedule).get("account"):
                return replace(
                    schedule, payload={k: v for k, v in (schedule.payload or {}).items() if k != AUTHORIZATION_KEY}
                )
            return schedule
        name = bound_account(schedule)
        if not name:
            return schedule
        payload = schedule.payload or {}
        principal = get_principal(name)
        snapshot = {"context": {"principal_id": principal}, "service_account": True, "routine_service_account": name}
        metadata = {**payload["metadata"], "service_account": name}
        return replace(
            schedule, user_id=principal, payload={**payload, "metadata": metadata, AUTHORIZATION_KEY: snapshot}
        )

    async def _call_endpoint(self, schedule):
        import time

        from agno.db.schemas.scheduler import PROACTIVE_SCHEDULE_ID

        account = getattr(self.agent_os, "_scheduler_account", None)
        if account and schedule.id in (PROACTIVE_SCHEDULE_ID, _AUTOMATION_SCHEDULE_ID):
            scopes = ["goals:read", "tasks:read", "projects:read"]
            if schedule.id == _AUTOMATION_SCHEDULE_ID:
                scopes.extend(["tasks:write", "projects:write"])
            await account._require_dispatch(
                self.agent_os._service_account_db, self.agent_os._authz_role_store.provider, scopes
            )
        if schedule.id == PROACTIVE_SCHEDULE_ID:
            # Super Agent's proactive check runs in this process.
            from agno.os.manager.proactive import _acan_share_findings, _run_proactive_check

            # Existing scheduler roles can keep posting decisions without access to Findings.
            include_findings = await _acan_share_findings(self.agent_os)
            return await _run_proactive_check(self.agent_os, schedule, include_findings=include_findings)
        if schedule.id != _AUTOMATION_SCHEDULE_ID:
            from agno.run.authorization import AUTHORIZATION_KEY

            if schedule.managed_by == "company" and getattr(self.agent_os, "authorization", False):
                payload = schedule.payload or {}
                name = (payload.get(AUTHORIZATION_KEY) or {}).get("routine_service_account")
                if name:
                    accounts = getattr(self.agent_os._authz_role_store, "service_accounts", {})
                    if name not in accounts:
                        raise PermissionError(f"Routine {schedule.name!r} references unknown service account {name!r}")
                    await accounts[name]._require_active(self.agent_os._service_account_db)
                elif (payload.get("metadata") or {}).get("service_account") or (
                    payload.get(AUTHORIZATION_KEY) or {}
                ).get("routine_binding", {}).get("account"):
                    raise PermissionError(f"Routine {schedule.name!r} has no authorized service account binding")
            if schedule.managed_by == "company":
                reason = _unserved_executor_reason(self.agent_os, schedule.target_type, schedule.target_id)
                if reason:
                    raise ValueError(reason)
            return await super()._call_endpoint(schedule)
        if schedule.managed_by != "company" or schedule.endpoint != "/company/attention" or schedule.method != "GET":
            raise ValueError("Company automation schedule was repointed")
        # Stop admitting work before the scheduler's 300-second stale-claim
        # threshold. Check again after IO; never cancel a database transaction.
        token = _automation_deadline.set((schedule.locked_at or time.time()) + _AUTOMATION_TICK_SECONDS)
        try:
            _check_automation_deadline()
            outcomes = await self._tick()
            failures = [item["reason"] for item in outcomes if item.get("status") == "failed"]
            deleted = await self._delete_archived()
            return {
                "status": "failed" if failures else "success",
                "output": {"tasks": outcomes, **({"deleted": deleted} if deleted is not None else {})},
                **({"error": "; ".join(failures)} if failures else {}),
            }
        finally:
            _automation_deadline.reset(token)

    async def _delete_archived(self):
        """Clean up old archived records when GoalsConfig.delete_archived_after_days is set."""
        days = getattr(self.agent_os.company, "delete_archived_after_days", None)
        if days is None:
            return None
        from agno.company.manager import AsyncCompanyManager, CompanyManager
        from agno.company.refresh import adelete_archived
        from agno.db.base import AsyncBaseDb

        db = self.agent_os._company_db
        cls = AsyncCompanyManager if isinstance(db, AsyncBaseDb) else CompanyManager
        manager = cls(db, self.agent_os.registry, schedule_db=self.agent_os.db, _agent_os=self.agent_os)
        return await adelete_archived(manager, days)

    async def _tick(self):
        db = self.agent_os._company_db
        # Snapshot the candidate ids before mutation so paging cannot skip work.
        tasks: List[Dict[str, Any]] = []
        seen = set()
        for status in ("backlog", "ready", "in_progress"):
            page = 1
            while True:
                _check_automation_deadline()
                rows, total = await _call(db, "get_tasks", status=status, limit=100, page=page)
                for row in rows:
                    if row["id"] not in seen:
                        tasks.append(row)
                        seen.add(row["id"])
                if page * 100 >= total:
                    break
                page += 1
        outcomes = []
        for candidate in tasks:
            _check_automation_deadline()
            task = None
            try:
                task = await _call(db, "get_task", candidate["id"])
                if task is None:
                    raise _AutomationSkip("Task was deleted")
                from agno.company.execution import _recover_task

                queue = getattr(self.app.state, "queue_worker", None)
                if task.get("job_id") and queue is not None:
                    recovered = await _recover_task(self.agent_os, queue, task)
                    if recovered is not None:
                        outcomes.append({"task_id": task["id"], **recovered})
                        continue
                if task["status"] == "backlog":
                    if task.get("origin") != "routine" or not task.get("routine_id"):
                        continue
                    task = await self._accept(task)
                    outcomes.append({"task_id": task["id"], "status": "accepted"})
                if task["status"] != "ready":
                    continue
                # A Task a person added to be started later is held until someone starts it.
                acceptances = [
                    entry
                    for entry in task.get("transitions") or []
                    if entry.get("target") == "ready" and not entry.get("action")
                ]
                if acceptances and acceptances[-1].get("start_on_request"):
                    continue
                result = await self._dispatch(task)
                outcomes.append({"task_id": task["id"], **result})
            except Exception as exc:
                from fastapi import HTTPException

                reason = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
                denied = isinstance(exc, PermissionError) or (isinstance(exc, HTTPException) and exc.status_code == 403)
                cancelled_project = False
                if denied and task is not None and task["status"] == "ready":
                    # A revoked accepting identity needs human attention, not a
                    # fresh failed dispatch on every tick. Never withdraw a run.
                    try:
                        await _call(
                            db,
                            "transition_task",
                            task["id"],
                            "backlog",
                            reason,
                            expected_updated_at=task["updated_at"],
                        )
                    except CancelledProjectError:
                        cancelled_project = True
                expected = (
                    isinstance(exc, _AutomationSkip)
                    or (denied and task is not None and task["status"] == "backlog")
                    or isinstance(exc, CancelledProjectError)
                    or cancelled_project
                )
                outcomes.append(
                    {"task_id": candidate["id"], "status": "skipped" if expected else "failed", "reason": reason}
                )
        outcomes.extend(await self._complete_projects())
        return outcomes

    async def _complete_projects(self):
        from agno.company.manager import AsyncCompanyManager, CompanyManager
        from agno.company.refresh import _records
        from agno.db.base import AsyncBaseDb

        os = self.agent_os
        manager = (
            AsyncCompanyManager(os._company_db, os.registry)
            if isinstance(os._company_db, AsyncBaseDb)
            else CompanyManager(os._company_db, os.registry)
        )
        outcomes = []
        for goal in await _records(manager, "list"):
            for routine_id in (goal.get("metadata") or {}).get("routine_ids", []):
                schedule = await _call(os.db, "get_schedule", routine_id)
                metadata = ((schedule or {}).get("payload") or {}).get("metadata") or {}
                policy = metadata.get("auto_accept")
                if (
                    metadata.get("template") != "refresh"
                    or metadata.get("deleted_at") is not None
                    or not isinstance(policy, dict)
                    or not policy.get("complete_projects")
                ):
                    continue
                for project in await _records(manager, "list_projects", goal_id=goal["id"], status="active"):
                    _check_automation_deadline()
                    try:
                        proposal = await self._completion_candidate(manager, project, routine_id)
                        if proposal is None:
                            continue
                        await self._accept(proposal, completing=True)
                        outcomes.append({"project_id": project["id"], "status": "done"})
                    except Exception as exc:
                        from fastapi import HTTPException

                        expected = isinstance(exc, (_AutomationSkip, PermissionError)) or (
                            isinstance(exc, HTTPException) and exc.status_code == 403
                        )
                        reason = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
                        outcomes.append(
                            {
                                "project_id": project["id"],
                                "status": "skipped" if expected else "failed",
                                "reason": reason,
                            }
                        )
        return outcomes

    async def _completion_candidate(self, manager, project, routine_id):
        from agno.company.refresh import _completion_proposal, _records

        tasks = await _records(manager, "list_tasks", project_id=project["id"], include_deleted=True)
        if not tasks or any(
            task["status"] not in {"done", "cancelled"} for task in tasks if task.get("deleted_at") is None
        ):
            return None
        path, content = _completion_proposal(project, tasks)
        wiki = await _manager_call(manager, "get_wiki", project["goal_id"])
        page = await wiki.backend.filesystem.aread_with_meta(path)
        if page is None or page.content != content:
            return None
        return {
            **project,
            "project_id": project["id"],
            "routine_id": routine_id,
            "evidence": [item for task in tasks for item in _evidence_for_check(task)],
        }

    async def _accept(self, task, *, completing=False):
        import copy
        import inspect
        import time

        from agno.company.manager import AsyncCompanyManager, CompanyManager, _routine_project_id
        from agno.company.refresh import _records
        from agno.db.base import AsyncBaseDb
        from agno.db.schemas.projects import is_default_project
        from agno.os.authz.run_context import restore_authorization
        from agno.run.authorization import AUTHORIZATION_KEY, authorization_scope

        if not completing and any(entry.get("target") == "ready" for entry in task.get("transitions", [])):
            raise _AutomationSkip("Previously accepted Task requires fresh human acceptance after return to Backlog")
        os = self.agent_os
        schedule = await _call(os.db, "get_schedule", task["routine_id"])
        if not schedule or not schedule["enabled"] or schedule.get("managed_by") != "company":
            raise _AutomationSkip("Routine was disabled or deleted")
        payload = schedule.get("payload") or {}
        metadata = payload.get("metadata") or {}
        grant = payload.get("_agno_company_acceptance")
        if not metadata.get("auto_accept") or grant is None:
            raise _AutomationSkip("Routine has no human automatic acceptance authorization")
        policy, legacy = _stored_policy(metadata["auto_accept"])
        # A policy declared in code has no person behind it, and code cannot give a Routine a caller's
        # grant. It acts only where authorization is off, where every caller is a trusted operator.
        declared = grant == _DECLARED
        if declared and os.authorization:
            raise _AutomationSkip(
                "A declared auto_accept acts only where authorization is off. "
                "A person turns it on for this Routine from the UI, the API or chat"
            )
        if completing and (not policy.complete_projects or metadata.get("template") != "refresh"):
            raise _AutomationSkip("Routine is not authorized to complete Projects")
        acceptance_resource = "projects" if completing else "tasks"
        if metadata.get("goal_id") != task["goal_id"]:
            raise _AutomationSkip("Proposal is outside the Routine Goal")
        # A Task runs on the executor its proposal suggests, or on the default when it suggests none.
        suggested = (task.get("executor_type"), task.get("executor_id"))

        def default():
            # Read from the registry only for a Task that needs it: a default that was removed, or
            # whose ID two kinds now share, does not stop a proposal that names another executor.
            saved_kind = metadata["auto_accept"]["executor_type"] if legacy else None
            return (saved_kind or _executor_kind(os.registry, policy.default_executor), policy.default_executor)

        if suggested == (None, None):
            executor, chosen_by = default(), "default"
        elif (not (completing or legacy) and _may_suggest(os.registry, policy, suggested)) or (
            suggested[1] == policy.default_executor and suggested == default()
        ):
            executor, chosen_by = suggested, "proposal"
        else:
            raise _AutomationSkip("Proposed executor is outside automatic acceptance authorization")
        scope = policy.work_scope
        if scope and (
            (scope.goal_ids is not None and task["goal_id"] not in scope.goal_ids)
            or (scope.project_ids is not None and task.get("project_id") not in scope.project_ids)
        ):
            raise _AutomationSkip("Proposal is outside the authorized work scope")
        if policy.limits is not None and int(time.time()) >= policy.limits.expires_at:
            raise _AutomationSkip("Routine automatic acceptance expired")
        if policy.source_ids is not None:
            evidence = task.get("evidence") or []
            if not evidence or any(
                not isinstance(item, dict) or item.get("source_id") not in policy.source_ids for item in evidence
            ):
                raise _AutomationSkip("Proposal is outside the authorized Sources")
        try:
            _automatic_executor(os.registry, *executor, agent_os=os)
        except ValueError as exc:
            if chosen_by != "proposal":
                raise
            raise _AutomationSkip(f"The proposal's executor cannot run this Task: {exc}") from exc
        checked_task = {**task, "executor_type": executor[0], "executor_id": executor[1]}
        authority = restore_authorization(self.app, grant.get(AUTHORIZATION_KEY), saved=True)
        if isinstance(authority, _ExecutorAuthorization) or (authority is not None and authority.service_account):
            raise _AutomationSkip("Automatic acceptance requires human authority")
        if authority is None and os.authorization:
            raise _AutomationSkip("Automatic acceptance has no saved human authority")
        user_store = getattr(self.app.state, "user_store", None)
        if user_store is not None and grant.get("user_id") is not None:
            try:
                disabled = await user_store.ais_disabled(grant["user_id"])
            except Exception:
                if getattr(self.app.state, "user_directory_fail_closed", False):
                    raise _AutomationSkip("Automatic acceptance user directory is unavailable")
                disabled = False
            if disabled:
                raise _AutomationSkip("Automatic acceptance author is disabled")
        if authority is not None:
            for resource, action, resource_id in (
                ("schedules", "write", None),
                (acceptance_resource, "write", None),
                ("wiki", "read", None),
                (executor[0] + "s", "run", executor[1]),
            ):
                await authority.arequire(resource, action, resource_id)
        from agno.company.slack_source import slack_access

        manager = (
            AsyncCompanyManager(os._company_db, os.registry, slack=slack_access(os))
            if isinstance(os._company_db, AsyncBaseDb)
            else CompanyManager(os._company_db, os.registry, slack=slack_access(os))
        )
        held = None if completing else await _open_source_hold(task, manager, metadata)
        if held is not None:
            # Anyone can write an issue or a message, so a person accepts unless the policy names such Sources.
            raise _AutomationSkip(held)
        approving = None
        if not completing:
            project = await _manager_call(manager, "get_project", task["project_id"])
            if project and is_default_project(project["id"]):
                # Nobody approved the Default Project, so a policy does not accept work in it.
                raise _AutomationSkip("A Task in the Default Project waits for a person to accept it")
            if project and project["status"] == "cancelled":
                raise _AutomationSkip("Cannot accept Task work in a cancelled Project")
            if project and project["status"] == "proposed":
                # A Routine's Project takes its id from the Goal, the Routine and the name. A Project a
                # person or another Routine proposed, or one renamed since, waits for a person.
                own = project["id"] == _routine_project_id(task["goal_id"], schedule["id"], project["name"])
                if not (policy.approve_projects and own):
                    raise _AutomationSkip("Project approval is required before automatic Task acceptance")
                if authority is not None:
                    await authority.arequire("projects", "write")
                approving = project
        if policy.limits is None:
            if not completing:
                # The review queue is the brake: a person finishing a Task makes room for the next.
                open_now = 0
                for status in _OPEN_STATUSES:
                    rows = await _records(manager, "list_tasks", goal_id=task["goal_id"], status=status)
                    open_now += _open_tasks(rows, schedule["id"])
                if open_now >= policy.max_open:
                    raise _AutomationSkip(
                        f"Routine has {open_now} Tasks open, its limit. Complete or cancel one for it to accept more"
                    )
        # Avoid Source IO for exhausted policies. The transaction repeats this
        # check under the Goal lock, so concurrent acceptances remain bounded.
        elif (
            await _call(
                os._company_db,
                "count_company_acceptances",
                schedule["id"],
                _policy_fingerprint(schedule),
                "" if completing else task["id"],
            )
            >= policy.limits.max_acceptances
        ):
            raise _AutomationSkip("Routine acceptance limit reached")
        checks = _acceptance_checks(os)
        with authorization_scope(lambda: authority):
            # Reject unknown checks and cheap local failures before any Source IO.
            names = list(dict.fromkeys(policy.required_checks))
            if any(name not in checks for name in names):
                raise _AutomationSkip("Unknown automatic acceptance check")
            names.sort(key=lambda name: 0 if name in {"executor_registered", "project_active"} else 1)
            if approving is not None:
                # The Project becomes active with this acceptance.
                names = [name for name in names if name != "project_active"]
            for name in (name for name in names if name != "has_source_evidence"):
                check = checks.get(name)
                if check is None:
                    raise _AutomationSkip("Unknown automatic acceptance check: " + name)
                result = (
                    await check(copy.deepcopy(checked_task), manager)
                    if inspect.iscoroutinefunction(check)
                    else await asyncio.to_thread(check, copy.deepcopy(checked_task), manager)
                )
                if inspect.isawaitable(result):
                    result = await result
                if result is not True:
                    raise _AutomationSkip("Required automatic acceptance check failed: " + name)
            if policy.source_ids is not None or "has_source_evidence" in names:
                if not await _has_source_evidence(task, manager):
                    raise _AutomationSkip("Required automatic acceptance check failed: has_source_evidence")
            if authority is not None:
                await authority.arequire("schedules", "write")
                await authority.arequire(acceptance_resource, "write")
                if approving is not None:
                    await authority.arequire("projects", "write")
                await authority.arequire("wiki", "read")
                await authority.arequire(executor[0] + "s", "run", executor[1])
            # Re-read after all checks and proposal IO. Goal/template bindings
            # are separate from the content-only policy fingerprint.
            current = await _call(os.db, "get_schedule", schedule["id"])
            current_metadata = ((current or {}).get("payload") or {}).get("metadata") or {}
            if (
                not current
                or not current["enabled"]
                or current.get("managed_by") != "company"
                or current_metadata.get("goal_id") != task["goal_id"]
                or (completing and current_metadata.get("template") != "refresh")
                or _policy_fingerprint(current) != _policy_fingerprint(schedule)
            ):
                raise _AutomationSkip("Routine automatic acceptance changed during checks")
            if policy.limits is not None and int(time.time()) >= policy.limits.expires_at:
                raise _AutomationSkip("Routine automatic acceptance expired during checks")
            receipt = {"routine_id": schedule["id"], "policy": _policy_fingerprint(schedule)}
            if policy.limits is not None:
                receipt["max_acceptances"] = policy.limits.max_acceptances
            if declared:
                receipt["declared"] = True
            # The record says whether the executor came from the Routine's proposal or the default.
            task_receipt = {**receipt, "executor_chosen_by": chosen_by}
            if policy.limits is None:
                # The store enforces each bound in the acceptance's own transaction, under the Goal lock.
                task_receipt["max_open"] = policy.max_open
            _check_automation_deadline()
            if completing:
                accepted = await _manager_call(
                    manager,
                    "transition_project",
                    project_id=task["id"],
                    target="done",
                    reason="Authorized Refresh completion proposal",
                    accepted_by=grant.get("user_id"),
                    expected_updated_at=task["updated_at"],
                    auto_accept=receipt,
                )
            else:
                if approving is not None:
                    approved = await _manager_call(
                        manager,
                        "transition_project",
                        project_id=approving["id"],
                        target="active",
                        reason="Approved with the Routine's Task",
                        accepted_by=grant.get("user_id"),
                        expected_updated_at=approving["updated_at"],
                        auto_accept=receipt,
                    )
                    if approved is None:
                        raise _AutomationSkip("Project changed during automatic approval")
                try:
                    accepted = await _manager_call(
                        manager,
                        "transition_task",
                        task_id=task["id"],
                        target="ready",
                        reason="Authorized Routine proposal",
                        accepted_by=grant.get("user_id"),
                        executor_type=executor[0],
                        executor_id=executor[1],
                        expected_updated_at=task["updated_at"],
                        auto_accept=task_receipt,
                    )
                except OpenTaskLimitError as exc:
                    raise _AutomationSkip(str(exc)) from exc
        if accepted is None:
            raise _AutomationSkip("Proposal changed during automatic acceptance")
        return accepted

    async def _dispatch(self, task):
        import json
        from urllib.parse import quote

        import httpx

        from agno.company.execution import _automatic_task, _executor
        from agno.db.schemas.scheduler import SCHEDULE_OWNER_HEADER
        from agno.os.authz.run_context import restore_authorization
        from agno.run.authorization import AUTHORIZATION_HEADER, AUTHORIZATION_KEY

        os = self.agent_os
        from agno.company.execution import _recover_task

        queue = getattr(self.app.state, "queue_worker", None)
        if task.get("job_id") and queue is not None:
            recovered = await _recover_task(os, queue, task)
            if recovered is not None:
                return recovered
        if task["status"] != "ready":
            raise _AutomationSkip("Only Ready Tasks can be dispatched")
        acceptances = [entry for entry in task["transitions"] if entry.get("target") == "ready"]
        if not acceptances or AUTHORIZATION_KEY not in acceptances[-1]:
            raise ValueError("Task needs a fresh acceptance before automatic pickup")
        snapshot = acceptances[-1][AUTHORIZATION_KEY]
        authority = restore_authorization(self.app, snapshot, saved=True)
        if authority is None and os.authorization:
            raise PermissionError("Task acceptance has no saved caller authority")
        if task.get("executor_type") == "engineering":
            raise _AutomationSkip("Engineering executors cannot be started yet")
        _executor(os.registry, task.get("executor_type"), task.get("executor_id"), agent_os=os)
        scheduler = getattr(os, "_scheduler_account", None)
        if scheduler:
            family = task["executor_type"] + "s"
            try:
                await scheduler._require_dispatch(
                    os._service_account_db,
                    os._authz_role_store.provider,
                    [f"{family}:run"],
                    family,
                    task["executor_id"],
                )
            except PermissionError as exc:
                raise _AutomationSkip(str(exc)) from exc
        if authority is not None:
            await authority.arequire(task["executor_type"] + "s", "run", task["executor_id"])
            await authority.arequire("tasks", "write")
            await authority.arequire("wiki", "read")
        try:
            await _check_automatic_policy(os.db, task)
        except ValueError as exc:
            if task["status"] == "ready":
                # Withdraw only the unchanged, unstarted acceptance. Backlog and
                # its transition reason expose the work for human attention.
                try:
                    await _call(
                        os._company_db,
                        "transition_task",
                        task["id"],
                        "backlog",
                        str(exc),
                        expected_updated_at=task["updated_at"],
                    )
                except CancelledProjectError:
                    pass
            raise
        if task["status"] == "ready" and task.get("job_id"):
            queue = getattr(self.app.state, "queue_worker", None)
            prior_job = await queue.store.get_job(task["job_id"]) if queue is not None else None
            if prior_job is not None and prior_job["status"] in {"queued", "running"}:
                raise _AutomationSkip("The previous Task run is still active")
        attempts = [entry["attempt"] for entry in task["transitions"] if entry.get("attempt")]
        attempt = max(attempts, default=0) + (1 if task["status"] == "ready" else 0)
        if attempt < 1:
            raise ValueError("Only Ready Tasks or pending submissions can be picked up")
        # This is the ordinary manual Task route, which reserves the attempt,
        # checks the registry and run scope, and enters the executor's run route.
        # The acceptance is loaded from the Task, where it was stored when a person accepted it.
        # With authorization off none was stored, and the null is sent as it is.
        saved = {**snapshot, "saved": True} if isinstance(snapshot, dict) else snapshot
        headers = {"Authorization": "Bearer " + self.internal_service_token, AUTHORIZATION_HEADER: json.dumps(saved)}
        if task.get("accepted_by") is not None:
            headers[SCHEDULE_OWNER_HEADER] = quote(task["accepted_by"], safe="")
        current = await _call(os._company_db, "get_task", task["id"])
        observed = {key: task[key] for key in ("id", "status", "updated_at")}
        if current is None or any(current[key] != value for key, value in observed.items()):
            raise ValueError("Task acceptance changed before automatic dispatch")
        token = _automatic_task.set(observed)
        try:
            _check_automation_deadline()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=self.base_url) as client:
                response = await client.post(
                    f"/company/tasks/{task['id']}/runs", json={"attempt": attempt}, headers=headers
                )
            if response.status_code != 202:
                from fastapi import HTTPException

                try:
                    detail = response.json().get("detail", response.text)
                except ValueError:
                    detail = response.text
                if response.headers.get("X-Agno-Scheduler-Denied"):
                    raise _AutomationSkip(detail)
                if response.status_code == 409 and detail in {
                    "The previous Task run is still active",
                    "Cannot start Task work in a cancelled Project",
                }:
                    raise _AutomationSkip(detail)
                raise HTTPException(response.status_code, detail)
            result = response.json()
            return {**result, "action": "submitted" if result.get("status") == "PENDING" else "observed"}
        finally:
            _automatic_task.reset(token)


def _require_routine_goal(goal_id: Optional[str], authority: Any = None, *, company_wide: bool = False) -> None:
    """Refuse a Routine or Task run that acts outside its own Goal.

    goal_id is the Goal of the record acted on, or None for a record with no Goal. A Routine acts only
    on its Goal's records. A Task run acts only on records of its Task's Goal: a Task with no Goal
    acts only on records with no Goal. company_wide marks a record of the whole company, such as a
    wiki page, which no such run may change.
    """
    from agno.run.authorization import current_authorization

    authority = authority or current_authorization()
    if not isinstance(authority, _ExecutorAuthorization):
        return
    # A Task run is bound by its Task even when that Task has no Goal.
    bound = authority.goal_id is not None or authority.task_id is not None
    if bound and (company_wide or authority.goal_id != goal_id):
        if isinstance(authority, _RoutineAuthorization):
            raise PermissionError("Routine authority is restricted to its configured Goal")
        raise PermissionError("A Task run is restricted to its Task's Goal")


def _require_migrated_routine(schedule_id: Any, payload: Any, table_name: str) -> None:
    """Raise when a Routine still has the payload agno 3.2 saved, with its Goal under ``product_id``.

    The Routine is then found by no Goal. Without this it looks like a schedule of another owner,
    or like no Routine at all.
    """
    from agno.exceptions import MigrationRequiredError

    metadata = (payload or {}).get("metadata") or {}
    if "goal_id" not in metadata and "product_id" in metadata:
        raise MigrationRequiredError(
            table_name=table_name,
            message=(
                f"Routine {schedule_id} was saved by an older version of Agno and must be migrated before Company "
                "can use it. Apply the pending migrations to the database that holds the schedules with "
                "`asyncio.run(MigrationManager(db).up())` (import it from `agno.db.migrations.manager`; await the "
                "call directly in async code), or via the AgentOS endpoint `POST /databases/all/migrate`."
            ),
        )


async def _require_active_routine_goal(db: Any, goal_id: Optional[str]) -> None:
    from agno.company.execution import _call

    if db is None or not goal_id or await _call(db, "get_goal", goal_id) is None:
        raise ValueError("Routine Goal is missing or archived")
