"""Super Agent manages the shared collections of the running AgentOS."""

import asyncio
import json
from typing import Any, AsyncGenerator, AsyncIterator, Dict, List, Literal, Optional, Union
from weakref import ref

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from agno.exceptions import RunCancelledException
from agno.knowledge._page_knowledge import _PageKnowledge
from agno.knowledge.ingestion import IngestionReport
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.page import PageSyncProgress, SyncReport
from agno.os.job_queue import NonRetryableJobError
from agno.os.manager.background_runs import BackgroundRunTools
from agno.run import RunContext
from agno.run.authorization import current_authorization
from agno.run.cancel import araise_if_cancelled
from agno.run.concurrency import get_worker_ownership
from agno.tools.knowledge.management import KnowledgeManagementTools, _error, _knowledge_id, _ToolInputError
from agno.utils.live_sequence import LiveSequence
from agno.utils.log import log_warning, logger
from agno.utils.string import generate_id
from agno.workflow import HumanReview, OnError, Step, StepInput, StepOutput, Workflow
from agno.workflow.types import StepProgress

_WORKFLOW_ID = "manage-knowledge"


class _Request(BaseModel):
    """A bounded request. Resolve all storage, source and embedding settings on the worker."""

    model_config = ConfigDict(extra="forbid", strict=True)
    knowledge_id: str = Field(min_length=1, max_length=128)
    # An optimistic check only. The worker always resolves the live collection.
    expected_target: Optional[str] = Field(default=None, max_length=36)
    operation: Literal["ingest_url", "ingest_pages", "refresh_content", "refresh_knowledge"]
    url: Optional[str] = Field(default=None, min_length=1, max_length=2048)
    urls: Optional[List[str]] = Field(default=None, min_length=1, max_length=25)
    content_ids: Optional[List[str]] = Field(default=None, min_length=1, max_length=100)
    instructions: Optional[str] = Field(default=None, max_length=2000)
    max_pages: int = Field(default=25, ge=1, le=25)

    @model_validator(mode="after")
    def check_targets(self) -> "_Request":
        for name, operation in (("url", "ingest_url"), ("urls", "ingest_pages"), ("content_ids", "refresh_content")):
            if (getattr(self, name) is not None) != (self.operation == operation):
                raise ValueError("Supply only the targets required by this operation")
        if self.url is not None and not self.url.strip():
            raise ValueError("Supply a public page URL")
        if self.instructions is not None and self.operation != "ingest_url":
            raise ValueError("Instructions require URL selection")
        if len(self.urls or []) > self.max_pages or any(
            not item.strip() or len(item) > 2048 for item in self.urls or self.content_ids or []
        ):
            raise ValueError("Invalid knowledge targets")
        return self


def _target(kb: Knowledge) -> str:
    # The public knowledge ID covers catalog, table and name. Those can
    # stay the same across a deployment that replaces the managed site.
    if isinstance(kb, _PageKnowledge):
        assert kb.page_store is not None
        return generate_id(json.dumps([type(kb).__name__, kb.index_url, kb.public_url, kb.page_store.namespace]))
    return "ordinary"


def _inventory(os: Any) -> List[Knowledge]:
    if not os._manager.config.manage_knowledge:
        return []
    return [kb for kb in os.knowledge_instances if isinstance(kb, Knowledge) and getattr(kb.db, "id", None)]


class _ManagerKnowledgeTools(KnowledgeManagementTools):
    _private_management = True

    def __init__(self, os: Any, runner: BackgroundRunTools):
        from importlib.util import find_spec

        self._server = ref(os)
        self._runner = ref(runner)
        # Site discovery and refresh use the optional website reader. Catalog access,
        # search and confirmed removal do not require its HTML parser.
        website = find_spec("bs4") is not None
        super().__init__(
            knowledge=LiveSequence(lambda: _inventory(os)),
            ingest_url=website,
            refresh=website,
            instructions=None if website else "",
        )

    def _sync(self, operation: str, ctx: RunContext, knowledge_id: Optional[str], **args: Any) -> str:
        if operation.startswith(("ingest_", "refresh_")):
            # The sync bridge closes its loop as soon as it returns the receipt.
            return _error("Starting a knowledge job requires an asynchronous Super Agent run.")
        return super()._sync(operation, ctx, knowledge_id, **args)

    async def _call(self, operation: str, ctx: RunContext, knowledge_id: Optional[str], **args: Any) -> str:
        from agno.os._public_context import _public_request
        from agno.os.auth import _authorization_enforced

        if _public_request.get() is not None:
            raise PermissionError("Public runs cannot manage knowledge.")

        server = self._server()
        runner = self._runner()
        if server is None or runner is None:
            return _error("AgentOS is no longer running")
        if current_authorization() is None and (server.authorization or _authorization_enforced(server._manager_app)):
            raise PermissionError("Knowledge management requires an authorized caller")
        if operation == "remove_content":
            runner._person(ctx, server._manager_app, "remove knowledge content")
        live = server.manager.tools
        if not isinstance(live, list) or not any(
            isinstance(t, _ManagerKnowledgeTools) and operation in t.functions for t in live
        ):
            return _error("Knowledge management is disabled")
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
                    knowledge_id=_knowledge_id(kb),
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


def _application_owns_workflow_id(os: Any) -> bool:
    # The registry reserves IDs across all component types.
    return any(
        component is not os._knowledge_workflow and component.id == _WORKFLOW_ID
        for components in (
            os.agents,
            os.teams,
            os.workflows,
            os.registry.agents,
            os.registry.teams,
            os.registry.workflows,
        )
        for component in components or []
    )


def _bind_workflow(os: Any) -> bool:
    """Never dispatch a built-in operation to an application or Studio workflow."""
    operation = os._knowledge_workflow
    workflows = os.workflows or []
    if _application_owns_workflow_id(os):
        return False
    try:
        if os.db.get_component(_WORKFLOW_ID, include_deleted=True) is not None:
            return False
    except NotImplementedError:
        pass

    if not os._manager.instructions.knowledge_jobs and _WORKFLOW_ID in os.registry.excluded_component_ids:
        return False
    if operation is None:
        operation = knowledge_workflow(os)
        operation.store_events = True
        operation.propagate_run_hooks_in_background(os.run_hooks_in_background)
        os._knowledge_workflow = operation
    os.registry.exclude_components([operation])
    os.workflows = [*workflows, operation]
    return True


def bind_knowledge(os: Any) -> None:
    """Bind only the operations supported by the live inventory. Custom tools take precedence."""
    from agno.os.manager.manager import _tool_names

    team = os.manager
    instructions = os._manager.instructions
    # Leave application tool factories untouched.
    registered = team.tools if isinstance(team.tools, list) else []
    tools = [tool for tool in registered if not isinstance(tool, _ManagerKnowledgeTools)]
    managed = None
    jobs = False
    runner = next((tool for tool in tools if isinstance(tool, BackgroundRunTools)), None)
    if runner is not None and _inventory(os) and not any(isinstance(t, KnowledgeManagementTools) for t in tools):
        try:
            managed = _ManagerKnowledgeTools(os, runner)
        except ValueError as exc:
            # Reject a bad resync so AgentOS can restore the previous inventory and workflow.
            if instructions.knowledge:
                raise
            # On initial discovery an ambiguous catalog must not prevent startup.
            log_warning(f"Skipping Super Agent knowledge management: {exc}")
        if managed is not None:
            if _tool_names(tools).intersection(managed.functions):
                managed = None
            elif any(name.startswith(("ingest_", "refresh_")) for name in managed.functions):
                jobs = _bind_workflow(os)
                if not jobs:
                    managed = None
    if managed is not None:
        tools.append(managed)
    if isinstance(team.tools, list):
        team.tools = tools
    if instructions.knowledge_jobs and not jobs:
        os.registry._excluded_component_ids.discard(_WORKFLOW_ID)
    instructions.knowledge = managed is not None
    instructions.knowledge_jobs = jobs


def _validate_discovery(discovered: int, published: int) -> None:
    if published and discovered * 2 < published:
        raise _ToolInputError(
            "Discovery returned less than half the published pages. Review the source before synchronizing."
        )


async def _save_progress(db: Any, ctx: RunContext, message: str) -> None:
    """Update just the live run. A late snapshot must never replace a result or a newer attempt."""
    update = getattr(db, "update_run_if_matches", None)
    if update is None:
        return
    expected: Dict[str, Any] = {"status": "RUNNING"}
    owner = get_worker_ownership(ctx.run_id)
    if owner is not None:
        if hasattr(db, "update_run_in_session"):
            expected["queue_attempt"] = owner.attempt
        else:
            # SQLite keeps the submitted row pending until the worker saves its result.
            expected["status"] = "PENDING"
    try:
        await asyncio.to_thread(
            update,
            run_id=ctx.run_id,
            session_id=ctx.session_id,
            user_id=ctx.user_id,
            expected=expected,
            fields={"knowledge_progress": message[:512]},
        )
    except Exception as exc:
        log_warning(f"Could not save knowledge progress for {ctx.run_id} ({type(exc).__name__})")


async def _run_operation(
    kb: Knowledge, request: _Request, ctx: RunContext, db: Any
) -> AsyncGenerator[Union[StepProgress, IngestionReport, SyncReport], None]:
    """Sample progress and check cancellation even during a silent fetch or discovery."""
    latest: Optional[StepProgress] = None

    def progress(message: Union[str, PageSyncProgress]) -> None:
        nonlocal latest
        if isinstance(message, str):
            latest = StepProgress(content=message)
        else:
            latest = StepProgress(
                content=f"{message.stage}: {message.processed}/{message.discovered}", data=message.model_dump()
            )

    async def run() -> Union[IngestionReport, SyncReport]:
        if isinstance(kb, _PageKnowledge):
            # Only a full refresh can prune. Exact repairs can tolerate a partial index.
            return await kb.arefresh(
                paths=request.content_ids,
                validate_discovery=_validate_discovery if request.content_ids is None else None,
                on_progress=progress,
            )
        if request.operation.startswith("ingest"):
            return await kb.aingest(
                url=request.url,
                urls=request.urls,
                max_pages=request.max_pages,
                instructions=request.instructions,
                on_progress=progress,
            )
        return await kb.arefresh(content_ids=request.content_ids, on_progress=progress)

    task = asyncio.create_task(run())
    sent = None
    try:
        while not task.done():
            await asyncio.wait({task}, timeout=0.25)
            await araise_if_cancelled(ctx.run_id)
            if latest is not None and latest is not sent:
                sent = latest
                if not task.done() and sent.content:
                    await _save_progress(db, ctx, sent.content)
                yield sent
        try:
            report = await task
        except (RunCancelledException, _ToolInputError):
            raise
        except Exception as exc:
            logger.exception(f"Knowledge operation {request.operation} failed for run {ctx.run_id}")
            raise RuntimeError(f"{request.operation} failed ({type(exc).__name__}). Check the server logs.") from None
        yield report
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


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


class _KnowledgeWorkflow(Workflow):
    """Identify the built-in operation even on a per-run copy."""

    _private_management = True


def knowledge_workflow(os: Any) -> Workflow:
    """Use the ordinary workflow run route, queue, cancellation and completion reports."""

    async def execute(
        step_input: StepInput, run_context: Optional[RunContext] = None
    ) -> AsyncIterator[Union[StepProgress, StepOutput]]:
        # Workflows can also be run directly. Check the live caller even outside a manager turn.
        from agno.os._public_context import _public_request
        from agno.os.auth import _authorization_enforced

        if _public_request.get() is not None:
            raise PermissionError("Public runs cannot manage knowledge.")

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

    return _KnowledgeWorkflow(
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
