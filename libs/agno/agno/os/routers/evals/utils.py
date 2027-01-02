import asyncio
import hashlib
import json
from contextlib import suppress
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Optional, Sequence, Tuple, Union, cast
from uuid import uuid4

from fastapi import HTTPException

from agno.agent import Agent, RemoteAgent
from agno.db.base import AsyncBaseDb, BaseDb, ComponentType
from agno.db.schemas.evals import EvalRunRecord, _eval_write_conflict
from agno.db.schemas.scheduler import COMPONENT_VERSION_METADATA_KEY, strip_reserved_run_metadata
from agno.eval.accuracy import AccuracyEval
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.eval.comparison import suite_manifest
from agno.eval.metrics import Metric
from agno.eval.performance import PerformanceEval
from agno.eval.reliability import ReliabilityEval
from agno.eval.suite import Case, CaseResult, EvalSuite, JudgeMode, SuiteResult, _arun_selected
from agno.eval.utils import _is_thread_affine_db
from agno.exceptions import ComponentRehydrationError, EvalError, InputCheckError, RunCancelledException
from agno.models.base import Model
from agno.models.utils import get_model
from agno.os.routers.evals.schemas import EvalRunInput, EvalSchema, EvalSuiteInput
from agno.os.utils import allow_draft_preview, get_agent_by_id, get_db, get_eval_suite_by_id, get_team_by_id
from agno.remote.base import RemoteDb
from agno.run.cancel import ais_cancelled
from agno.run.status_persist import RunPersistOutcome
from agno.team import RemoteTeam, Team
from agno.utils.log import log_error, log_info, log_warning

if TYPE_CHECKING:
    from agno.os.app import AgentOS


async def run_accuracy_eval(
    eval_run_input: EvalRunInput,
    db: Union[BaseDb, AsyncBaseDb],
    agent: Optional[Agent] = None,
    team: Optional[Team] = None,
    default_model: Optional[Model] = None,
) -> EvalSchema:
    """Run an Accuracy evaluation for the given agent or team"""
    if not eval_run_input.expected_output:
        raise HTTPException(status_code=400, detail="expected_output is required for accuracy evaluation")

    accuracy_eval = AccuracyEval(
        db=db,
        agent=agent,
        team=team,
        input=eval_run_input.input,
        expected_output=eval_run_input.expected_output,
        additional_guidelines=eval_run_input.additional_guidelines,
        additional_context=eval_run_input.additional_context,
        num_iterations=eval_run_input.num_iterations or 1,
        name=eval_run_input.name,
        model=default_model,
    )

    result = await accuracy_eval.arun(print_results=False, print_summary=False)
    if not result:
        raise HTTPException(status_code=500, detail="Failed to run accuracy evaluation")

    eval_run = EvalSchema.from_accuracy_eval(accuracy_eval=accuracy_eval, result=result)

    # Restore original model after eval
    if default_model is not None:
        if agent is not None:
            agent.model = default_model
        elif team is not None:
            team.model = default_model

    return eval_run


async def run_agent_as_judge_eval(
    eval_run_input: EvalRunInput,
    db: Union[BaseDb, AsyncBaseDb],
    agent: Optional[Union[Agent, RemoteAgent]] = None,
    team: Optional[Union[Team, RemoteTeam]] = None,
    default_model: Optional[Model] = None,
) -> EvalSchema:
    """Run an AgentAsJudge evaluation for the given agent or team"""
    if not eval_run_input.criteria:
        raise HTTPException(status_code=400, detail="criteria is required for agent-as-judge evaluation")

    # Run agent/team to get output
    if agent:
        agent_response = await agent.arun(eval_run_input.input, stream=False)  # type: ignore[misc]
        output = str(agent_response.content) if agent_response.content else ""
        agent_id = agent.id
        team_id = None
    elif team:
        team_response = await team.arun(eval_run_input.input, stream=False)  # type: ignore[misc]
        output = str(team_response.content) if team_response.content else ""
        agent_id = None
        team_id = team.id
    else:
        raise HTTPException(status_code=400, detail="Either agent_id or team_id must be provided")

    agent_as_judge_eval = AgentAsJudgeEval(
        db=db,
        criteria=eval_run_input.criteria,
        scoring_strategy=eval_run_input.scoring_strategy or "binary",
        threshold=eval_run_input.threshold or 7,
        additional_guidelines=eval_run_input.additional_guidelines,
        name=eval_run_input.name,
        model=default_model,
    )

    result = await agent_as_judge_eval.arun(
        input=eval_run_input.input, output=output, print_results=False, print_summary=False
    )
    if not result:
        raise HTTPException(status_code=500, detail="Failed to run agent as judge evaluation")

    # Use evaluator's model
    eval_model_id = agent_as_judge_eval.model.id if agent_as_judge_eval.model is not None else None
    eval_model_provider = agent_as_judge_eval.model.provider if agent_as_judge_eval.model is not None else None

    eval_run = EvalSchema.from_agent_as_judge_eval(
        agent_as_judge_eval=agent_as_judge_eval,
        result=result,
        agent_id=agent_id,
        team_id=team_id,
        model_id=eval_model_id,
        model_provider=eval_model_provider,
    )

    # Restore original model after eval
    if default_model is not None:
        if agent is not None and isinstance(agent, Agent):
            agent.model = default_model
        elif team is not None and isinstance(team, Team):
            team.model = default_model

    return eval_run


async def run_performance_eval(
    eval_run_input: EvalRunInput,
    db: Union[BaseDb, AsyncBaseDb],
    agent: Optional[Agent] = None,
    team: Optional[Team] = None,
    default_model: Optional[Model] = None,
) -> EvalSchema:
    """Run a performance evaluation for the given agent or team"""
    if agent:

        async def run_component():  # type: ignore
            return await agent.arun(eval_run_input.input, stream=False)  # type: ignore[misc]

        model_id = agent.model.id if agent and agent.model else None
        model_provider = agent.model.provider if agent and agent.model else None

    elif team:

        async def run_component():  # type: ignore
            return await team.arun(eval_run_input.input, stream=False)  # type: ignore[misc]

        model_id = team.model.id if team and team.model else None
        model_provider = team.model.provider if team and team.model else None

    performance_eval = PerformanceEval(
        db=db,
        name=eval_run_input.name,
        func=run_component,
        num_iterations=eval_run_input.num_iterations or 10,
        warmup_runs=eval_run_input.warmup_runs,
        agent_id=agent.id if agent else None,
        team_id=team.id if team else None,
        model_id=model_id,
        model_provider=model_provider,
    )

    result = await performance_eval.arun(print_results=False, print_summary=False)
    if not result:
        raise HTTPException(status_code=500, detail="Failed to run performance evaluation")

    eval_run = EvalSchema.from_performance_eval(
        performance_eval=performance_eval,
        result=result,
        agent_id=agent.id if agent else None,
        team_id=team.id if team else None,
        model_id=model_id,
        model_provider=model_provider,
    )

    # Restore original model after eval
    if default_model is not None:
        if agent is not None:
            agent.model = default_model
        elif team is not None:
            team.model = default_model

    return eval_run


async def run_reliability_eval(
    eval_run_input: EvalRunInput,
    db: Union[BaseDb, AsyncBaseDb],
    agent: Optional[Agent] = None,
    team: Optional[Team] = None,
    default_model: Optional[Model] = None,
) -> EvalSchema:
    """Run a reliability evaluation for the given agent or team"""
    if eval_run_input.expected_tool_calls is None:
        raise HTTPException(status_code=400, detail="expected_tool_calls is required for reliability evaluations")

    if agent:
        agent_response = await agent.arun(eval_run_input.input, stream=False)  # type: ignore[misc]
        reliability_eval = ReliabilityEval(
            db=db,
            name=eval_run_input.name,
            agent_response=agent_response,
            expected_tool_calls=eval_run_input.expected_tool_calls,
            allow_additional_tool_calls=eval_run_input.allow_additional_tool_calls,
            expected_tool_call_arguments=eval_run_input.expected_tool_call_arguments,
        )
        model_id = agent.model.id if agent and agent.model else None
        model_provider = agent.model.provider if agent and agent.model else None

    elif team:
        team_response = await team.arun(eval_run_input.input, stream=False)  # type: ignore[misc]
        reliability_eval = ReliabilityEval(
            db=db,
            name=eval_run_input.name,
            team_response=team_response,
            expected_tool_calls=eval_run_input.expected_tool_calls,
            allow_additional_tool_calls=eval_run_input.allow_additional_tool_calls,
            expected_tool_call_arguments=eval_run_input.expected_tool_call_arguments,
        )
        model_id = team.model.id if team and team.model else None
        model_provider = team.model.provider if team and team.model else None

    result = await reliability_eval.arun(print_results=False)
    if not result:
        raise HTTPException(status_code=500, detail="Failed to run reliability evaluation")

    eval_run = EvalSchema.from_reliability_eval(
        reliability_eval=reliability_eval,
        result=result,
        agent_id=agent.id if agent else None,
        team_id=team.id if team else None,
        model_id=model_id,
        model_provider=model_provider,
    )

    # Restore original model after eval
    if default_model is not None:
        if agent is not None:
            agent.model = default_model
        elif team is not None:
            team.model = default_model

    return eval_run


def build_registered_suite(
    eval_suite: EvalSuite,
    agents: Optional[List[Union[Agent, RemoteAgent]]],
    teams: Optional[List[Union[Team, RemoteTeam]]],
) -> EvalSuite:
    """Build a registered suite against a copy of its agent or team"""
    # create_fresh, as for the posted-body suite: the cases run on one copy for this request, never the
    # instance shared with live traffic. A registered suite runs exactly one registered agent or team.
    target = eval_suite._target
    if target.agent is not None:
        agent_id = cast(str, target.agent.id)
        fresh_agent = get_agent_by_id(agent_id=agent_id, agents=agents, create_fresh=True)
        if fresh_agent is None:
            raise HTTPException(status_code=404, detail=f"Agent with id '{agent_id}' not found")
        if eval_suite.agent is not None:
            return replace(eval_suite, agent=cast(Agent, fresh_agent))
        return replace(
            eval_suite, cases=tuple(replace(case, agent=cast(Agent, fresh_agent)) for case in eval_suite.cases)
        )
    team_id = cast(str, cast(Team, target.team).id)
    fresh_team = cast(Team, get_team_by_id(team_id=team_id, teams=teams, create_fresh=True))
    if fresh_team is None:
        raise HTTPException(status_code=404, detail=f"Team with id '{team_id}' not found")
    if eval_suite.team is not None:
        return replace(eval_suite, team=fresh_team)
    return replace(eval_suite, cases=tuple(replace(case, team=fresh_team) for case in eval_suite.cases))


def _posted_fingerprint(inputs: Dict[str, Any]) -> str:
    """Identify identical posted checks across targets without putting inputs in the report."""
    sessions: Dict[str, int] = {}
    cases = []
    for case in inputs["cases"]:
        row = {k: v for k, v in case.items() if k not in ("agent_id", "team_id")}
        # A fresh session per run is expected. Preserve which turns share history.
        if row.get("session_id"):
            row["session_id"] = sessions.setdefault(row["session_id"], len(sessions))
        cases.append(row)
    definition = {**{k: v for k, v in inputs.items() if k != "version"}, "cases": cases}
    return hashlib.sha256(json.dumps(definition, sort_keys=True).encode()).hexdigest()


def _target_fingerprint(db: BaseDb, row: Dict[str, Any]) -> str:
    """Include member pins and editable child drafts, which live outside the team's config."""
    config = row["config"]
    if config.get("members"):
        members = []
        for link in db.get_links(row["component_id"], row["version"], link_kind="member"):
            child_id, version = link["child_component_id"], link["child_version"]
            child = db.get_config(component_id=child_id, version=version)
            if not child:
                raise HTTPException(status_code=422, detail="Cannot resolve the stored evaluation target")
            members.append((child_id, version, _target_fingerprint(db, child)))
        config = {"config": config, "members": members}
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def _resolved_member_versions(team: Team) -> List[Tuple[str, int]]:
    """Include the versions actually loaded, even when a member had no link at team creation."""
    versions: List[Tuple[str, int]] = []
    if not isinstance(team.members, list):
        return versions
    for member in team.members:
        version = getattr(member, "_version", None)
        if member.id and version is not None:
            versions.append((member.id, version))
        if isinstance(member, Team):
            versions.extend(_resolved_member_versions(member))
    return versions


async def _aresolve_studio_target(
    agent_os: Optional["AgentOS"],
    agent_id: Optional[str],
    team_id: Optional[str],
    version: Optional[int],
    **preview: Any,
) -> Tuple[Union[Agent, Team], str]:
    if agent_os and isinstance(agent_os.db, BaseDb) and _is_thread_affine_db(agent_os.db):
        return _resolve_studio_target(agent_os, agent_id, team_id, version, **preview)
    return await asyncio.to_thread(_resolve_studio_target, agent_os, agent_id, team_id, version, **preview)


def _resolve_studio_target(
    agent_os: Optional["AgentOS"],
    agent_id: Optional[str],
    team_id: Optional[str],
    version: Optional[int],
    *,
    scoped_user_id: Optional[str],
    actor: Optional[str],
    privileged: bool,
    user_isolation: bool,
) -> Tuple[Union[Agent, Team], str]:
    """Use the server's component catalog, never a caller-selected results database."""
    from agno.agent._init import apply_filesystem_user_isolation

    db = agent_os.db if agent_os else None
    component_id = cast(str, agent_id or team_id)
    kind = "Agent" if agent_id else "Team"
    missing = HTTPException(status_code=404, detail=f"{kind} with id '{component_id}' not found")
    if agent_os is None or not isinstance(db, BaseDb):
        raise missing
    try:
        component = db.get_component(
            component_id=component_id,
            component_type=ComponentType.AGENT if agent_id else ComponentType.TEAM,
            user_id=scoped_user_id,
        )
        if not component:
            raise missing
        resolved = version or component.get("current_version")
        if not resolved or not allow_draft_preview(db, component_id, resolved, actor, privileged):
            raise missing
        row = db.get_config(component_id=component_id, version=resolved)
        if not row or (version is None and row.get("stage") != "published"):
            raise missing
        fingerprint = _target_fingerprint(db, row)
        target: Any
        if agent_id:
            target = get_agent_by_id(
                agent_id=agent_id, db=db, registry=agent_os.registry, version=resolved, user_id=scoped_user_id
            )
        else:
            target = get_team_by_id(
                team_id=component_id, db=db, registry=agent_os.registry, version=resolved, user_id=scoped_user_id
            )
    except NotImplementedError:
        raise missing
    except ComponentRehydrationError as exc:
        raise HTTPException(status_code=422, detail="Cannot resolve the stored evaluation target") from exc
    if target is None or target._version != resolved or target._stage != row.get("stage"):
        raise missing
    if target._stage == "draft":
        latest = db.get_config(component_id=component_id, version=resolved)
        if not latest or latest != row or _target_fingerprint(db, latest) != fingerprint:
            raise HTTPException(status_code=409, detail="Draft changed while loading the evaluation target")
    if isinstance(target, Agent):
        apply_filesystem_user_isolation(target, user_isolation)
    elif isinstance(target, Team):
        target.store_member_responses = True
        # Unlinked members follow the published version, which can move while queued.
        versions = _resolved_member_versions(target)
        fingerprint = hashlib.sha256(json.dumps([fingerprint, versions]).encode()).hexdigest()
    else:
        raise HTTPException(status_code=501, detail="Eval suites require a local agent or team")
    return target, fingerprint


def build_posted_suite(
    eval_suite_input: EvalSuiteInput,
    agent_id: Optional[str],
    team_id: Optional[str],
    agents: Optional[List[Union[Agent, RemoteAgent]]],
    teams: Optional[List[Union[Team, RemoteTeam]]],
    stored_target: Optional[Union[Agent, Team]] = None,
) -> EvalSuite:
    """Build the suite posted in a body against a copy of its agent or team"""
    # create_fresh, as for a single eval: one copy for this request, never the shared instance.
    agent: Optional[Agent] = None
    team: Optional[Team] = None
    if isinstance(stored_target, Agent):
        agent = stored_target
    elif isinstance(stored_target, Team):
        team = stored_target
    elif agent_id:
        resolved_agent = get_agent_by_id(agent_id=agent_id, agents=agents, create_fresh=True)
        if resolved_agent is None:
            raise HTTPException(status_code=404, detail=f"Agent with id '{agent_id}' not found")
        if not isinstance(resolved_agent, Agent):
            raise HTTPException(status_code=501, detail="Eval suites are not supported for remote or external agents")
        agent = resolved_agent
    else:
        resolved_team = get_team_by_id(team_id=cast(str, team_id), teams=teams, create_fresh=True)
        if resolved_team is None:
            raise HTTPException(status_code=404, detail=f"Team with id '{team_id}' not found")
        if not isinstance(resolved_team, Team):
            raise HTTPException(status_code=501, detail="Eval suites are not supported for remote teams")
        team = resolved_team
    # A posted case names its judge as text; it is built here, as POST /eval-runs builds its model.
    judge_models: List[Optional[Model]] = []
    for case_input in eval_suite_input.cases:
        judge_model = None
        if case_input.judge_model_id and case_input.judge_model_provider:
            model_string = f"{case_input.judge_model_provider}:{case_input.judge_model_id}"
            try:
                judge_model = get_model(model_string)
            except Exception as e:
                raise HTTPException(status_code=422, detail=f"Invalid judge model '{model_string}': {e}")
        judge_models.append(judge_model)
    cases = tuple(
        Case(
            name=case_input.name,
            input=case_input.input,
            agent=agent,
            team=team,
            judge_model=judge_model,
            tags=tuple(case_input.tags),
            timeout_seconds=case_input.timeout_seconds,
            criteria=case_input.criteria,
            judge_mode=JudgeMode(case_input.judge_mode),
            judge_threshold=case_input.judge_threshold,
            expected_tool_calls=tuple(case_input.expected_tool_calls)
            if case_input.expected_tool_calls is not None
            else None,
            allow_additional_tool_calls=case_input.allow_additional_tool_calls,
            session_id=case_input.session_id,
            session_state=case_input.session_state,
            dependencies=case_input.dependencies,
            metadata=case_input.metadata,
            knowledge_filters=case_input.knowledge_filters,
        )
        for case_input, judge_model in zip(eval_suite_input.cases, judge_models)
    )
    # The posted suite exists for this request only, so it gets a throwaway id.
    return EvalSuite(id=str(uuid4()), name=eval_suite_input.name, cases=cases)


def apply_case_overrides(
    selected: Tuple[Case, ...], overrides: Dict[str, Any], version: Optional[int] = None
) -> Tuple[Case, ...]:
    """Apply the request's overrides to the selected cases"""

    # Runtime-owned metadata keys (version stamp, dispatch lineage) are stripped as on the run routes,
    # so a posted case cannot forge them.
    def metadata(case: Case) -> Optional[Dict[str, Any]]:
        clean = strip_reserved_run_metadata(overrides.get("metadata", case.metadata))
        return {**(clean or {}), COMPONENT_VERSION_METADATA_KEY: version} if version is not None else clean

    return tuple(replace(case, **{**overrides, "metadata": metadata(case)}) for case in selected)


async def astore_eval_suite_run_data(
    db: Union[BaseDb, AsyncBaseDb],
    eval_run_id: str,
    eval_data: Dict[str, Any],
    expected_attempt: Optional[int] = None,
) -> bool:
    """Replace the eval data of a background suite run; a run deleted meanwhile stays deleted.

    With expected_attempt, a database with a fenced eval-row write refuses it when a newer queue attempt owns
    the row, as update_run_in_session fences a queued run: returns False then. Other databases write as before.
    The sweep uses astore_eval_suite_run_data_outcome instead: it needs the typed outcome.
    """
    outcome = await astore_eval_suite_run_data_outcome(db, eval_run_id, eval_data, expected_attempt)
    return outcome in (RunPersistOutcome.UPDATED, RunPersistOutcome.UNAVAILABLE)


async def astore_eval_suite_run_data_outcome(
    db: Union[BaseDb, AsyncBaseDb],
    eval_run_id: str,
    eval_data: Dict[str, Any],
    expected_attempt: Optional[int] = None,
) -> RunPersistOutcome:
    """Replace the eval data of a background suite run and name what happened, as apersist_run_status does."""
    method = getattr(db, "update_eval_run_data_in_attempt", None)
    if callable(method):
        kwargs = dict(eval_run_id=eval_run_id, eval_data=eval_data, expected_attempt=expected_attempt or 0)
        if isinstance(db, AsyncBaseDb):
            outcome = await method(**kwargs)
        else:
            outcome = await asyncio.to_thread(method, **kwargs)
        if outcome in (RunPersistOutcome.STALE_ATTEMPT, RunPersistOutcome.TERMINAL_REFUSED):
            log_warning(
                f"Dropped fenced-out eval run save: eval run {eval_run_id} attempt {expected_attempt} "
                f"({outcome.value}) - a newer attempt or a terminal row owns it"
            )
        return outcome
    current = await aread_eval_suite_run(db, eval_run_id)
    if not current:
        return RunPersistOutcome.MISSING
    conflict = _eval_write_conflict(current["eval_data"], eval_data, expected_attempt or 0)
    if conflict is not None:
        return conflict
    if expected_attempt is not None:
        eval_data = {**eval_data, "queue_attempt": expected_attempt}
    if isinstance(db, AsyncBaseDb):
        await db.update_eval_run_data(eval_run_id=eval_run_id, eval_data=eval_data)
    else:
        db.update_eval_run_data(eval_run_id=eval_run_id, eval_data=eval_data)
    return RunPersistOutcome.UNAVAILABLE


async def aprepare_eval_suite_run(
    db: Union[BaseDb, AsyncBaseDb], running_record: EvalRunRecord, user_id: Optional[str]
) -> None:
    """Store a background suite run as running, owned by its caller"""
    # Written directly, not through async_log_eval: no model call has run yet, so a failed write is
    # answered as an error instead of a 202 for a run nobody can poll.
    if isinstance(db, AsyncBaseDb):
        created = await db.create_eval_run(running_record)
    else:
        created = db.create_eval_run(running_record)
    if created is None:
        raise HTTPException(status_code=500, detail="Could not store the eval suite run")
    if user_id is not None:
        try:
            if isinstance(db, AsyncBaseDb):
                await db.update_eval_run_user_id(eval_run_id=running_record.run_id, user_id=user_id)
            else:
                db.update_eval_run_user_id(eval_run_id=running_record.run_id, user_id=user_id)
        except Exception as e:
            log_error(f"Could not set owner on eval run {running_record.run_id}: {e}")
            raise HTTPException(status_code=500, detail="Could not store the eval suite run")


async def adelete_eval_suite_run(db: Union[BaseDb, AsyncBaseDb], eval_run_id: str) -> None:
    """Remove a background suite run whose row or owner could not be stored, best-effort"""
    with suppress(Exception):
        if isinstance(db, AsyncBaseDb):
            await db.delete_eval_runs(eval_run_ids=[eval_run_id])
        else:
            db.delete_eval_runs(eval_run_ids=[eval_run_id])


async def aprepare_eval_suite_accepted_or_abort(
    queue_worker: Any,
    db: Union[BaseDb, AsyncBaseDb],
    running_record: EvalRunRecord,
    user_id: Optional[str],
    component_id: str,
) -> None:
    """Prepare a queued suite run after its enqueue, as aprepare_accepted_or_abort prepares a queued run: on
    failure the still-waiting ticket is cancelled and the error raised, or, when a worker already claimed it,
    the failure is swallowed, since the worker's claim-time ensure owns the row."""
    try:
        # A worker that already claimed the job wins: its row is never overwritten by this create.
        if await aread_eval_suite_run(db, running_record.run_id) is None:
            await aprepare_eval_suite_run(db, running_record, user_id)
    except Exception as e:
        cancelled = False
        with suppress(Exception):
            cancelled = bool(await queue_worker.store.cancel_job(running_record.run_id))
        if not cancelled:
            log_warning(
                f"Run {running_record.run_id}: accept-time prepare failed ({e}) but the ticket is already "
                "claimed - acknowledging; the worker's claim-time ensure owns the run row"
            )
            return
        # The poll is scoped to the owner, so a run whose owner was not stored could never be read
        # back: it is removed and refused, where the synchronous run keeps it.
        await adelete_eval_suite_run(db, running_record.run_id)
        log_error(f"Run {running_record.run_id}: acceptance aborted - run-row prepare failed ({e}); ticket cancelled")
        raise HTTPException(
            status_code=500,
            detail=f"Run acceptance aborted: the run row could not be prepared ({type(e).__name__}); "
            "the queued job was cancelled and will not execute. Retry the submission.",
        )

    log_info(f"Eval suite queued: {component_id} run={running_record.run_id}")


async def aread_eval_suite_run(
    db: Union[BaseDb, AsyncBaseDb], eval_run_id: str, user_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Read an eval run row as a dict, or None when it is missing or, with user_id, owned by another user."""
    if isinstance(db, AsyncBaseDb):
        eval_run = await db.get_eval_run(eval_run_id=eval_run_id, deserialize=False, user_id=user_id)
    else:
        eval_run = db.get_eval_run(eval_run_id=eval_run_id, deserialize=False, user_id=user_id)
    return cast(Optional[Dict[str, Any]], eval_run)


def valid_baseline(row: Optional[Dict[str, Any]], suite_id: Optional[str]) -> bool:
    return bool(
        row
        and row.get("eval_type") == "suite"
        and (row.get("eval_input") or {}).get("suite_id") == suite_id
        and row["eval_data"]["summary"]["status"] in ("PASS", "FAIL")
    )


def suite_snapshot(
    run_id: str, data: Dict[str, Any], manifest: Optional[Dict[str, Any]], metrics: Sequence[Metric] = ()
) -> Dict[str, Any]:
    """Add the run id, progress, manifest and measurements to the eval data of a suite run"""
    data["id"] = run_id
    data["summary"]["completed"] = sum(not c.get("skipped") for c in data["cases"])
    data["sampled"] = bool((manifest or {}).get("sampled"))
    if metrics:
        # Use the same reducer for checkpoints, resumed runs and final snapshots.
        # Pending cases do not participate in thresholds.
        report = SuiteResult(
            results=[CaseResult._from_dict(row) for row in data["cases"]],
            id=run_id,
            sampled=data["sampled"],
            _metrics=metrics,
        )
        snapshot = report.to_dict()
        for key in ("measurements", "by_tag", "coverage", "spend"):
            data[key] = snapshot[key]
        if data["summary"]["status"] in ("PASS", "FAIL"):
            data["summary"]["status"] = report.status
        else:
            for measurement in data["measurements"]:
                measurement["passed"] = None
    if manifest is not None:
        data["manifest"] = manifest
    return data


def suite_snapshot_or_error(
    run_id: str,
    data: Dict[str, Any],
    manifest: Optional[Dict[str, Any]],
    metrics: Sequence[Metric],
    selected: Tuple[Case, ...],
    finished: List[CaseResult],
) -> Dict[str, Any]:
    """The suite snapshot, or when a custom metric raises, its cases without measurements and PASS or FAIL as ERROR"""
    try:
        return suite_snapshot(run_id, data, manifest, metrics)
    except Exception as e:
        log_warning(f"Could not measure eval suite run {run_id}: {e}")
        if data["summary"]["status"] in ("PASS", "FAIL"):
            data = aborted_eval_suite_data(selected, finished, "ERROR", error=str(e))
        return suite_snapshot(run_id, data, manifest)


def _queue_snapshot(
    job: Dict[str, Any],
    saved: Dict[str, Any],
    status: str,
    error: Optional[str] = None,
    metrics: Sequence[Metric] = (),
) -> Dict[str, Any]:
    """The saved eval data of a queued suite run with another status"""
    data = {**saved, "summary": {**saved["summary"], "status": status}}
    data.pop("error", None)
    if status == "ERROR":
        data["error"] = error
    return suite_snapshot(job["id"], data, data.get("manifest"), metrics)


def _unfinished(selected: Tuple[Case, ...], finished: List[CaseResult]) -> List[Case]:
    """The selected cases without a result, matched by name"""
    done = {result.name for result in finished}
    return [case for case in selected if case.name not in done]


class _LostAttempt(Exception):
    """Stop before starting the next case if this attempt cannot save."""


async def arun_eval_suite_cases(
    selected: Tuple[Case, ...],
    default_timeout: int,
    eval_run_id: str,
    finished: List[CaseResult],
    cancellation_poll_interval: float = 0.5,
    *,
    db: Union[BaseDb, AsyncBaseDb],
    manifest: Optional[Dict[str, Any]],
    metrics: Sequence[Metric] = (),
    holds_lease: Optional[Callable[[], Awaitable[bool]]] = None,
    attempt: Optional[int] = None,
) -> SuiteResult:
    """Run the cases of a suite run, raising RunCancelledException when the run is cancelled"""

    # Each case runs its agent or team under its own run id, so the suite's cancellation is polled while the
    # cases run, as background_run_slot polls it while a run waits for a slot. Each finished case is kept in
    # finished, so a run that stops early keeps them.
    async def checkpoint() -> None:
        if holds_lease and not await holds_lease():
            raise _LostAttempt
        if await ais_cancelled(eval_run_id):
            raise RunCancelledException(eval_run_id)
        data = SuiteResult(results=finished).to_dict()
        data["summary"].update(total=len(selected), status="RUNNING")
        snapshot = suite_snapshot_or_error(eval_run_id, data, manifest, metrics, selected, finished)
        try:
            stored = await astore_eval_suite_run_data(db, eval_run_id, snapshot, attempt)
        except Exception as e:
            # The final write carries every finished case, so a failed checkpoint only delays progress.
            log_warning(f"Could not store the progress of eval suite run {eval_run_id}: {e}")
            return
        if not stored:
            raise _LostAttempt

    # Resume by name so a reordered deployment never repeats a finished case's tools.
    pending = _unfinished(selected, finished)
    if len(finished) + len(pending) != len(selected):
        raise EvalError("Selected cases changed after submission")
    cases_task = asyncio.create_task(
        _arun_selected(pending, results=finished, default_timeout=default_timeout, checkpoint=checkpoint)
    )
    try:
        while True:
            done, _ = await asyncio.wait({cases_task}, timeout=cancellation_poll_interval)
            if cases_task in done:
                return cases_task.result()
            if await ais_cancelled(eval_run_id):
                raise RunCancelledException(eval_run_id)
    except BaseException:
        cases_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await cases_task
        raise


@dataclass
class EvalSuiteProgress:
    """The cases a queued suite run selected and the ones that finished, read when the run stops early"""

    selected: Tuple[Case, ...] = ()
    finished: List[CaseResult] = field(default_factory=list)
    metrics: Sequence[Metric] = ()


async def arun_queued_eval_suite(
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]],
    agents: Optional[List[Union[Agent, RemoteAgent]]],
    teams: Optional[List[Union[Team, RemoteTeam]]],
    eval_suites: Optional[List[EvalSuite]],
    job: Dict[str, Any],
    holds_lease: Callable[[], Awaitable[bool]],
    cancellation_poll_interval: float = 0.5,
    progress: Optional[EvalSuiteProgress] = None,
    *,
    authorization_app: Any = None,
    agent_os: Optional["AgentOS"] = None,
) -> Optional[bool]:
    """Run a background suite run claimed from the durable queue and replace its running row with the result.

    The suite is rebuilt from the ticket, as the worker rebuilds a queued agent run: the registered suite by
    id, or the posted body. Returns True when the row holds a finished result, False when this replica
    cannot reach the suite or its agent or team, and None when the row cannot be ensured or the lease is
    lost; on False and None the claim is left for one that can. A failure raises, so the worker retries it
    or marks the row ERROR, as for a run; a suite the ticket cannot rebuild raises EvalError, and a cancelled
    run raises RunCancelledException.
    """
    payload = job.get("payload") or {}
    # A run deleted while its ticket was claimed is never recreated: the delete registered its cancellation.
    if await ais_cancelled(job["id"]):
        raise RunCancelledException(job["id"])
    try:
        db = cast(Union[BaseDb, AsyncBaseDb], await get_db(dbs, payload.get("db_id"), payload.get("table")))
        eval_run = await aread_eval_suite_run(db, job["id"])
        if eval_run is None and job.get("attempt", 1) > 1:
            # Attempt 1 ensured this row before running, so a row missing on a later attempt was deleted: it is
            # never recreated. The cancelled write comes first, so a read error that reads as a missing row
            # raises here and leaves the claim.
            record_eval_data = payload["record"]["eval_data"]
            await astore_eval_suite_run_data(
                db,
                job["id"],
                {**record_eval_data, "summary": {**record_eval_data["summary"], "status": "CANCELLED"}},
            )
            raise RunCancelledException(job["id"])
        if eval_run is None:
            # The row must exist before the suite runs: the ticket commits the acceptance, but the accepting
            # request's prepare can fail or die between the two writes, as for a queued run. A create that
            # loses to the accepting request's own write is re-read, as an insert-if-absent run row is.
            with suppress(Exception):
                await aprepare_eval_suite_run(db, EvalRunRecord.model_validate(payload["record"]), job.get("user_id"))
            if await ais_cancelled(job["id"]):
                # Deleted while the row was being ensured: the created row is removed, never brought back.
                with suppress(Exception):
                    await adelete_eval_suite_run(db, job["id"])
                raise RunCancelledException(job["id"])
            eval_run = await aread_eval_suite_run(db, job["id"])
        if eval_run is not None and job.get("user_id") is not None and eval_run.get("user_id") != job["user_id"]:
            if eval_run.get("user_id") is not None:
                raise EvalError("Eval run belongs to another user")
            # The poll is scoped to the owner, so a row whose owner write failed on either side is owned here
            # before the suite runs; a failure leaves the claim, never an ownerless run nobody can poll.
            if isinstance(db, AsyncBaseDb):
                await db.update_eval_run_user_id(eval_run_id=job["id"], user_id=job["user_id"])
            else:
                db.update_eval_run_user_id(eval_run_id=job["id"], user_id=job["user_id"])
    except RunCancelledException:
        raise
    except Exception as e:
        log_error(
            f"Job queue: could not ensure the run row for claimed job {job['id']} ({e}); "
            "leaving the claim to go stale so a later attempt can retry"
        )
        return None
    if eval_run is None:
        log_error(
            f"Job queue: could not ensure the run row for claimed job {job['id']}; "
            "leaving the claim to go stale so a later attempt can retry"
        )
        return None
    status = ((eval_run.get("eval_data") or {}).get("summary") or {}).get("status")
    if status in ("PASS", "FAIL"):
        # An earlier attempt stored the result and stopped before settling: it is kept, as a run ticket honors
        # a terminal run row.
        return True
    if status == "CANCELLED":
        # Cancelled after the claim's read or while the ticket waited: it is not run, and its ticket tombstones.
        raise RunCancelledException(job["id"])
    saved = eval_run["eval_data"]
    if not await holds_lease():
        return None
    # Stamp the claim before executing. A requeue keeps the completed cases.
    if status == "ERROR":
        saved = _queue_snapshot(job, saved, "RUNNING")
    if not await astore_eval_suite_run_data(db, job["id"], saved, expected_attempt=job.get("attempt")):
        return None
    stored_target = None
    try:
        if payload.get("suite_id") is not None:
            eval_suite = get_eval_suite_by_id(payload["suite_id"], eval_suites)
            if eval_suite is None:
                return False
            eval_suite = build_registered_suite(eval_suite, agents, teams)
        else:
            eval_suite_input = EvalSuiteInput.model_validate(payload["suite"])
            agent_id = eval_suite_input.cases[0].agent_id or None
            team_id = eval_suite_input.cases[0].team_id or None
            if eval_suite_input.version is not None:
                stored_target, fingerprint = await _aresolve_studio_target(
                    agent_os,
                    agent_id,
                    team_id,
                    eval_suite_input.version,
                    **payload["preview"],
                )
                if fingerprint != payload["fingerprint"]:
                    raise EvalError("Evaluation target changed while queued")
            eval_suite = build_posted_suite(eval_suite_input, agent_id, team_id, agents, teams, stored_target)
    except HTTPException as e:
        if e.status_code == 404 and "preview" not in payload:
            return False
        raise EvalError(e.detail) from e
    except ValueError as e:
        raise EvalError(str(e)) from e
    # A registered suite can be retargeted while the ticket waits. Check the
    # submitting credential against the rebuilt target before executing any case.
    from agno.run.authorization import current_authorization

    authority = current_authorization()
    if authority is not None and authority.context._credential_id:
        from agno.os.authz.run_context import _check_job_credential

        target = eval_suite._target
        component = target.agent or target.team
        assert component is not None
        await _check_job_credential(
            authorization_app,
            authority,
            {"component_type": "agent" if target.agent is not None else "team", "component_id": component.id},
        )
        ctx = replace(authority.context, resource_type=None, resource_id=None, action="write")
        if not await authority.provider.aauthorize_route(ctx, ["evals:write"]):
            raise InputCheckError("Service account no longer authorized to run evals")
    if authority is not None and stored_target is not None:
        # A managed role can change while the ticket waits. Preview is a separate
        # grant from running a published component.
        try:
            await authority.arequire("evals", "write")
            await authority.arequire("agents" if isinstance(stored_target, Agent) else "teams", "run", stored_target.id)
            if payload["preview"]["privileged"] and stored_target._stage == "draft":
                await authority.arequire("agent_os", "admin")
        except PermissionError as exc:
            raise InputCheckError(str(exc)) from exc
    selected = eval_suite._resolve(tag=payload.get("tag"), name=payload.get("case_name"))
    if not selected:
        raise EvalError("No cases match the given tag or name")
    selected = apply_case_overrides(
        selected, payload.get("overrides") or {}, (payload.get("suite") or {}).get("version")
    )
    manifest = suite_manifest(eval_suite, selected) if payload.get("suite_id") is not None else saved.get("manifest")
    if len(selected) < len(eval_suite.cases):
        manifest = {**(manifest or {}), "sampled": True}
    if any(row.get("cancelled") for row in saved.get("cases", [])):
        raise RunCancelledException(job["id"])
    finished = [CaseResult._from_dict(c) for c in saved.get("cases", []) if not c.get("skipped")]
    if progress is not None:
        progress.selected = selected
        progress.finished = finished
        progress.metrics = eval_suite.metrics
    try:
        suite_result = await arun_eval_suite_cases(
            selected,
            payload["default_timeout"],
            job["id"],
            finished,
            cancellation_poll_interval,
            db=db,
            manifest=manifest,
            metrics=eval_suite.metrics,
            holds_lease=holds_lease,
            attempt=job.get("attempt"),
        )
    except _LostAttempt:
        return None
    except RunCancelledException:
        # Cancelled or deleted while its cases ran: the row is marked CANCELLED with the cases that finished, as
        # the in-process run marks it, and a deleted run stays deleted.
        if await holds_lease():
            cancelled = aborted_eval_suite_data(selected, finished, "CANCELLED")
            snapshot = suite_snapshot_or_error(job["id"], cancelled, manifest, eval_suite.metrics, selected, finished)
            with suppress(Exception):
                await astore_eval_suite_run_data(db, job["id"], snapshot, expected_attempt=job.get("attempt"))
        raise
    if not await holds_lease():
        # Another worker owns the ticket now: anything written here would contradict its record.
        return None
    if not await astore_eval_suite_run_data(
        db,
        job["id"],
        suite_snapshot(job["id"], suite_result.to_dict(), manifest, eval_suite.metrics),
        expected_attempt=job.get("attempt"),
    ):
        return None
    return True


def aborted_eval_suite_data(
    selected: Tuple[Case, ...], finished: List[CaseResult], status: str, error: Optional[str] = None
) -> Dict[str, Any]:
    """The eval data of a suite run that stopped early: the cases that finished, then the rest skipped"""
    results = finished + [CaseResult._skipped(case, status) for case in _unfinished(selected, finished)]
    eval_data = SuiteResult(results=results).to_dict()
    eval_data["summary"]["status"] = status
    if error is not None:
        eval_data["error"] = error
    return eval_data


async def aread_queued_eval_suite_status(
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]], job: Dict[str, Any]
) -> Optional[str]:
    """Read the suite status on a queued suite run's row, or None (never raises) when the row cannot be read."""
    payload = job.get("payload") or {}
    try:
        db = cast(Union[BaseDb, AsyncBaseDb], await get_db(dbs, payload.get("db_id"), payload.get("table")))
        eval_run = await aread_eval_suite_run(db, job["id"])
    except Exception:
        return None
    if eval_run is None:
        return None
    return ((eval_run.get("eval_data") or {}).get("summary") or {}).get("status")


async def ais_deleted_queued_eval_suite(
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]], job: Dict[str, Any]
) -> Optional[bool]:
    """Tell whether a queued suite run past its first attempt was deleted: attempt 1 ensured its row, so a row
    missing later was deleted. True when the row is gone, False when it is there, and None (never raises) when
    it cannot be told: the cancelled write comes first, so a read error that reads as a missing row is None."""
    payload = job.get("payload") or {}
    try:
        db = cast(Union[BaseDb, AsyncBaseDb], await get_db(dbs, payload.get("db_id"), payload.get("table")))
        if await aread_eval_suite_run(db, job["id"]) is not None:
            return False
        record_eval_data = payload["record"]["eval_data"]
        await astore_eval_suite_run_data(
            db,
            job["id"],
            {**record_eval_data, "summary": {**record_eval_data["summary"], "status": "CANCELLED"}},
        )
        return True
    except Exception as e:
        log_warning(f"Job queue: run-row error persist failed for job {job.get('id')}: {e}")
        return None


async def afail_queued_eval_suite(
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]],
    job: Dict[str, Any],
    error: str,
    create_missing: bool = False,
    missing_ok: bool = False,
    status: str = "ERROR",
    progress: Optional[EvalSuiteProgress] = None,
) -> bool:
    """Persist ERROR on a queued suite run's row so pollers see it, never a stuck RUNNING.

    Returns True when the row is KNOWN not to be stuck: written now, or already finished. Returns False
    (never raises) when the row could not be read or written - callers must NOT terminalize the queue ticket
    on False, or the row is orphaned RUNNING forever with nothing left to revisit it. A missing row is
    False, since a database read error can read as one, unless create_missing writes it as ERROR from the
    ticket's record, as the sweep settles a run with no row: a create that fails is False too. With
    missing_ok, a missing row is True: a cancelled run's row is gone because the run was deleted. The sweep
    uses afail_queued_eval_suite_outcome instead: it needs the typed outcome (TERMINAL_REFUSED = the suite
    finished, reconcile rather than fail)."""
    outcome = await afail_queued_eval_suite_outcome(dbs, job, error, create_missing, missing_ok, status, progress)
    return outcome is not None


async def afail_queued_eval_suite_outcome(
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]],
    job: Dict[str, Any],
    error: str,
    create_missing: bool = False,
    missing_ok: bool = False,
    status: str = "ERROR",
    progress: Optional[EvalSuiteProgress] = None,
) -> Optional[RunPersistOutcome]:
    """Persist ERROR (or, with status, CANCELLED) on a queued suite run's row and name the outcome, as
    _persist_run_error_outcome does for a run: TERMINAL_REFUSED when the row is already PASS or FAIL,
    STALE_ATTEMPT when a newer attempt owns it, MISSING when a deleted run's row is gone, None when the row
    could not be read or written. A CANCELLED row carries no error, as the in-process run writes it."""
    payload = job.get("payload") or {}
    try:
        db = cast(Union[BaseDb, AsyncBaseDb], await get_db(dbs, payload.get("db_id"), payload.get("table")))
        eval_run = await aread_eval_suite_run(db, job["id"])
        if eval_run is None:
            if missing_ok:
                return RunPersistOutcome.MISSING
            if not create_missing:
                return None
            record = EvalRunRecord.model_validate(payload["record"])
            eval_data = record.eval_data or {}
            record.eval_data = _queue_snapshot(job, eval_data, status, error)
            await aprepare_eval_suite_run(db, record, job.get("user_id"))
            return RunPersistOutcome.UPDATED
        eval_data = eval_run.get("eval_data") or {}
        row_status = (eval_data.get("summary") or {}).get("status")
        if row_status in ("PASS", "FAIL"):
            return RunPersistOutcome.TERMINAL_REFUSED
        if row_status != "RUNNING":
            return RunPersistOutcome.UPDATED
        # Preserve finished cases on worker timeout, including the last result if its write was interrupted.
        if progress is not None and progress.selected:
            partial = aborted_eval_suite_data(progress.selected, progress.finished, status, error)
            eval_data = {**eval_data, **partial}
            eval_data["summary"]["completed"] = len(progress.finished)
        try:
            data = _queue_snapshot(job, eval_data, status, error, progress.metrics if progress is not None else ())
        except Exception as e:
            # A custom metric can raise: the row still ends ERROR with its cases, never a stuck RUNNING.
            log_error(f"Could not measure eval suite run {job['id']}: {e}")
            data = _queue_snapshot(job, eval_data, status, error)
        # A newer attempt that owns the row fences this write out: the row is that attempt's, not stuck.
        return await astore_eval_suite_run_data_outcome(
            db,
            job["id"],
            data,
            expected_attempt=job.get("attempt"),
        )
    except Exception as e:
        log_warning(f"Job queue: run-row error persist failed for job {job.get('id')}: {e}")
        return None
