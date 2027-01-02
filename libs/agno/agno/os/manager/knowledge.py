"""Super Agent manages the shared collections of the running AgentOS."""

import json
from typing import Any, AsyncIterator, Dict, List, Optional, Union
from weakref import ref

from pydantic import ValidationError

from agno.knowledge.ingestion import IngestionReport
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.page import SyncReport
from agno.knowledge.utils import _knowledge_inventory
from agno.os.job_queue import NonRetryableJobError
from agno.os.manager.background_runs import BackgroundRunTools
from agno.os.services.knowledge import _Request, _run_operation, _target
from agno.os.services.knowledge import _validate_discovery as _validate_discovery
from agno.run import RunContext
from agno.run.authorization import current_authorization
from agno.tools.knowledge.management import KnowledgeManagementTools, _error
from agno.utils.live_sequence import LiveSequence
from agno.workflow import HumanReview, OnError, Step, StepInput, StepOutput, Workflow
from agno.workflow.types import StepProgress

_WORKFLOW_ID = "manage-knowledge"


def _inventory(os: Any) -> List[Knowledge]:
    if not os._manager.config.manage_knowledge:
        return []
    live, _ = _knowledge_inventory(os.knowledge_instances)
    return [kb for kb in live.values() if isinstance(kb, Knowledge)]


class _ManagerKnowledgeTools(KnowledgeManagementTools):
    def __init__(self, os: Any, runner: BackgroundRunTools):
        self._server = ref(os)
        self._runner = ref(runner)
        super().__init__(knowledge=LiveSequence(lambda: _inventory(os)))

    def _sync(self, operation: str, ctx: RunContext, knowledge_id: Optional[str], **args: Any) -> str:
        if operation.startswith(("ingest_", "refresh_")):
            # The sync bridge closes its loop as soon as it returns the receipt.
            return _error("Starting a knowledge job requires an asynchronous Super Agent run.")
        return super()._sync(operation, ctx, knowledge_id, **args)

    async def _call(self, operation: str, ctx: RunContext, knowledge_id: Optional[str], **args: Any) -> str:
        from agno.os.auth import _authorization_enforced

        server = self._server()
        runner = self._runner()
        if server is None or runner is None:
            return _error("AgentOS is no longer running")
        if current_authorization() is None and (server.authorization or _authorization_enforced(server._manager_app)):
            raise PermissionError("Knowledge management requires an authorized caller")
        if operation == "remove_content":
            runner._person(ctx, server._manager_app, "remove knowledge content")
        return await super()._call(operation, ctx, knowledge_id, **args)

    async def _operation(
        self, ctx: RunContext, kb: Knowledge, owner: Optional[str], operation: str, options: Dict[str, Any]
    ) -> str:
        runner = self._runner()
        server = self._server()
        if runner is None or server is None:
            raise ValueError("AgentOS is no longer running")
        size = len(options["urls"]) if operation == "ingest_pages" else options.get("max_pages", 0)
        try:
            request = _Request.model_validate(
                dict(
                    knowledge_id=kb.id,
                    expected_target=_target(kb),
                    operation=operation,
                    **{k: v for k, v in options.items() if k != "model"},
                )
            )
        except ValidationError as exc:
            if size:
                self._adjust_ingestion_budget(ctx, kb, -size)
            error = exc.errors()[0]
            field = error["loc"][0] if error["loc"] else "targets"
            return _error(f"Invalid {field}: {error['msg']}")
        receipt = await runner.astart_background_run(
            "workflow",
            _WORKFLOW_ID,
            request.model_dump_json(exclude_none=True),
            _agno_run_context=ctx,
            _agno_team=server.manager,
        )
        result = json.loads(receipt)
        if size and "error" in result and not result.get("started"):
            self._adjust_ingestion_budget(ctx, kb, -size)
        return receipt


def bind_knowledge(os: Any) -> None:
    """Refresh the tool surface after initial discovery and whenever AgentOS resyncs."""
    team = os.manager
    tools = [tool for tool in team.tools or [] if not isinstance(tool, _ManagerKnowledgeTools)]
    if _inventory(os):
        runner = next(tool for tool in tools if isinstance(tool, BackgroundRunTools))
        managed = _ManagerKnowledgeTools(os, runner)
        for tool in os._manager.config.tools:
            names = set(getattr(tool, "functions", ()) or ()) | set(getattr(tool, "async_functions", ()) or ())
            names.add(getattr(tool, "name", None) or getattr(tool, "__name__", None))
            conflicts = names.intersection(managed.functions)
            if conflicts:
                raise ValueError(f"OSManager.tools conflicts with manage_knowledge: {', '.join(sorted(conflicts))}")
        tools.append(managed)
    team.tools = tools


def _output(request: _Request, report: Union[SyncReport, IngestionReport]) -> StepOutput:
    if isinstance(report, SyncReport):
        data = report.model_dump()
        # Discovery outside the requested paths matters only when pruning a full site.
        if (
            request.content_ids
            and report.errors == ("incomplete_discovery",)
            and not (report.failed or report.unknown or report.skipped)
        ):
            data.update(status="completed" if report.updated else "unchanged", warnings=report.errors, errors=[])
        ok = data["status"] != "partial"
    else:
        ok = not report.failed
        data = dict(
            discovered=report.discovered,
            selection=report.selection,
            seconds=report.seconds,
            warnings=report.warnings[:10],
            failed_count=len(report.failed),
            failed=dict(list(report.failed.items())[:25]),
        )
        for field in ("indexed", "updated", "skipped"):
            urls = getattr(report, field)
            data[field] = urls[:25]
            data[field + "_count"] = len(urls)
    data.update(knowledge_id=request.knowledge_id, operation=request.operation, ok=ok)
    summary = json.dumps(data)
    if not ok:
        # The report covers a finished batch. Retry only the failed paths on request.
        raise NonRetryableJobError(summary)
    return StepOutput(content=summary)


def knowledge_workflow(os: Any) -> Workflow:
    """Use the ordinary workflow run route, queue, cancellation and completion reports."""

    async def execute(
        step_input: StepInput, run_context: Optional[RunContext] = None
    ) -> AsyncIterator[Union[StepProgress, StepOutput]]:
        # Workflows can also be run directly. Check the live caller even outside a manager turn.
        from agno.os.auth import _authorization_enforced

        if not os._manager.config.manage_knowledge:
            raise PermissionError("Knowledge management is disabled")
        if run_context is None:
            raise ValueError("Knowledge management requires a workflow run context")
        authority = current_authorization()
        if authority is not None:
            await authority.arequire("knowledge", "write")
        elif os.authorization or (os._manager_app is not None and _authorization_enforced(os._manager_app)):
            raise PermissionError("Knowledge management requires an authorized caller")
        request = _Request.model_validate(step_input.input)
        tools = next((t for t in os.manager.tools if isinstance(t, _ManagerKnowledgeTools)), None)
        if tools is None:
            raise ValueError("No knowledge bases available")
        kb = tools._resolve(request.knowledge_id, request.operation)
        if request.expected_target is not None and request.expected_target != _target(kb):
            raise ValueError("Knowledge source changed after submission. Check the current collection and retry.")
        stream = _run_operation(kb, request, run_context, os.db)
        try:
            async for update in stream:
                if isinstance(update, StepProgress):
                    yield update
                else:
                    yield _output(request, update)
        finally:
            await stream.aclose()

    return Workflow(
        id=_WORKFLOW_ID,
        name="Manage Knowledge",
        db=os.db,
        description="Run shared knowledge operations. Use Super Agent's ingestion and refresh tools to submit work.",
        input_schema=_Request,
        stream_events=True,
        steps=[
            Step(name=_WORKFLOW_ID, executor=execute, max_retries=0, human_review=HumanReview(on_error=OnError.fail))
        ],
    )
