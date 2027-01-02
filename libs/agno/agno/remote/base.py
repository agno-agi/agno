import time
from abc import abstractmethod
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, List, Literal, Optional, Sequence, Tuple, Union

from pydantic import BaseModel

from agno.db.base import SessionType
from agno.media import Audio, File, Image, Video
from agno.models.message import Message
from agno.run.agent import (
    RunCancelledEvent,
    RunCompletedEvent,
    RunErrorEvent,
    RunOutput,
    RunOutputEvent,
    RunPausedEvent,
    RunStartedEvent,
)
from agno.run.base import RunStatus
from agno.run.requirement import RunRequirement
from agno.run.team import BaseTeamRunEvent, TeamRunOutput, TeamRunOutputEvent
from agno.run.team import RunCancelledEvent as TeamRunCancelledEvent
from agno.run.team import RunCompletedEvent as TeamRunCompletedEvent
from agno.run.team import RunErrorEvent as TeamRunErrorEvent
from agno.run.team import RunPausedEvent as TeamRunPausedEvent
from agno.run.team import RunStartedEvent as TeamRunStartedEvent
from agno.run.workflow import WorkflowRunOutput, WorkflowRunOutputEvent
from agno.utils.log import log_warning

if TYPE_CHECKING:
    from fastapi import UploadFile

    from agno.client import AgentOSClient
    from agno.client.a2a import A2AClient
    from agno.client.a2a.schemas import AgentCard
    from agno.os.routers.evals.schemas import EvalSchema
    from agno.os.routers.knowledge.schemas import (
        ConfigResponseSchema,
        ContentResponseSchema,
        ContentStatusResponse,
        VectorSearchResult,
    )
    from agno.os.routers.memory.schemas import OptimizeMemoriesResponse, UserMemorySchema, UserStatsSchema
    from agno.os.routers.metrics.schemas import (
        DayAggregatedMetrics,
        MetricsRefreshResponse,
        MetricsRefreshStatusResponse,
        MetricsResponse,
        OSLatencyMetricsResponse,
        OSMetricsRefreshResponse,
        OSMetricsRefreshStatusResponse,
        OSModelMetricsResponse,
        OSRunMetricsResponse,
        OSSessionMetricsResponse,
        OSTokenMetricsResponse,
        OSUserMetricsResponse,
    )
    from agno.os.routers.traces.schemas import TraceDetail, TraceNode, TraceSessionStats, TraceSummary
    from agno.os.schema import (
        AgentSessionDetailSchema,
        ConfigResponse,
        PaginatedResponse,
        RunSchema,
        RunsPage,
        SessionRunPreviewSchema,
        SessionSchema,
        TeamRunSchema,
        TeamSessionDetailSchema,
        WorkflowRunSchema,
        WorkflowSessionDetailSchema,
    )
    from agno.tools.component import ComponentTool


def take_local_run_options(
    kwargs: Dict[str, Any],
    *,
    dependencies: Optional[Dict[str, Any]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    knowledge_filters: Optional[Any] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[Any]]:
    """Remove the run options that only exist in this process from kwargs bound for a remote AgentOS.

    A RunContext cannot cross the wire, so its dependencies, metadata and knowledge filters fill
    the ones the caller left unset, as they would for a local run. Returns those three values.
    """
    from agno.tools._mocks import active_mocks

    mocks = active_mocks.get()
    if mocks is not None:
        mocks.reject("Cannot propagate evaluation tool mocks to a remote run")
    kwargs.pop("background_tasks", None)
    kwargs.pop("debug_mode", None)
    run_context = kwargs.pop("run_context", None)
    if run_context is None:
        return dependencies, metadata, knowledge_filters
    return (
        dependencies if dependencies is not None else run_context.dependencies,
        metadata if metadata is not None else run_context.metadata,
        knowledge_filters if knowledge_filters is not None else run_context.knowledge_filters,
    )


@dataclass
class RemoteDb:
    id: str
    client: "AgentOSClient"
    session_table_name: Optional[str] = None
    knowledge_table_name: Optional[str] = None
    memory_table_name: Optional[str] = None
    learnings_table_name: Optional[str] = None
    metrics_table_name: Optional[str] = None
    component_metrics_table_name: Optional[str] = None
    eval_table_name: Optional[str] = None
    traces_table_name: Optional[str] = None
    spans_table_name: Optional[str] = None

    @classmethod
    def from_config(
        cls,
        db_id: str,
        client: "AgentOSClient",
        config: "ConfigResponse",
    ) -> Optional["RemoteDb"]:
        """Create a RemoteDb instance from an AgentResponse/TeamResponse/WorkflowResponse and ConfigResponse.

        Args:
            db_id (str): The id of the remote database
            client: The AgentOSClient for remote operations.
            config: The ConfigResponse containing database table information.

        Returns:
            RemoteDb instance if db_id is present, None otherwise.
        """

        session_table_name = None
        knowledge_table_name = None
        memory_table_name = None
        learnings_table_name = None
        component_metrics_table_name = None
        eval_table_name = None
        traces_table_name = None

        if config and config.session and config.session.dbs is not None:
            session_dbs = [db for db in config.session.dbs if db.db_id == db_id]
            session_table_name = session_dbs[0].tables[0] if session_dbs and session_dbs[0].tables else None

        if config and config.knowledge and config.knowledge.dbs is not None:
            knowledge_dbs = [db for db in config.knowledge.dbs if db.db_id == db_id]
            knowledge_table_name = knowledge_dbs[0].tables[0] if knowledge_dbs and knowledge_dbs[0].tables else None

        if config and config.memory and config.memory.dbs is not None:
            memory_dbs = [db for db in config.memory.dbs if db.db_id == db_id]
            memory_table_name = memory_dbs[0].tables[0] if memory_dbs and memory_dbs[0].tables else None

        if config and config.learning and config.learning.dbs is not None:
            learning_dbs = [db for db in config.learning.dbs if db.db_id == db_id]
            learnings_table_name = learning_dbs[0].tables[0] if learning_dbs and learning_dbs[0].tables else None

        if config and config.metrics and config.metrics.dbs is not None:
            metrics_dbs = [db for db in config.metrics.dbs if db.db_id == db_id]
            component_metrics_table_name = metrics_dbs[0].tables[0] if metrics_dbs and metrics_dbs[0].tables else None

        if config and config.evals and config.evals.dbs is not None:
            eval_dbs = [db for db in config.evals.dbs if db.db_id == db_id]
            eval_table_name = eval_dbs[0].tables[0] if eval_dbs and eval_dbs[0].tables else None

        if config and config.traces and config.traces.dbs is not None:
            traces_dbs = [db for db in config.traces.dbs if db.db_id == db_id]
            traces_table_name = traces_dbs[0].tables[0] if traces_dbs and traces_dbs[0].tables else None

        return cls(
            id=db_id,
            client=client,
            session_table_name=session_table_name,
            knowledge_table_name=knowledge_table_name,
            memory_table_name=memory_table_name,
            learnings_table_name=learnings_table_name,
            component_metrics_table_name=component_metrics_table_name,
            eval_table_name=eval_table_name,
            traces_table_name=traces_table_name,
        )

    # SESSIONS
    async def search_sessions(self, **kwargs: Any) -> "PaginatedResponse[SessionSchema]":
        return await self.client.asearch_sessions(**kwargs)

    async def get_sessions(self, **kwargs: Any) -> "PaginatedResponse[SessionSchema]":
        return await self.client.get_sessions(**kwargs)

    async def get_session(
        self, session_id: str, **kwargs: Any
    ) -> Union["AgentSessionDetailSchema", "TeamSessionDetailSchema", "WorkflowSessionDetailSchema"]:
        return await self.client.get_session(session_id, **kwargs)

    async def get_session_runs(
        self, session_id: str, **kwargs: Any
    ) -> Union[
        "List[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]]",
        "RunsPage[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]]",
    ]:
        return await self.client.get_session_runs(session_id, **kwargs)

    async def get_session_run_previews(self, session_id: str, **kwargs: Any) -> List["SessionRunPreviewSchema"]:
        """Run previews from the remote AgentOS, or fetch-then-project when it predates the endpoint."""
        from httpx import HTTPStatusError

        from agno.os.schema import SessionRunPreviewSchema

        try:
            return await self.client.aget_session_run_previews(session_id, **kwargs)
        except HTTPStatusError as e:
            # An older AgentOS has no run-previews route; a missing session 404s again below.
            if e.response.status_code not in (404, 405):
                raise
        runs = await self.client.get_session_runs(session_id, **kwargs)
        return [SessionRunPreviewSchema.from_run(run) for run in runs]

    async def create_session(
        self,
        session_id: Optional[str] = None,
        session_name: Optional[str] = None,
        session_state: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        **kwargs: Any,
    ) -> Union["AgentSessionDetailSchema", "TeamSessionDetailSchema", "WorkflowSessionDetailSchema"]:
        return await self.client.create_session(
            session_id=session_id,
            session_name=session_name,
            session_state=session_state,
            metadata=metadata,
            user_id=user_id,
            agent_id=agent_id,
            team_id=team_id,
            workflow_id=workflow_id,
            **kwargs,
        )

    async def get_session_run(
        self, session_id: str, run_id: str, **kwargs: Any
    ) -> Union["RunSchema", "TeamRunSchema", "WorkflowRunSchema"]:
        return await self.client.get_session_run(session_id, run_id, **kwargs)

    async def rename_session(
        self, session_id: str, session_name: str, **kwargs: Any
    ) -> Union["AgentSessionDetailSchema", "TeamSessionDetailSchema", "WorkflowSessionDetailSchema"]:
        return await self.client.rename_session(session_id, session_name, **kwargs)

    async def update_session(
        self, session_id: str, session_type: Optional[SessionType] = None, **kwargs: Any
    ) -> Union["AgentSessionDetailSchema", "TeamSessionDetailSchema", "WorkflowSessionDetailSchema"]:
        return await self.client.update_session(session_id=session_id, session_type=session_type, **kwargs)

    async def delete_session(self, session_id: str, **kwargs: Any) -> None:
        return await self.client.delete_session(session_id, **kwargs)

    async def delete_sessions(self, session_ids: List[str], session_types: List[SessionType], **kwargs: Any) -> None:
        return await self.client.delete_sessions(session_ids, session_types, **kwargs)

    # MEMORIES
    async def create_memory(self, memory: str, topics: List[str], user_id: str, **kwargs: Any) -> "UserMemorySchema":
        return await self.client.create_memory(memory=memory, topics=topics, user_id=user_id, **kwargs)

    async def delete_memory(self, memory_id: str, **kwargs: Any) -> None:
        return await self.client.delete_memory(memory_id, **kwargs)

    async def delete_memories(self, memory_ids: List[str], **kwargs: Any) -> None:
        return await self.client.delete_memories(memory_ids, **kwargs)

    async def get_memory(self, memory_id: str, **kwargs: Any) -> "UserMemorySchema":
        return await self.client.get_memory(memory_id, **kwargs)

    async def get_memories(self, user_id: Optional[str] = None, **kwargs: Any) -> "PaginatedResponse[UserMemorySchema]":
        return await self.client.list_memories(user_id, **kwargs)

    async def update_memory(self, memory_id: str, **kwargs: Any) -> "UserMemorySchema":
        return await self.client.update_memory(memory_id, **kwargs)

    async def get_user_memory_stats(self, **kwargs: Any) -> "PaginatedResponse[UserStatsSchema]":
        return await self.client.get_user_memory_stats(**kwargs)

    async def optimize_memories(self, **kwargs: Any) -> "OptimizeMemoriesResponse":
        return await self.client.optimize_memories(**kwargs)

    async def get_memory_topics(self, **kwargs: Any) -> List[str]:
        return await self.client.get_memory_topics(**kwargs)

    # TRACES
    async def get_traces(self, **kwargs: Any) -> "PaginatedResponse[TraceSummary]":
        return await self.client.get_traces(**kwargs)

    async def get_trace(self, trace_id: str, **kwargs: Any) -> Union["TraceDetail", "TraceNode"]:
        return await self.client.get_trace(trace_id, **kwargs)

    async def get_trace_session_stats(self, **kwargs: Any) -> "PaginatedResponse[TraceSessionStats]":
        return await self.client.get_trace_session_stats(**kwargs)

    async def search_traces(
        self, **kwargs: Any
    ) -> Union["PaginatedResponse[TraceDetail]", "PaginatedResponse[TraceSessionStats]"]:
        return await self.client.search_traces(**kwargs)

    # EVALS
    async def get_eval_runs(self, **kwargs: Any) -> "PaginatedResponse[EvalSchema]":
        return await self.client.list_eval_runs(**kwargs)

    async def get_eval_run(self, eval_run_id: str, **kwargs: Any) -> "EvalSchema":
        return await self.client.get_eval_run(eval_run_id, **kwargs)

    async def delete_eval_runs(self, eval_run_ids: List[str], **kwargs: Any) -> None:
        return await self.client.delete_eval_runs(eval_run_ids, **kwargs)

    async def update_eval_run(self, eval_run_id: str, **kwargs: Any) -> "EvalSchema":
        return await self.client.update_eval_run(eval_run_id, **kwargs)

    async def create_eval_run(self, **kwargs: Any) -> Optional["EvalSchema"]:
        return await self.client.run_eval(**kwargs)

    async def run_eval_suite(self, suite_id: str, **kwargs: Any) -> "EvalSchema":
        return await self.client.run_eval_suite(suite_id, **kwargs)

    async def run_eval_suite_from_body(self, **kwargs: Any) -> "EvalSchema":
        return await self.client.run_eval_suite_from_body(**kwargs)

    async def cancel_eval_run(self, eval_run_id: str, **kwargs: Any) -> None:
        return await self.client.cancel_eval_run(eval_run_id, **kwargs)

    # METRICS
    async def get_metrics(
        self, starting_date: Optional[date] = None, ending_date: Optional[date] = None, **kwargs: Any
    ) -> "MetricsResponse":
        return await self.client.get_metrics(starting_date=starting_date, ending_date=ending_date, **kwargs)

    async def refresh_metrics(self, **kwargs: Any) -> Union[List["DayAggregatedMetrics"], "MetricsRefreshResponse"]:
        return await self.client.refresh_metrics(**kwargs)

    async def get_metrics_refresh_status(self, **kwargs: Any) -> "MetricsRefreshStatusResponse":
        return await self.client.get_metrics_refresh_status(**kwargs)

    async def get_os_session_metrics(
        self, starting_date: Optional[date] = None, ending_date: Optional[date] = None, **kwargs: Any
    ) -> "OSSessionMetricsResponse":
        return await self.client.get_os_session_metrics(starting_date=starting_date, ending_date=ending_date, **kwargs)

    async def get_os_token_metrics(
        self, starting_date: Optional[date] = None, ending_date: Optional[date] = None, **kwargs: Any
    ) -> "OSTokenMetricsResponse":
        return await self.client.get_os_token_metrics(starting_date=starting_date, ending_date=ending_date, **kwargs)

    async def get_os_user_metrics(
        self, starting_date: Optional[date] = None, ending_date: Optional[date] = None, **kwargs: Any
    ) -> "OSUserMetricsResponse":
        return await self.client.get_os_user_metrics(starting_date=starting_date, ending_date=ending_date, **kwargs)

    async def get_os_model_metrics(
        self, starting_date: Optional[date] = None, ending_date: Optional[date] = None, **kwargs: Any
    ) -> "OSModelMetricsResponse":
        return await self.client.get_os_model_metrics(starting_date=starting_date, ending_date=ending_date, **kwargs)

    async def get_os_run_metrics(
        self, starting_date: Optional[date] = None, ending_date: Optional[date] = None, **kwargs: Any
    ) -> "OSRunMetricsResponse":
        return await self.client.get_os_run_metrics(starting_date=starting_date, ending_date=ending_date, **kwargs)

    async def get_os_latency_metrics(
        self, starting_date: Optional[date] = None, ending_date: Optional[date] = None, **kwargs: Any
    ) -> "OSLatencyMetricsResponse":
        return await self.client.get_os_latency_metrics(starting_date=starting_date, ending_date=ending_date, **kwargs)

    async def refresh_os_metrics(self, **kwargs: Any) -> "OSMetricsRefreshResponse":
        return await self.client.refresh_os_metrics(**kwargs)

    async def get_os_metrics_refresh_status(self, **kwargs: Any) -> "OSMetricsRefreshStatusResponse":
        return await self.client.get_os_metrics_refresh_status(**kwargs)

    # OTHER
    async def migrate_database(self, target_version: Optional[str] = None) -> None:
        """Migrate the database to a target version.

        Args:
            target_version: Target version to migrate to
        """

        return await self.client.migrate_database(self.id, target_version)


@dataclass
class RemoteKnowledge:
    client: "AgentOSClient"
    contents_db: Optional[RemoteDb] = None
    knowledge_id: Optional[str] = None

    def _get_db_id(self) -> Optional[str]:
        return self.contents_db.id if self.contents_db else None

    async def get_config(self, headers: Optional[Dict[str, str]] = None) -> "ConfigResponseSchema":
        return await self.client.get_knowledge_config(db_id=self._get_db_id(), headers=headers)

    async def search_knowledge(self, query: str, **kwargs: Any) -> "PaginatedResponse[VectorSearchResult]":
        return await self.client.search_knowledge(
            query, db_id=self._get_db_id(), knowledge_id=self.knowledge_id, **kwargs
        )

    async def upload_content(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
        url: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        file: Optional[Union[File, "UploadFile"]] = None,
        text_content: Optional[str] = None,
        reader_id: Optional[str] = None,
        chunker: Optional[str] = None,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
        **kwargs: Any,
    ) -> "ContentResponseSchema":
        return await self.client.upload_knowledge_content(
            name=name,
            description=description,
            url=url,
            metadata=metadata,
            file=file,
            text_content=text_content,
            reader_id=reader_id,
            chunker=chunker,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            db_id=self._get_db_id(),
            knowledge_id=self.knowledge_id,
            **kwargs,
        )

    async def update_content(
        self,
        content_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        reader_id: Optional[str] = None,
        **kwargs: Any,
    ) -> "ContentResponseSchema":
        return await self.client.update_knowledge_content(
            content_id=content_id,
            name=name,
            description=description,
            metadata=metadata,
            reader_id=reader_id,
            db_id=self._get_db_id(),
            knowledge_id=self.knowledge_id,
            **kwargs,
        )

    async def get_content(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        **kwargs: Any,
    ) -> "PaginatedResponse[ContentResponseSchema]":
        return await self.client.list_knowledge_content(
            limit=limit,
            page=page,
            sort_by=sort_by,
            sort_order=sort_order,
            db_id=self._get_db_id(),
            knowledge_id=self.knowledge_id,
            **kwargs,
        )

    async def get_content_by_id(self, content_id: str, **kwargs: Any) -> "ContentResponseSchema":
        return await self.client.get_knowledge_content(
            content_id=content_id, db_id=self._get_db_id(), knowledge_id=self.knowledge_id, **kwargs
        )

    async def delete_content_by_id(self, content_id: str, **kwargs: Any) -> None:
        await self.client.delete_knowledge_content(
            content_id=content_id, db_id=self._get_db_id(), knowledge_id=self.knowledge_id, **kwargs
        )

    async def delete_all_content(self, **kwargs: Any) -> None:
        await self.client.delete_all_knowledge_content(
            db_id=self._get_db_id(), knowledge_id=self.knowledge_id, **kwargs
        )

    async def get_content_status(self, content_id: str, **kwargs: Any) -> "ContentStatusResponse":
        return await self.client.get_knowledge_content_status(
            content_id=content_id, db_id=self._get_db_id(), knowledge_id=self.knowledge_id, **kwargs
        )


@dataclass
class BaseRemote:
    # Private cache for OS config with TTL: (config, timestamp)
    _cached_config: Optional[Tuple["ConfigResponse", float]] = field(default=None, init=False, repr=False)
    # Private cache for agent card with TTL: (agent_card, timestamp)
    _cached_agent_card: Optional[Tuple[Optional["AgentCard"], float]] = field(default=None, init=False, repr=False)

    def __init__(
        self,
        base_url: str,
        timeout: float = 60.0,
        protocol: Literal["agentos", "a2a"] = "agentos",
        a2a_protocol: Literal["json-rpc", "rest"] = "rest",
        config_ttl: float = 300.0,
    ):
        """Initialize BaseRemote for remote execution.

        Supports two protocols:
        - "agentos": Agno's proprietary AgentOS REST API (default)
        - "a2a": A2A (Agent-to-Agent) protocol for cross-framework communication

        For local execution, provide agent/team/workflow instances.
        For remote execution, provide base_url.

        Args:
            base_url: Base URL for remote instance (e.g., "http://localhost:7777")
            timeout: Request timeout in seconds (default: 60)
            protocol: Communication protocol - "agentos" (default) or "a2a"
            a2a_protocol: Deprecated. For A2A protocol, the protocol is negotiated from the Agent Card.
            config_ttl: Time-to-live for cached config in seconds (default: 300)
        """
        self.base_url = base_url.rstrip("/")
        self.timeout: float = timeout
        self.protocol = protocol
        self.a2a_protocol = a2a_protocol
        if protocol == "a2a" and a2a_protocol != "rest":
            log_warning(
                "The `a2a_protocol` argument is deprecated and will be removed in a future release. "
                "The protocol is negotiated from the Agent Card instead."
            )
        self.config_ttl: float = config_ttl
        self._cached_config = None
        self._cached_agent_card = None

        self.agentos_client = None
        self.a2a_client = None

        if protocol == "agentos":
            self.agentos_client = self.get_os_client()
        elif protocol == "a2a":
            self.a2a_client = self.get_a2a_client()
        else:
            raise ValueError(f"Invalid protocol: {protocol}")

    def as_tool(
        self,
        name: Optional[str] = None,
        description: Optional[str] = None,
        title: Optional[str] = None,
        annotations: Optional[Dict[str, Any]] = None,
    ) -> "ComponentTool":
        """Publish this remote component as a tool with its own model-facing name,
        description, title, and behaviour annotations, for surfaces that turn components into tools -- today the AgentOS
        MCP server: ``MCPConfig(tools=[remote.as_tool(name=..., description=...)])``.
        Every override is optional. A remote component's id comes from the remote
        deployment, so ``name=`` is how the local deployment renames the published
        tool without touching that id (which remains the continue_run handle and the
        scope segment).

        ``title`` is the human-facing display name; ``annotations`` are MCP behaviour
        hints (``readOnlyHint``, ``destructiveHint``, ``idempotentHint``,
        ``openWorldHint``) merged over the publishing surface's defaults -- see
        :mod:`agno.tools.annotations`.
        """
        from agno.tools.component import ComponentTool

        return ComponentTool(component=self, name=name, description=description, title=title, annotations=annotations)

    def get_os_client(self) -> "AgentOSClient":
        """Get an AgentOSClient for fetching remote configuration.

        This is used internally by AgentOS to fetch configuration from remote
        AgentOS instances when this runner represents a remote resource.

        Returns:
            AgentOSClient: Client configured for this remote resource's base URL
        """
        from agno.client import AgentOSClient

        return AgentOSClient(
            base_url=self.base_url,
            timeout=self.timeout,
        )

    def get_a2a_client(self) -> "A2AClient":
        """Get an A2AClient for A2A protocol communication.

        Returns cached client if available, otherwise creates a new one.
        This method provides lazy initialization of the A2A client.

        Returns:
            A2AClient: Client configured for A2A protocol communication
        """
        from agno.client.a2a import A2AClient

        return A2AClient(
            base_url=self.base_url,
            timeout=int(self.timeout),
        )

    @property
    def _config(self) -> Optional["ConfigResponse"]:
        """Get the OS config from remote, cached with TTL."""
        from agno.os.schema import ConfigResponse

        if self.protocol == "a2a":
            return None

        current_time = time.time()

        # Check if cache is valid
        if self._cached_config is not None:
            config, cached_at = self._cached_config
            if current_time - cached_at < self.config_ttl:
                return config

        # Fetch fresh config
        config: ConfigResponse = self.agentos_client.get_config()  # type: ignore
        self._cached_config = (config, current_time)
        return config

    async def refresh_os_config(self) -> "ConfigResponse":
        """Force refresh the cached OS config."""
        from agno.os.schema import ConfigResponse

        config: ConfigResponse = await self.agentos_client.aget_config()  # type: ignore
        self._cached_config = (config, time.time())
        return config

    def _get_headers(self, auth_token: Optional[str] = None) -> Dict[str, str]:
        """Get headers for HTTP requests.

        Args:
            auth_token: Optional JWT token for authentication

        Returns:
            Dict[str, str]: Headers including Content-Type and optional Authorization
        """
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        return headers

    def _get_auth_headers(self, auth_token: Optional[str] = None) -> Optional[Dict[str, str]]:
        """Get Authorization headers for HTTP requests.

        Args:
            auth_token: Optional JWT token for authentication

        Returns:
            Dict[str, str] with Authorization header if auth_token is provided, None otherwise
        """
        if auth_token:
            return {"Authorization": f"Bearer {auth_token}"}
        return None

    async def _with_run_output(
        self, event_stream: AsyncIterator[Union[RunOutputEvent, TeamRunOutputEvent]]
    ) -> AsyncIterator[Any]:
        """Yield the remote events, then the RunOutput or TeamRunOutput a caller asked for with yield_run_output, when
        the run completes, pauses, fails or is cancelled, as a local agent or team yields it."""
        # The status each event that ends a run leaves it in
        final_statuses = {
            RunCompletedEvent: RunStatus.completed,
            RunPausedEvent: RunStatus.paused,
            RunErrorEvent: RunStatus.error,
            RunCancelledEvent: RunStatus.cancelled,
            TeamRunCompletedEvent: RunStatus.completed,
            TeamRunPausedEvent: RunStatus.paused,
            TeamRunErrorEvent: RunStatus.error,
            TeamRunCancelledEvent: RunStatus.cancelled,
        }
        # The run's own events carry the first event's run_id; a sub-team's or member's events carry their own
        run_id = None
        # The model the run's own started event names, which no event that ends a run carries
        model = model_provider = None
        run_output: Optional[Union[RunOutput, TeamRunOutput]] = None
        try:
            async for event in event_stream:
                if run_output is not None:
                    # The run has ended: read the rest, so the remote finishes writing it
                    if final_statuses.get(type(event)) is not None and event.run_id == run_id:
                        # A cancelled run's tokens arrive in the completed event sent after it; the status stays
                        metrics = getattr(event, "metrics", None)
                        member_responses = getattr(event, "member_responses", None)
                        if metrics is not None:
                            run_output.metrics = metrics
                        if member_responses and isinstance(run_output, TeamRunOutput):
                            run_output.member_responses = member_responses
                    continue
                yield event
                run_id = run_id or event.run_id
                if isinstance(event, (RunStartedEvent, TeamRunStartedEvent)) and event.run_id == run_id:
                    model, model_provider = event.model or None, event.model_provider or None
                status = final_statuses.get(type(event))
                if status is not None and event.run_id == run_id:
                    if isinstance(event, BaseTeamRunEvent):
                        run_output = TeamRunOutput(
                            run_id=event.run_id,
                            session_id=event.session_id,
                            team_id=event.team_id,
                            team_name=event.team_name,
                            model=model,
                            model_provider=model_provider,
                            content=event.content,
                            content_type=getattr(event, "content_type", "str"),
                            tools=getattr(event, "tools", None),
                            requirements=getattr(event, "requirements", None),
                            metrics=getattr(event, "metrics", None),
                            member_responses=getattr(event, "member_responses", None) or [],
                            metadata=getattr(event, "metadata", None),
                            status=status,
                        )
                    else:
                        run_output = RunOutput(
                            run_id=event.run_id,
                            session_id=event.session_id,
                            agent_id=event.agent_id,
                            agent_name=event.agent_name,
                            model=model,
                            model_provider=model_provider,
                            content=event.content,
                            content_type=getattr(event, "content_type", "str"),
                            tools=event.tools,
                            requirements=getattr(event, "requirements", None),
                            metrics=getattr(event, "metrics", None),
                            metadata=getattr(event, "metadata", None),
                            status=status,
                        )
            if run_output is not None:
                yield run_output
        finally:
            # Close the remote stream when the caller stops reading it early
            await event_stream.aclose()  # type: ignore[attr-defined]

    def get_agent_card(self) -> Optional["AgentCard"]:
        """Get agent card for A2A protocol agents, cached with TTL.

        Fetches the agent card from the standard /.well-known/agent-card.json endpoint
        to populate agent metadata (name, description, etc.) for A2A agents.

        Returns None for non-A2A protocols or if the server doesn't support agent cards.
        """
        if self.protocol != "a2a":
            return None

        current_time = time.time()

        # Check if cache is valid
        if self._cached_agent_card is not None:
            agent_card, cached_at = self._cached_agent_card
            if current_time - cached_at < self.config_ttl:
                return agent_card

        try:
            agent_card = self.a2a_client.get_agent_card()  # type: ignore
            self._cached_agent_card = (agent_card, current_time)
            return agent_card
        except Exception:
            self._cached_agent_card = (None, current_time)
            return None

    async def aget_agent_card(self) -> Optional["AgentCard"]:
        """Get agent card for A2A protocol agents, cached with TTL.

        Fetches the agent card from the standard /.well-known/agent-card.json endpoint
        to populate agent metadata (name, description, etc.) for A2A agents.

        Returns None for non-A2A protocols or if the server doesn't support agent cards.
        """
        if self.protocol != "a2a":
            return None

        current_time = time.time()

        # Check if cache is valid
        if self._cached_agent_card is not None:
            agent_card, cached_at = self._cached_agent_card
            if current_time - cached_at < self.config_ttl:
                return agent_card

        try:
            agent_card = await self.a2a_client.aget_agent_card()  # type: ignore
            self._cached_agent_card = (agent_card, current_time)
            return agent_card
        except Exception:
            self._cached_agent_card = (None, current_time)
            return None

    @abstractmethod
    def arun(  # type: ignore
        self,
        input: Union[str, List, Dict, Message, BaseModel, List[Message]],
        *,
        stream: Optional[bool] = None,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
        session_state: Optional[Dict[str, Any]] = None,
        audio: Optional[Sequence[Audio]] = None,
        images: Optional[Sequence[Image]] = None,
        videos: Optional[Sequence[Video]] = None,
        files: Optional[Sequence[File]] = None,
        stream_events: Optional[bool] = None,
        retries: Optional[int] = None,
        knowledge_filters: Optional[Dict[str, Any]] = None,
        add_history_to_context: Optional[bool] = None,
        add_dependencies_to_context: Optional[bool] = None,
        add_session_state_to_context: Optional[bool] = None,
        dependencies: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        auth_token: Optional[str] = None,
        **kwargs: Any,
    ) -> Union[
        RunOutput,
        TeamRunOutput,
        WorkflowRunOutput,
        AsyncIterator[Union[RunOutputEvent, TeamRunOutputEvent, WorkflowRunOutputEvent]],
    ]:
        raise NotImplementedError("arun method must be implemented by the subclass")

    @abstractmethod
    async def acontinue_run(  # type: ignore
        self,
        run_id: str,
        stream: Optional[bool] = None,
        requirements: Optional[List[RunRequirement]] = None,
        user_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> Union[RunOutput, TeamRunOutput, WorkflowRunOutput]:
        raise NotImplementedError("acontinue_run method must be implemented by the subclass")

    @abstractmethod
    async def acancel_run(self, run_id: str, auth_token: Optional[str] = None) -> bool:
        """Cancel ``run_id`` on the remote OS; ``auth_token`` is the caller's bearer,
        forwarded so a protected downstream accepts the call. Surfaces pass it as a
        keyword, so implementations must accept the parameter."""
        raise NotImplementedError("cancel_run method must be implemented by the subclass")
