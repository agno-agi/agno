import json
import math
from datetime import date
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Sequence, TypeVar, Union, overload
from urllib.parse import quote

from fastapi import UploadFile
from httpx import ConnectError, ConnectTimeout, Headers, Response, TimeoutException
from pydantic import BaseModel, ConfigDict, TypeAdapter

from agno.client._http import follow_redirects, request_sync
from agno.client._polling import Wait, poll, poll_sync
from agno.db.base import SessionType
from agno.db.schemas.evals import EvalFilterType, EvalRunStatus, EvalType
from agno.exceptions import RemoteServerUnavailableError, RunWaitError, RunWaitTimeout
from agno.filters import FilterExpr
from agno.media import Audio, File, Image, Video
from agno.media import File as MediaFile
from agno.models.response import ToolExecution
from agno.os.routers.agents.schema import AgentResponse
from agno.os.routers.evals.schemas import (
    DeleteEvalRunsRequest,
    EvalRunInput,
    EvalSchema,
    EvalSuiteCaseInput,
    EvalSuiteInput,
    EvalSuiteRunInput,
    EvalSuiteSchema,
    SavedEvalSuite,
    SavedEvalSuiteDefinition,
    SavedEvalSuiteRunInput,
    SavedEvalSuiteSummary,
    SuiteComparison,
    UpdateEvalRunRequest,
)
from agno.os.routers.knowledge.refresh_schemas import (
    CollectionStatus,
    RefreshPreview,
    RefreshReceipt,
    RefreshRequest,
    RefreshRun,
)
from agno.os.routers.knowledge.schemas import (
    ConfigResponseSchema as KnowledgeConfigResponse,
)
from agno.os.routers.knowledge.schemas import (
    ContentResponseSchema,
    ContentStatusResponse,
    VectorSearchResult,
)
from agno.os.routers.memory.schemas import (
    DeleteMemoriesRequest,
    OptimizeMemoriesRequest,
    OptimizeMemoriesResponse,
    UserMemoryCreateSchema,
    UserMemorySchema,
    UserStatsSchema,
)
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
from agno.os.routers.teams.schema import TeamResponse
from agno.os.routers.traces.schemas import (
    TraceDetail,
    TraceNode,
    TraceSearchGroupBy,
    TraceSessionStats,
    TraceSummary,
)
from agno.os.routers.workflows.schema import WorkflowResponse
from agno.os.schema import (
    AgentSessionDetailSchema,
    AgentSummaryResponse,
    ConfigResponse,
    CreateSessionRequest,
    DeleteSessionRequest,
    PaginatedResponse,
    PaginationInfo,
    RunSchema,
    RunsPage,
    RunsPageInfo,
    SessionRunPreviewSchema,
    SessionSchema,
    TeamRunSchema,
    TeamSessionDetailSchema,
    TeamSummaryResponse,
    UpdateSessionRequest,
    WorkflowRunSchema,
    WorkflowSessionDetailSchema,
    WorkflowSummaryResponse,
)
from agno.run.agent import RunOutput, RunOutputEvent, run_output_event_from_dict
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput, TeamRunOutputEvent, team_run_output_event_from_dict
from agno.run.workflow import WorkflowRunOutput, WorkflowRunOutputEvent, workflow_run_output_event_from_dict
from agno.utils.http import get_default_async_client, get_default_sync_client
from agno.utils.log import log_warning
from agno.utils.serialize import json_serializer


def _form_json_default(obj: Any) -> Any:
    if isinstance(obj, FilterExpr):
        return obj.to_dict()
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    return json_serializer(obj)


def _encode_form_fields(kwargs: Dict[str, Any]) -> Dict[str, Any]:
    """Encode extra run fields for a multipart form, in the shapes the AgentOS run routes parse."""
    fields: Dict[str, Any] = {}
    for key, value in kwargs.items():
        if value is None:
            continue
        if isinstance(value, (str, bytes, bool, int, float)):
            fields[key] = value
        elif isinstance(value, type) and issubclass(value, BaseModel):
            fields[key] = json.dumps(value.model_json_schema())
        elif isinstance(value, (dict, list, tuple, FilterExpr, BaseModel)):
            fields[key] = json.dumps(value, default=_form_json_default)
        else:
            log_warning(f"Not sending '{key}' to the remote AgentOS: {type(value).__name__} has no form encoding")
    return fields


_RunMessage = Union[str, Dict[Any, Any], BaseModel]
# Keep non-finite numbers visible to the JSON check instead of silently sending null.
_message_dict: TypeAdapter[Dict[Any, Any]] = TypeAdapter(
    Dict[Any, Any], config=ConfigDict(ser_json_inf_nan="constants")
)


def _check_message_keys(pairs: List[tuple[str, Any]]) -> None:
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Cannot serialize message with duplicate JSON keys")


def _reject_nonfinite(value: str) -> None:
    raise ValueError(f"Cannot serialize message with non-finite number {value}")


def _lost_number(value: Any, sent: Any) -> bool:
    """True if a NaN or infinity in value was sent as null."""
    if isinstance(value, float):
        return sent is None and not math.isfinite(value)
    if isinstance(value, dict) and isinstance(sent, dict):
        return any(map(_lost_number, value.values(), sent.values()))
    if isinstance(value, (list, tuple, set, frozenset)) and isinstance(sent, list):
        return any(map(_lost_number, value, sent))
    return False


def _encode_message(message: _RunMessage) -> str:
    if isinstance(message, str):
        return message
    if not isinstance(message, (dict, BaseModel)):
        raise TypeError("message must be a string, dictionary or Pydantic model")
    try:
        # Send the keys the input schema accepts: aliases, without computed fields.
        encoded = (
            message.model_dump_json(by_alias=True, round_trip=True)
            if isinstance(message, BaseModel)
            else _message_dict.dump_json(message, by_alias=True, round_trip=True).decode()
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("Could not serialize message as JSON") from exc
    # Check the serialized keys, including those produced by nested models and custom serializers.
    json.loads(encoded, object_pairs_hook=_check_message_keys, parse_constant=_reject_nonfinite)
    # A model's own JSON settings can turn a non-finite number into null.
    if "null" in encoded:
        value = (
            message.model_dump(by_alias=True, round_trip=True)
            if isinstance(message, BaseModel)
            else _message_dict.dump_python(message, by_alias=True, round_trip=True)
        )
        if _lost_number(value, json.loads(encoded)):
            raise ValueError("Cannot serialize message with non-finite number")
    return encoded


def _run_form(
    message: _RunMessage,
    session_id: Optional[str],
    user_id: Optional[str],
    images: Optional[Sequence[Image]],
    audio: Optional[Sequence[Audio]],
    videos: Optional[Sequence[Video]],
    files: Optional[Sequence[MediaFile]],
    kwargs: Dict[str, Any],
    *,
    stream: bool = False,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {"message": _encode_message(message), "stream": "true" if stream else "false"}
    if session_id is not None:
        data["session_id"] = session_id
    if user_id is not None:
        data["user_id"] = user_id
    if images:
        data["images"] = json.dumps([img.to_dict() for img in images])
    if audio:
        data["audio"] = json.dumps([a.to_dict() for a in audio])
    if videos:
        data["videos"] = json.dumps([v.to_dict() for v in videos])
    if files:
        # Sent as "input_files" because the run endpoints already use the "files"
        # field for multipart uploads (List[UploadFile]).
        data["input_files"] = json.dumps([f.to_dict() for f in files])

    data.update(_encode_form_fields(kwargs))

    return {k: v for k, v in data.items() if v is not None}


_Run = TypeVar("_Run", RunOutput, TeamRunOutput, WorkflowRunOutput)


def _identifier(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or value in (".", ".."):
        raise ValueError(f"Missing or invalid {name}")
    return value


def _segment(value: str, name: str) -> str:
    return quote(_identifier(value, name), safe="")


def _saved_suite_params(**params: Any) -> Dict[str, Any]:
    return {key: value for key, value in params.items() if value is not None}


def _edit_form(message: str, session_id: Optional[str]) -> Dict[str, Any]:
    return {"message": message, "session_id": session_id} if session_id else {"message": message}


def _run_result(data: Any, parse: Callable[[Dict[str, Any]], _Run], expected: Optional[tuple[str, str]] = None) -> _Run:
    if not isinstance(data, dict):
        raise ValueError("Expected an AgentOS run object")
    ids = (_identifier(data.get("run_id"), "run_id"), _identifier(data.get("session_id"), "session_id"))
    if expected is not None and ids != expected:
        raise ValueError("AgentOS returned a different run_id or session_id")
    # Historical deserializers default missing statuses and may unwrap a nested run.
    # Check both the wire fields and the object the caller will actually receive.
    try:
        status = RunStatus(data.get("status"))
    except ValueError as exc:
        raise ValueError(f"Missing or unknown run status: {data.get('status')!r}") from exc
    if "run" in data:
        raise ValueError("Unexpected nested run in AgentOS response")
    run = parse(data)
    if (run.run_id, run.session_id) != ids or run.status is not status:
        raise ValueError("Deserialized run does not match the AgentOS response")
    return run


def _refresh_result(data: Any, run_id: str) -> RefreshRun:
    run = RefreshRun.model_validate(data)
    if run.run_id != run_id:
        raise ValueError("AgentOS returned a different refresh run_id")
    return run


def _stopped(run: Union[RunOutput, TeamRunOutput, WorkflowRunOutput]) -> bool:
    return run.status not in (RunStatus.pending, RunStatus.running)


def _ready(response: Response) -> bool:
    response.raise_for_status()
    if response.status_code == 204:
        return True
    if response.status_code != 200:
        return False
    if "json" in response.headers.get("content-type", ""):
        body = response.json()
        if isinstance(body, dict):
            if "ready" in body:
                return body["ready"] is True
            return str(body.get("status")).lower() in ("ok", "healthy", "ready")
    return response.text.strip().lower() in ("", "ok", "ready", "healthy")


class AgentOSClient:
    """Client for interacting with AgentOS API endpoints.

    Attributes:
        base_url: Base URL of the AgentOS instance
        timeout: Request timeout in seconds
    """

    def __init__(
        self,
        base_url: str,
        timeout: float = 60.0,
        headers: Optional[Dict[str, str]] = None,
    ):
        """Initialize AgentOSClient.

        Args:
            base_url: Base URL of the AgentOS instance (e.g., "http://localhost:7777")
            timeout: Request timeout in seconds (default: 60.0)
            headers: Default HTTP headers. Request headers override these case-insensitively.
        """
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._headers = Headers(headers)

    def _request_headers(self, headers: Optional[Dict[str, str]]) -> Headers:
        merged = self._headers.copy()
        if headers:
            merged.update(headers)
        return merged

    def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        as_form: bool = False,
        deadline: Optional[float] = None,
        redirect: bool = True,
    ) -> Any:
        """Execute synchronous HTTP request.

        Args:
            method: HTTP method (GET, POST, PATCH, DELETE)
            endpoint: API endpoint path (without base URL)
            data: Request body data (optional)
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)
            as_form: If True, send data as form data instead of JSON

        Returns:
            Parsed JSON response, or None for empty responses

        Raises:
            RemoteServerUnavailableError: When the remote server is unavailable
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        url = f"{self.base_url}{endpoint}"

        kwargs: Dict[str, Any] = {"headers": self._request_headers(headers)}
        if data is not None:
            if as_form:
                kwargs["data"] = data
            else:
                kwargs["json"] = data
        if params is not None:
            kwargs["params"] = params

        sync_client = get_default_sync_client()

        try:
            response = request_sync(
                sync_client, method, url, self.timeout, deadline=deadline, redirect=redirect, **kwargs
            )
            response.raise_for_status()

            # Return None for empty responses (204 No Content, etc.)
            if not response.content:
                return None
            return response.json()
        except (ConnectError, ConnectTimeout) as e:
            raise RemoteServerUnavailableError(
                message=f"Failed to connect to remote server at {self.base_url}",
                base_url=self.base_url,
                original_error=e,
            ) from e
        except TimeoutException as e:
            raise RemoteServerUnavailableError(
                message=f"Request to remote server at {self.base_url} timed out after {self.timeout} seconds.",
                base_url=self.base_url,
                original_error=e,
            ) from e

    async def _arequest(
        self,
        method: str,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        as_form: bool = False,
        redirect: bool = True,
    ) -> Any:
        """Execute asynchronous HTTP request.

        Args:
            method: HTTP method (GET, POST, PATCH, DELETE)
            endpoint: API endpoint path (without base URL)
            data: Request body data (optional)
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)
            as_form: If True, send data as form data instead of JSON

        Returns:
            Parsed JSON response, or None for empty responses

        Raises:
            RemoteServerUnavailableError: When the remote server is unavailable
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        url = f"{self.base_url}{endpoint}"

        kwargs: Dict[str, Any] = {"headers": self._request_headers(headers)}
        if data is not None:
            if as_form:
                kwargs["data"] = data
            else:
                kwargs["json"] = data
        if params is not None:
            kwargs["params"] = params

        async_client = get_default_async_client()

        try:
            response = await async_client.request(method, url, timeout=self.timeout, follow_redirects=False, **kwargs)
            # Never replay a background submission, even for a same-origin 307.
            if redirect and not (as_form and data and data.get("background") is True):
                response = await follow_redirects(async_client, response)
            response.raise_for_status()

            # Return None for empty responses (204 No Content, etc.)
            if not response.content:
                return None
            return response.json()
        except (ConnectError, ConnectTimeout) as e:
            raise RemoteServerUnavailableError(
                message=f"Failed to connect to remote server at {self.base_url}",
                base_url=self.base_url,
                original_error=e,
            ) from e
        except TimeoutException as e:
            raise RemoteServerUnavailableError(
                message=f"Request to remote server at {self.base_url} timed out after {self.timeout} seconds",
                base_url=self.base_url,
                original_error=e,
            ) from e

    def _get(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        """Execute synchronous GET request.

        Args:
            endpoint: API endpoint path (without base URL)
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)

        Returns:
            Parsed JSON response

        Raises:
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        return self._request("GET", endpoint, params=params, headers=headers)

    async def _aget(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        """Execute asynchronous GET request.

        Args:
            endpoint: API endpoint path (without base URL)
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)

        Returns:
            Parsed JSON response

        Raises:
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        return await self._arequest("GET", endpoint, params=params, headers=headers)

    async def _apost(
        self,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        as_form: bool = False,
    ) -> Any:
        """Execute asynchronous POST request.

        Args:
            endpoint: API endpoint path (without base URL)
            data: Request body data (optional)
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)
            as_form: If True, send data as form data instead of JSON

        Returns:
            Parsed JSON response

        Raises:
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        return await self._arequest("POST", endpoint, data=data, params=params, headers=headers, as_form=as_form)

    async def _apatch(
        self,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        """Execute asynchronous PATCH request.

        Args:
            endpoint: API endpoint path (without base URL)
            data: Request body data
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)

        Returns:
            Parsed JSON response

        Raises:
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        return await self._arequest("PATCH", endpoint, data=data, params=params, headers=headers)

    async def _adelete(
        self,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Execute asynchronous DELETE request.

        Args:
            endpoint: API endpoint path (without base URL)
            data: Optional request body data
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        await self._arequest("DELETE", endpoint, data=data, params=params, headers=headers)

    async def _astream_post_form_data(
        self,
        endpoint: str,
        data: Dict[str, Any],
        headers: Optional[Dict[str, str]] = None,
    ) -> AsyncIterator[str]:
        """Stream POST request with form data.

        Args:
            endpoint: API endpoint path (without base URL)
            data: Form data dictionary
            headers: HTTP headers to include in the request (optional)

        Yields:
            str: Lines from the streaming response

        Raises:
            RemoteServerUnavailableError: When the remote server is unavailable
        """
        url = f"{self.base_url}{endpoint}"
        async_client = get_default_async_client()

        try:
            async with async_client.stream(
                "POST",
                url,
                data=data,
                timeout=self.timeout,
                headers=self._request_headers(headers),
                follow_redirects=False,
            ) as response:
                stream = await follow_redirects(async_client, response, stream=True)
                try:
                    stream.raise_for_status()
                    async for line in stream.aiter_lines():
                        yield line
                finally:
                    await stream.aclose()
        except (ConnectError, ConnectTimeout) as e:
            raise RemoteServerUnavailableError(
                message=f"Failed to connect to remote server at {self.base_url}",
                base_url=self.base_url,
                original_error=e,
            ) from e
        except TimeoutException as e:
            raise RemoteServerUnavailableError(
                message=f"Request to remote server at {self.base_url} timed out after {self.timeout} seconds",
                base_url=self.base_url,
                original_error=e,
            ) from e

    async def _parse_sse_events(
        self,
        raw_stream: AsyncIterator[str],
        event_parser: Callable[[dict], Any],
    ) -> AsyncIterator[Any]:
        """Parse SSE stream into typed event objects.

        Args:
            raw_stream: Raw SSE lines from streaming response
            event_parser: Function to parse event dict into typed object

        Yields:
            Parsed event objects
        """
        from agno.utils.log import logger

        async for line in raw_stream:
            # Skip empty lines and comments (SSE protocol)
            if not line or line.startswith(":"):
                continue

            # Parse SSE data lines
            if line.startswith("data: "):
                try:
                    # Extract and parse JSON payload
                    json_str = line[6:]  # Remove "data: " prefix
                    event_dict = json.loads(json_str)

                    # Parse into typed event using provided factory
                    event = event_parser(event_dict)
                    yield event

                except json.JSONDecodeError:
                    logger.exception(f"Failed to parse SSE JSON: {line[:100]}...")
                    continue  # Skip bad events, continue stream

                except ValueError:
                    logger.exception(f"Unknown event type: {line[:100]}...")
                    continue  # Skip unknown events, continue stream

    def _health_url(self, path: str, timeout: float) -> str:
        if timeout is None:
            raise ValueError("timeout must be a positive finite number of seconds")
        if (
            not isinstance(path, str)
            or not path.startswith("/")
            or path.startswith("//")
            or "\\" in path
            or "#" in path
        ):
            raise ValueError("Use an absolute path on this AgentOS, such as /health")
        return self.base_url + path

    async def wait_until_ready(
        self,
        path: str = "/health",
        timeout: float = 60,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Wait for a healthy response at path, e.g. /readyz. Never fall back to another endpoint.

        timeout and poll_interval are in seconds. Permanent HTTP errors propagate immediately.
        Raises TimeoutError if the endpoint stays unavailable.
        """
        url = self._health_url(path, timeout)

        async def check() -> bool:
            response = await get_default_async_client().get(
                url, timeout=self.timeout, headers=self._request_headers(headers), follow_redirects=False
            )
            return _ready(response)

        await poll(
            check,
            bool,
            Wait(timeout, poll_interval),
            TimeoutError(f"Timed out waiting for {path} after {timeout}s"),
        )

    def wait_until_ready_sync(
        self,
        path: str = "/health",
        timeout: float = 60,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Blocking equivalent of wait_until_ready."""
        url = self._health_url(path, timeout)

        def check(deadline: Optional[float]) -> bool:
            response = request_sync(
                get_default_sync_client(),
                "GET",
                url,
                self.timeout,
                deadline=deadline,
                headers=self._request_headers(headers),
                redirect=False,
            )
            return _ready(response)

        poll_sync(
            check,
            bool,
            Wait(timeout, poll_interval),
            TimeoutError(f"Timed out waiting for {path} after {timeout}s"),
        )

    async def _submit_run(
        self,
        endpoint: str,
        data: Dict[str, Any],
        headers: Optional[Dict[str, str]],
        parse: Callable[[Dict[str, Any]], _Run],
        background: Union[bool, Wait],
    ) -> _Run:
        # Older clients also supplied form strings like "true" and "false" through **kwargs.
        if background is not None and not isinstance(background, (bool, Wait)):
            background = TypeAdapter(bool).validate_python(background)
        if background:
            data["background"] = True
        if isinstance(background, Wait):
            data["stream"] = "false"
        response = await self._apost(endpoint, data, headers=headers, as_form=True)
        if not background:
            return parse(response)
        ticket = _run_result(response, parse)
        if not isinstance(background, Wait):
            return ticket
        # Even a terminal idempotency replay may only contain an acceptance ticket.
        assert ticket.run_id and ticket.session_id
        try:
            return await self._wait_for_run(endpoint, ticket.run_id, ticket.session_id, headers, parse, background)
        except RunWaitTimeout:
            raise
        except Exception as exc:
            raise RunWaitError(ticket.run_id, ticket.session_id, str(exc)) from exc

    async def _get_run(
        self,
        endpoint: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]],
        parse: Callable[[Dict[str, Any]], _Run],
    ) -> _Run:
        url = f"{endpoint}/{_segment(run_id, 'run_id')}"
        data = await self._aget(url, params={"session_id": _identifier(session_id, "session_id")}, headers=headers)
        return _run_result(data, parse, (run_id, session_id))

    def _get_run_sync(
        self,
        endpoint: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]],
        parse: Callable[[Dict[str, Any]], _Run],
        deadline: Optional[float] = None,
    ) -> _Run:
        url = f"{endpoint}/{_segment(run_id, 'run_id')}"
        data = self._request(
            "GET", url, params={"session_id": _identifier(session_id, "session_id")}, headers=headers, deadline=deadline
        )
        return _run_result(data, parse, (run_id, session_id))

    async def _wait_for_run(
        self,
        endpoint: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]],
        parse: Callable[[Dict[str, Any]], _Run],
        wait: Wait,
    ) -> _Run:
        return await poll(
            lambda: self._get_run(endpoint, run_id, session_id, headers, parse),
            _stopped,
            wait,
            RunWaitTimeout(run_id, session_id, wait.timeout),
            max_retries=3 if wait.timeout is None else None,
        )

    def _wait_for_run_sync(
        self,
        endpoint: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]],
        parse: Callable[[Dict[str, Any]], _Run],
        wait: Wait,
    ) -> _Run:
        return poll_sync(
            lambda deadline: self._get_run_sync(endpoint, run_id, session_id, headers, parse, deadline),
            _stopped,
            wait,
            RunWaitTimeout(run_id, session_id, wait.timeout),
            max_retries=3 if wait.timeout is None else None,
        )

    # Discovery & Configuration Operations

    def get_config(self, headers: Optional[Dict[str, str]] = None) -> ConfigResponse:
        """Get AgentOS configuration and metadata.

        Returns comprehensive OS configuration including:
        - OS metadata (id, description, version)
        - List of available agents
        - List of available teams
        - List of available workflows
        - Interface configurations
        - Knowledge, evals, and metrics settings

        Args:
            headers: HTTP headers to include in the request (optional)

        Returns:
            ConfigResponse: Complete OS configuration

        We need this sync version so it can be used for other sync use-cases upstream
        """
        data = self._get("/config", headers=headers)
        return ConfigResponse.model_validate(data)

    async def aget_config(self, headers: Optional[Dict[str, str]] = None) -> ConfigResponse:
        """Get AgentOS configuration and metadata.

        Returns comprehensive OS configuration including:
        - OS metadata (id, description, version)
        - List of available agents
        - List of available teams
        - List of available workflows
        - Interface configurations
        - Knowledge, evals, and metrics settings

        Args:
            headers: HTTP headers to include in the request (optional)

        Returns:
            ConfigResponse: Complete OS configuration

        Raises:
            HTTPStatusError: On HTTP errors
        """
        data = await self._aget("/config", headers=headers)
        return ConfigResponse.model_validate(data)

    async def migrate_database(
        self, db_id: str, target_version: Optional[str] = None, headers: Optional[Dict[str, str]] = None
    ) -> None:
        """Migrate a database to a target version.

        Args:
            db_id: ID of the database to migrate
            target_version: Target version to migrate to
            headers: HTTP headers to include in the request (optional)
        """
        return await self._apost(
            f"/databases/{db_id}/migrate", data={"target_version": target_version}, headers=headers
        )

    async def list_agents(self, headers: Optional[Dict[str, str]] = None) -> List[AgentSummaryResponse]:
        """List all agents configured in the AgentOS instance.

        Returns summary information for each agent including:
        - Agent ID, name, description
        - Model configuration
        - Basic settings

        Args:
            headers: HTTP headers to include in the request (optional)

        Returns:
            List[AgentSummaryResponse]: List of agent summaries

        Raises:
            HTTPStatusError: On HTTP errors
        """
        data = await self._aget("/agents", headers=headers)
        return [AgentSummaryResponse.model_validate(item) for item in data]

    def get_agent(self, agent_id: str, headers: Optional[Dict[str, str]] = None) -> AgentResponse:
        """Get detailed configuration for a specific agent.

        Args:
            agent_id: ID of the agent to retrieve
            headers: HTTP headers to include in the request (optional)

        Returns:
            AgentResponse: Detailed agent configuration

        Raises:
            HTTPStatusError: On HTTP errors (404 if agent not found)
        """
        data = self._get(f"/agents/{agent_id}", headers=headers)
        return AgentResponse.model_validate(data)

    async def aget_agent(self, agent_id: str, headers: Optional[Dict[str, str]] = None) -> AgentResponse:
        """Get detailed configuration for a specific agent.

        Args:
            agent_id: ID of the agent to retrieve
            headers: HTTP headers to include in the request (optional)

        Returns:
            AgentResponse: Detailed agent configuration

        Raises:
            HTTPStatusError: On HTTP errors (404 if agent not found)
        """
        data = await self._aget(f"/agents/{agent_id}", headers=headers)
        return AgentResponse.model_validate(data)

    async def run_agent(
        self,
        agent_id: str,
        message: _RunMessage,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        images: Optional[Sequence[Image]] = None,
        audio: Optional[Sequence[Audio]] = None,
        videos: Optional[Sequence[Video]] = None,
        files: Optional[Sequence[MediaFile]] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        background: Union[bool, Wait] = False,
        **kwargs: Any,
    ) -> RunOutput:
        """Execute an agent run.

        Args:
            agent_id: ID of the agent to run
            message: Text sent unchanged, or a dictionary or Pydantic model sent as JSON.
            session_id: Optional session ID for context
            user_id: Optional user ID
            images: Optional list of Image objects
            audio: Optional list of Audio objects
            videos: Optional list of Video objects
            files: Optional list of MediaFile objects
            headers: HTTP headers to include in the request (optional)
            background: True returns the accepted run immediately. Wait(timeout=300) submits
                once and polls for up to 300 seconds until the run stops or pauses.
                Timing out or cancelling the wait leaves the server run alone.
            **kwargs: Additional parameters passed to the agent run, such as:
                - session_state: Dict for session state
                - dependencies: Dict for dependencies
                - metadata: Dict for metadata
                - knowledge_filters: Filters for knowledge search
                - output_schema: JSON schema for structured output

        Returns:
            RunOutput: The run response

        Raises:
            HTTPStatusError: On HTTP errors
            RunWaitError: Polling failed or expired (RunWaitTimeout) after the run was accepted.
                Resume with the run_id and session_id on the error.
            ValueError: Unserializable message, invalid polling options or malformed background response.
        """
        endpoint = f"/agents/{_segment(agent_id, 'agent_id')}/runs"
        return await self._submit_run(
            endpoint,
            _run_form(message, session_id, user_id, images, audio, videos, files, kwargs),
            headers,
            RunOutput.from_dict,
            background,
        )

    async def get_agent_run(
        self,
        agent_id: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> RunOutput:
        """Fetch the run in session_id, including its current status. HTTP errors and invalid results propagate."""
        return await self._get_run(
            f"/agents/{_segment(agent_id, 'agent_id')}/runs", run_id, session_id, headers, RunOutput.from_dict
        )

    async def wait_for_agent_run(
        self,
        agent_id: str,
        run_id: str,
        session_id: str,
        *,
        timeout: Optional[float] = None,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> RunOutput:
        """Poll until the run stops or pauses. timeout and poll_interval are in seconds.

        Raises RunWaitTimeout with both IDs on expiry. HTTP errors and invalid results propagate.
        """
        return await self._wait_for_run(
            f"/agents/{_segment(agent_id, 'agent_id')}/runs",
            run_id,
            session_id,
            headers,
            RunOutput.from_dict,
            Wait(timeout, poll_interval),
        )

    def get_agent_run_sync(
        self,
        agent_id: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> RunOutput:
        """Blocking equivalent of get_agent_run."""
        return self._get_run_sync(
            f"/agents/{_segment(agent_id, 'agent_id')}/runs", run_id, session_id, headers, RunOutput.from_dict
        )

    def wait_for_agent_run_sync(
        self,
        agent_id: str,
        run_id: str,
        session_id: str,
        *,
        timeout: Optional[float] = None,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> RunOutput:
        """Blocking equivalent of wait_for_agent_run."""
        return self._wait_for_run_sync(
            f"/agents/{_segment(agent_id, 'agent_id')}/runs",
            run_id,
            session_id,
            headers,
            RunOutput.from_dict,
            Wait(timeout, poll_interval),
        )

    async def run_agent_stream(
        self,
        agent_id: str,
        message: _RunMessage,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        images: Optional[Sequence[Image]] = None,
        audio: Optional[Sequence[Audio]] = None,
        videos: Optional[Sequence[Video]] = None,
        files: Optional[Sequence[MediaFile]] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> AsyncIterator[RunOutputEvent]:
        """Stream an agent run response.

        Args:
            agent_id: ID of the agent to run
            message: Text sent unchanged, or a dictionary or Pydantic model sent as JSON.
            session_id: Optional session ID for context
            user_id: Optional user ID
            images: Optional list of Image objects
            audio: Optional list of Audio objects
            videos: Optional list of Video objects
            files: Optional list of MediaFile objects
            headers: HTTP headers to include in the request (optional)
            **kwargs: Additional parameters (session_state, dependencies, metadata, etc.)

        Yields:
            RunOutputEvent: Typed event objects (RunStartedEvent, RunContentEvent, etc.)

        Raises:
            HTTPStatusError: On HTTP errors
            ValueError: The message cannot be serialized as JSON.
        """
        endpoint = f"/agents/{_segment(agent_id, 'agent_id')}/runs"
        data = _run_form(message, session_id, user_id, images, audio, videos, files, kwargs, stream=True)

        # Get raw SSE stream and parse into typed events
        raw_stream = self._astream_post_form_data(endpoint, data, headers=headers)
        async for event in self._parse_sse_events(raw_stream, run_output_event_from_dict):
            yield event

    async def continue_agent_run(
        self,
        agent_id: str,
        run_id: str,
        tools: List[ToolExecution],
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> RunOutput:
        """Continue a paused agent run with tool results.

        Args:
            agent_id: ID of the agent
            run_id: ID of the run to continue
            tools: List of ToolExecution objects with tool results
            session_id: Optional session ID
            user_id: Optional user ID
            headers: HTTP headers to include in the request (optional)

        Returns:
            RunOutput: The continued run response

        Raises:
            HTTPStatusError: On HTTP errors
        """
        endpoint = f"/agents/{agent_id}/runs/{run_id}/continue"
        data: Dict[str, Any] = {"tools": json.dumps([tool.to_dict() for tool in tools]), "stream": "false"}
        if session_id is not None:
            data["session_id"] = session_id
        if user_id is not None:
            data["user_id"] = user_id

        data.update(_encode_form_fields(kwargs))

        response_data = await self._apost(endpoint, data, headers=headers, as_form=True)
        return RunOutput.from_dict(response_data)

    async def continue_agent_run_stream(
        self,
        agent_id: str,
        run_id: str,
        tools: List[ToolExecution],
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> AsyncIterator[RunOutputEvent]:
        """Stream a continued agent run response.

        Args:
            agent_id: ID of the agent
            run_id: ID of the run to continue
            tools: List of ToolExecution objects with tool results
            session_id: Optional session ID
            user_id: Optional user ID
            headers: HTTP headers to include in the request (optional)

        Yields:
            RunOutputEvent: Typed event objects (RunStartedEvent, RunContentEvent, etc.)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        endpoint = f"/agents/{agent_id}/runs/{run_id}/continue"
        data: Dict[str, Any] = {"tools": json.dumps([tool.to_dict() for tool in tools]), "stream": "true"}
        if session_id is not None:
            data["session_id"] = session_id
        if user_id is not None:
            data["user_id"] = user_id

        data.update(_encode_form_fields(kwargs))

        raw_stream = self._astream_post_form_data(endpoint, data, headers=headers)
        async for event in self._parse_sse_events(raw_stream, run_output_event_from_dict):
            yield event

    async def edit_queued_agent_run(
        self,
        agent_id: str,
        run_id: str,
        message: str,
        session_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Replace the message of an agent run that is still waiting in the durable queue.

        Args:
            agent_id: ID of the agent
            run_id: ID of the queued run
            message: The new input message
            session_id: Session the run belongs to (required for non-admin JWT users)
            headers: HTTP headers to include in the request (optional)

        Returns:
            The run's id, session id and status

        Raises:
            HTTPStatusError: On HTTP errors (409 once the run has started)
        """
        return await self._apost(
            f"/agents/{agent_id}/runs/{run_id}/edit", _edit_form(message, session_id), headers=headers, as_form=True
        )

    def edit_queued_agent_run_sync(
        self,
        agent_id: str,
        run_id: str,
        message: str,
        session_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Blocking equivalent of edit_queued_agent_run."""
        return self._request(
            "POST",
            f"/agents/{agent_id}/runs/{run_id}/edit",
            data=_edit_form(message, session_id),
            headers=headers,
            as_form=True,
        )

    async def cancel_agent_run(self, agent_id: str, run_id: str, headers: Optional[Dict[str, str]] = None) -> None:
        """Cancel an agent run.

        Args:
            agent_id: ID of the agent
            run_id: ID of the run to cancel
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        await self._apost(f"/agents/{agent_id}/runs/{run_id}/cancel", headers=headers)

    async def list_teams(self, headers: Optional[Dict[str, str]] = None) -> List[TeamSummaryResponse]:
        """List all teams configured in the AgentOS instance.

        Returns summary information for each team including:
        - Team ID, name, description
        - Model configuration
        - Member information

        Args:
            headers: HTTP headers to include in the request (optional)

        Returns:
            List[TeamSummaryResponse]: List of team summaries

        Raises:
            HTTPStatusError: On HTTP errors
        """
        data = await self._aget("/teams", headers=headers)
        return [TeamSummaryResponse.model_validate(item) for item in data]

    def get_team(self, team_id: str, headers: Optional[Dict[str, str]] = None) -> TeamResponse:
        """Get detailed configuration for a specific team.

        Args:
            team_id: ID of the team to retrieve
            headers: HTTP headers to include in the request (optional)

        Returns:
            TeamResponse: Detailed team configuration

        Raises:
            HTTPStatusError: On HTTP errors (404 if team not found)
        """
        data = self._get(f"/teams/{team_id}", headers=headers)
        return TeamResponse.model_validate(data)

    async def aget_team(self, team_id: str, headers: Optional[Dict[str, str]] = None) -> TeamResponse:
        """Get detailed configuration for a specific team.

        Args:
            team_id: ID of the team to retrieve
            headers: HTTP headers to include in the request (optional)

        Returns:
            TeamResponse: Detailed team configuration

        Raises:
            HTTPStatusError: On HTTP errors (404 if team not found)
        """
        data = await self._aget(f"/teams/{team_id}", headers=headers)
        return TeamResponse.model_validate(data)

    async def run_team(
        self,
        team_id: str,
        message: _RunMessage,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        images: Optional[Sequence[Image]] = None,
        audio: Optional[Sequence[Audio]] = None,
        videos: Optional[Sequence[Video]] = None,
        files: Optional[Sequence[MediaFile]] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        background: Union[bool, Wait] = False,
        **kwargs: Any,
    ) -> TeamRunOutput:
        """Execute a team run.

        Args:
            team_id: ID of the team to run
            message: Text sent unchanged, or a dictionary or Pydantic model sent as JSON.
            session_id: Optional session ID for context
            user_id: Optional user ID
            images: Optional list of images
            audio: Optional audio data
            videos: Optional list of videos
            files: Optional list of files
            headers: HTTP headers to include in the request (optional)
            background: True returns the accepted run immediately. Wait(timeout=300) submits
                once and polls for up to 300 seconds until the run stops or pauses.
                Timing out or cancelling the wait leaves the server run alone.
            **kwargs: Additional parameters passed to the team run

        Returns:
            TeamRunOutput: The team run response

        Raises:
            HTTPStatusError: On HTTP errors
            RunWaitError: Polling failed or expired (RunWaitTimeout) after the run was accepted.
                Resume with the run_id and session_id on the error.
            ValueError: Unserializable message, invalid polling options or malformed background response.
        """
        endpoint = f"/teams/{_segment(team_id, 'team_id')}/runs"
        return await self._submit_run(
            endpoint,
            _run_form(message, session_id, user_id, images, audio, videos, files, kwargs),
            headers,
            TeamRunOutput.from_dict,
            background,
        )

    async def get_team_run(
        self,
        team_id: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> TeamRunOutput:
        """Fetch the run in session_id, including its current status. HTTP errors and invalid results propagate."""
        return await self._get_run(
            f"/teams/{_segment(team_id, 'team_id')}/runs", run_id, session_id, headers, TeamRunOutput.from_dict
        )

    async def wait_for_team_run(
        self,
        team_id: str,
        run_id: str,
        session_id: str,
        *,
        timeout: Optional[float] = None,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> TeamRunOutput:
        """Poll until the run stops or pauses. timeout and poll_interval are in seconds.

        Raises RunWaitTimeout with both IDs on expiry. HTTP errors and invalid results propagate.
        """
        return await self._wait_for_run(
            f"/teams/{_segment(team_id, 'team_id')}/runs",
            run_id,
            session_id,
            headers,
            TeamRunOutput.from_dict,
            Wait(timeout, poll_interval),
        )

    def get_team_run_sync(
        self,
        team_id: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> TeamRunOutput:
        """Blocking equivalent of get_team_run."""
        return self._get_run_sync(
            f"/teams/{_segment(team_id, 'team_id')}/runs", run_id, session_id, headers, TeamRunOutput.from_dict
        )

    def wait_for_team_run_sync(
        self,
        team_id: str,
        run_id: str,
        session_id: str,
        *,
        timeout: Optional[float] = None,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> TeamRunOutput:
        """Blocking equivalent of wait_for_team_run."""
        return self._wait_for_run_sync(
            f"/teams/{_segment(team_id, 'team_id')}/runs",
            run_id,
            session_id,
            headers,
            TeamRunOutput.from_dict,
            Wait(timeout, poll_interval),
        )

    async def run_team_stream(
        self,
        team_id: str,
        message: _RunMessage,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        images: Optional[Sequence[Image]] = None,
        audio: Optional[Sequence[Audio]] = None,
        videos: Optional[Sequence[Video]] = None,
        files: Optional[Sequence[MediaFile]] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> AsyncIterator[TeamRunOutputEvent]:
        """Stream a team run response.

        Args:
            team_id: ID of the team to run
            message: Text sent unchanged, or a dictionary or Pydantic model sent as JSON.
            session_id: Optional session ID for context
            user_id: Optional user ID
            images: Optional list of images
            audio: Optional audio data
            videos: Optional list of videos
            files: Optional list of files
            headers: HTTP headers to include in the request (optional)
            **kwargs: Additional parameters passed to the team run

        Yields:
            TeamRunOutputEvent: Typed event objects (team and agent events)

        Raises:
            HTTPStatusError: On HTTP errors
            ValueError: The message cannot be serialized as JSON.
        """
        endpoint = f"/teams/{_segment(team_id, 'team_id')}/runs"
        data = _run_form(message, session_id, user_id, images, audio, videos, files, kwargs, stream=True)

        # Get raw SSE stream and parse into typed events
        raw_stream = self._astream_post_form_data(endpoint, data, headers=headers)
        async for event in self._parse_sse_events(raw_stream, team_run_output_event_from_dict):
            yield event

    async def edit_queued_team_run(
        self,
        team_id: str,
        run_id: str,
        message: str,
        session_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Replace the message of a team run that is still waiting in the durable queue.

        Args:
            team_id: ID of the team
            run_id: ID of the queued run
            message: The new input message
            session_id: Session the run belongs to (required for non-admin JWT users)
            headers: HTTP headers to include in the request (optional)

        Returns:
            The run's id, session id and status

        Raises:
            HTTPStatusError: On HTTP errors (409 once the run has started)
        """
        return await self._apost(
            f"/teams/{team_id}/runs/{run_id}/edit", _edit_form(message, session_id), headers=headers, as_form=True
        )

    def edit_queued_team_run_sync(
        self,
        team_id: str,
        run_id: str,
        message: str,
        session_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Blocking equivalent of edit_queued_team_run."""
        return self._request(
            "POST",
            f"/teams/{team_id}/runs/{run_id}/edit",
            data=_edit_form(message, session_id),
            headers=headers,
            as_form=True,
        )

    async def cancel_team_run(self, team_id: str, run_id: str, headers: Optional[Dict[str, str]] = None) -> None:
        """Cancel a team run.

        Args:
            team_id: ID of the team
            run_id: ID of the run to cancel
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        await self._apost(f"/teams/{team_id}/runs/{run_id}/cancel", headers=headers)

    async def continue_team_run(
        self,
        team_id: str,
        run_id: str,
        requirements: List[Any],
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> TeamRunOutput:
        """Continue a paused team run with requirements.

        Args:
            team_id: ID of the team
            run_id: ID of the run to continue
            requirements: List of RunRequirement objects with tool results
            session_id: Optional session ID
            user_id: Optional user ID
            headers: HTTP headers to include in the request (optional)

        Returns:
            TeamRunOutput: The continued run response

        Raises:
            HTTPStatusError: On HTTP errors
        """
        from agno.run.requirement import RunRequirement

        endpoint = f"/teams/{team_id}/runs/{run_id}/continue"
        # Serialize requirements - handle both RunRequirement objects and dicts
        serialized_requirements = []
        for req in requirements:
            if isinstance(req, RunRequirement):
                serialized_requirements.append(req.to_dict())
            elif hasattr(req, "to_dict"):
                serialized_requirements.append(req.to_dict())
            else:
                serialized_requirements.append(req)

        data: Dict[str, Any] = {"requirements": json.dumps(serialized_requirements), "stream": "false"}
        if session_id is not None:
            data["session_id"] = session_id
        if user_id is not None:
            data["user_id"] = user_id

        data.update(_encode_form_fields(kwargs))

        response_data = await self._apost(endpoint, data, headers=headers, as_form=True)
        return TeamRunOutput.from_dict(response_data)

    async def continue_team_run_stream(
        self,
        team_id: str,
        run_id: str,
        requirements: List[Any],
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> AsyncIterator[TeamRunOutputEvent]:
        """Stream a continued team run response.

        Args:
            team_id: ID of the team
            run_id: ID of the run to continue
            requirements: List of RunRequirement objects with tool results
            session_id: Optional session ID
            user_id: Optional user ID
            headers: HTTP headers to include in the request (optional)

        Yields:
            TeamRunOutputEvent: Typed event objects (team and agent events)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        from agno.run.requirement import RunRequirement

        endpoint = f"/teams/{team_id}/runs/{run_id}/continue"
        # Serialize requirements - handle both RunRequirement objects and dicts
        serialized_requirements = []
        for req in requirements:
            if isinstance(req, RunRequirement):
                serialized_requirements.append(req.to_dict())
            elif hasattr(req, "to_dict"):
                serialized_requirements.append(req.to_dict())
            else:
                serialized_requirements.append(req)

        data: Dict[str, Any] = {"requirements": json.dumps(serialized_requirements), "stream": "true"}
        if session_id is not None:
            data["session_id"] = session_id
        if user_id is not None:
            data["user_id"] = user_id

        data.update(_encode_form_fields(kwargs))

        raw_stream = self._astream_post_form_data(endpoint, data, headers=headers)
        async for event in self._parse_sse_events(raw_stream, team_run_output_event_from_dict):
            yield event

    async def list_workflows(self, headers: Optional[Dict[str, str]] = None) -> List[WorkflowSummaryResponse]:
        """List all workflows configured in the AgentOS instance.

        Returns summary information for each workflow including:
        - Workflow ID, name, description
        - Step information

        Args:
            headers: HTTP headers to include in the request (optional)

        Returns:
            List[WorkflowSummaryResponse]: List of workflow summaries

        Raises:
            HTTPStatusError: On HTTP errors
        """
        data = await self._aget("/workflows", headers=headers)
        return [WorkflowSummaryResponse.model_validate(item) for item in data]

    def get_workflow(
        self, workflow_id: str, version: Optional[int] = None, headers: Optional[Dict[str, str]] = None
    ) -> WorkflowResponse:
        """Get detailed configuration for a specific workflow.

        Args:
            workflow_id: ID of the workflow to retrieve
            version: Workflow version to retrieve (optional)
            headers: HTTP headers to include in the request (optional)

        Returns:
            WorkflowResponse: Detailed workflow configuration

        Raises:
            HTTPStatusError: On HTTP errors (404 if workflow not found)
        """
        params = {"version": version}
        params = {k: v for k, v in params.items() if v is not None}
        data = self._get(f"/workflows/{workflow_id}", params=params, headers=headers)
        return WorkflowResponse.model_validate(data)

    async def aget_workflow(
        self, workflow_id: str, version: Optional[int] = None, headers: Optional[Dict[str, str]] = None
    ) -> WorkflowResponse:
        """Get detailed configuration for a specific workflow.

        Args:
            workflow_id: ID of the workflow to retrieve
            version: Workflow version to retrieve (optional)
            headers: HTTP headers to include in the request (optional)

        Returns:
            WorkflowResponse: Detailed workflow configuration

        Raises:
            HTTPStatusError: On HTTP errors (404 if workflow not found)
        """
        params = {"version": version}
        params = {k: v for k, v in params.items() if v is not None}
        data = await self._aget(f"/workflows/{workflow_id}", params=params, headers=headers)
        return WorkflowResponse.model_validate(data)

    async def run_workflow(
        self,
        workflow_id: str,
        message: _RunMessage,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        images: Optional[Sequence[Image]] = None,
        audio: Optional[Sequence[Audio]] = None,
        videos: Optional[Sequence[Video]] = None,
        files: Optional[Sequence[MediaFile]] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        background: Union[bool, Wait] = False,
        **kwargs: Any,
    ) -> WorkflowRunOutput:
        """Execute a workflow run.

        Args:
            workflow_id: ID of the workflow to run
            message: Text sent unchanged, or a dictionary or Pydantic model sent as JSON.
            session_id: Optional session ID for context
            user_id: Optional user ID
            images: Optional list of images
            audio: Optional audio data
            videos: Optional list of videos
            files: Optional list of files
            headers: HTTP headers to include in the request (optional)
            background: True returns the accepted run immediately. Wait(timeout=300) submits
                once and polls for up to 300 seconds until the run stops or pauses.
                Timing out or cancelling the wait leaves the server run alone.
            **kwargs: Additional parameters passed to the workflow run
        Returns:
            WorkflowRunOutput: The workflow run response

        Raises:
            HTTPStatusError: On HTTP errors
            RunWaitError: Polling failed or expired (RunWaitTimeout) after the run was accepted.
                Resume with the run_id and session_id on the error.
            ValueError: Unserializable message, invalid polling options or malformed background response.
        """
        endpoint = f"/workflows/{_segment(workflow_id, 'workflow_id')}/runs"
        return await self._submit_run(
            endpoint,
            _run_form(message, session_id, user_id, images, audio, videos, files, kwargs),
            headers,
            WorkflowRunOutput.from_dict,
            background,
        )

    async def get_workflow_run(
        self,
        workflow_id: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> WorkflowRunOutput:
        """Fetch the run in session_id, including its current status. HTTP errors and invalid results propagate."""
        return await self._get_run(
            f"/workflows/{_segment(workflow_id, 'workflow_id')}/runs",
            run_id,
            session_id,
            headers,
            WorkflowRunOutput.from_dict,
        )

    async def wait_for_workflow_run(
        self,
        workflow_id: str,
        run_id: str,
        session_id: str,
        *,
        timeout: Optional[float] = None,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> WorkflowRunOutput:
        """Poll until the run stops or pauses. timeout and poll_interval are in seconds.

        Raises RunWaitTimeout with both IDs on expiry. HTTP errors and invalid results propagate.
        """
        return await self._wait_for_run(
            f"/workflows/{_segment(workflow_id, 'workflow_id')}/runs",
            run_id,
            session_id,
            headers,
            WorkflowRunOutput.from_dict,
            Wait(timeout, poll_interval),
        )

    def get_workflow_run_sync(
        self,
        workflow_id: str,
        run_id: str,
        session_id: str,
        headers: Optional[Dict[str, str]] = None,
    ) -> WorkflowRunOutput:
        """Blocking equivalent of get_workflow_run."""
        return self._get_run_sync(
            f"/workflows/{_segment(workflow_id, 'workflow_id')}/runs",
            run_id,
            session_id,
            headers,
            WorkflowRunOutput.from_dict,
        )

    def wait_for_workflow_run_sync(
        self,
        workflow_id: str,
        run_id: str,
        session_id: str,
        *,
        timeout: Optional[float] = None,
        poll_interval: float = 2.0,
        headers: Optional[Dict[str, str]] = None,
    ) -> WorkflowRunOutput:
        """Blocking equivalent of wait_for_workflow_run."""
        return self._wait_for_run_sync(
            f"/workflows/{_segment(workflow_id, 'workflow_id')}/runs",
            run_id,
            session_id,
            headers,
            WorkflowRunOutput.from_dict,
            Wait(timeout, poll_interval),
        )

    async def run_workflow_stream(
        self,
        workflow_id: str,
        message: _RunMessage,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        images: Optional[Sequence[Image]] = None,
        audio: Optional[Sequence[Audio]] = None,
        videos: Optional[Sequence[Video]] = None,
        files: Optional[Sequence[MediaFile]] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> AsyncIterator[WorkflowRunOutputEvent]:
        """Stream a workflow run response.

        Args:
            workflow_id: ID of the workflow to run
            message: Text sent unchanged, or a dictionary or Pydantic model sent as JSON.
            session_id: Optional session ID for context
            user_id: Optional user ID
            images: Optional list of images
            audio: Optional audio data
            videos: Optional list of videos
            files: Optional list of files
            headers: HTTP headers to include in the request (optional)
            **kwargs: Additional parameters passed to the workflow run.

        Yields:
            WorkflowRunOutputEvent: Typed event objects (workflow, team, and agent events)

        Raises:
            HTTPStatusError: On HTTP errors
            ValueError: The message cannot be serialized as JSON.
        """
        endpoint = f"/workflows/{_segment(workflow_id, 'workflow_id')}/runs"
        data = _run_form(message, session_id, user_id, images, audio, videos, files, kwargs, stream=True)

        # Get raw SSE stream and parse into typed events
        raw_stream = self._astream_post_form_data(endpoint, data, headers=headers)
        async for event in self._parse_sse_events(raw_stream, workflow_run_output_event_from_dict):
            yield event

    async def continue_workflow_run(
        self,
        workflow_id: str,
        run_id: str,
        requirements: List[Any],
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> WorkflowRunOutput:
        """Continue a paused workflow run with resolved requirements.

        Args:
            workflow_id: ID of the workflow
            run_id: ID of the run to continue
            requirements: List of resolved StepRequirement dicts
            session_id: Optional session ID
            user_id: Optional user ID
            headers: HTTP headers to include in the request (optional)

        Returns:
            WorkflowRunOutput: The continued run response

        Raises:
            HTTPStatusError: On HTTP errors
        """
        endpoint = f"/workflows/{workflow_id}/runs/{run_id}/continue"
        serialized = []
        for req in requirements:
            if hasattr(req, "to_dict"):
                serialized.append(req.to_dict())
            elif isinstance(req, dict):
                serialized.append(req)
            else:
                serialized.append(req)
        data: Dict[str, Any] = {"step_requirements": json.dumps(serialized), "stream": "false"}
        if session_id is not None:
            data["session_id"] = session_id
        if user_id is not None:
            data["user_id"] = user_id

        data.update(_encode_form_fields(kwargs))

        response_data = await self._apost(endpoint, data, headers=headers, as_form=True)
        return WorkflowRunOutput.from_dict(response_data)

    async def continue_workflow_run_stream(
        self,
        workflow_id: str,
        run_id: str,
        requirements: List[Any],
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        **kwargs: Any,
    ) -> AsyncIterator[WorkflowRunOutputEvent]:
        """Stream a continued workflow run response.

        Args:
            workflow_id: ID of the workflow
            run_id: ID of the run to continue
            requirements: List of resolved StepRequirement dicts
            session_id: Optional session ID
            user_id: Optional user ID
            headers: HTTP headers to include in the request (optional)

        Yields:
            WorkflowRunOutputEvent: Typed event objects

        Raises:
            HTTPStatusError: On HTTP errors
        """
        endpoint = f"/workflows/{workflow_id}/runs/{run_id}/continue"
        serialized = []
        for req in requirements:
            if hasattr(req, "to_dict"):
                serialized.append(req.to_dict())
            elif isinstance(req, dict):
                serialized.append(req)
            else:
                serialized.append(req)
        data: Dict[str, Any] = {"step_requirements": json.dumps(serialized), "stream": "true"}
        if session_id is not None:
            data["session_id"] = session_id
        if user_id is not None:
            data["user_id"] = user_id

        data.update(_encode_form_fields(kwargs))

        raw_stream = self._astream_post_form_data(endpoint, data, headers=headers)
        async for event in self._parse_sse_events(raw_stream, workflow_run_output_event_from_dict):
            yield event

    async def edit_queued_workflow_run(
        self,
        workflow_id: str,
        run_id: str,
        message: str,
        session_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Replace the message of a workflow run that is still waiting in the durable queue.

        Args:
            workflow_id: ID of the workflow
            run_id: ID of the queued run
            message: The new input message
            session_id: Session the run belongs to (required for non-admin JWT users)
            headers: HTTP headers to include in the request (optional)

        Returns:
            The run's id, session id and status

        Raises:
            HTTPStatusError: On HTTP errors (409 once the run has started)
        """
        return await self._apost(
            f"/workflows/{workflow_id}/runs/{run_id}/edit",
            _edit_form(message, session_id),
            headers=headers,
            as_form=True,
        )

    def edit_queued_workflow_run_sync(
        self,
        workflow_id: str,
        run_id: str,
        message: str,
        session_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Blocking equivalent of edit_queued_workflow_run."""
        return self._request(
            "POST",
            f"/workflows/{workflow_id}/runs/{run_id}/edit",
            data=_edit_form(message, session_id),
            headers=headers,
            as_form=True,
        )

    async def cancel_workflow_run(
        self, workflow_id: str, run_id: str, headers: Optional[Dict[str, str]] = None
    ) -> None:
        """Cancel a workflow run.

        Args:
            workflow_id: ID of the workflow
            run_id: ID of the run to cancel
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        await self._apost(f"/workflows/{workflow_id}/runs/{run_id}/cancel", headers=headers)

    async def create_memory(
        self,
        memory: str,
        user_id: str,
        topics: Optional[List[str]] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> UserMemorySchema:
        """Create a new user memory.

        Args:
            memory: The memory content to store
            user_id: User ID to associate with the memory
            topics: Optional list of topics to categorize the memory
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            UserMemorySchema: The created memory

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params = {"db_id": db_id, "table": table}
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = UserMemoryCreateSchema(memory=memory, user_id=user_id, topics=topics)

        data = await self._apost("/memories", payload.model_dump(exclude_none=True), params=params, headers=headers)
        return UserMemorySchema.model_validate(data)

    async def get_memory(
        self,
        memory_id: str,
        user_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> UserMemorySchema:
        """Get a specific memory by ID.

        Args:
            memory_id: ID of the memory to retrieve
            user_id: Optional user ID filter
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            UserMemorySchema: The requested memory

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params = {"db_id": db_id, "table": table, "user_id": user_id}
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget(f"/memories/{memory_id}", params=params, headers=headers)
        return UserMemorySchema.model_validate(data)

    async def list_memories(
        self,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        topics: Optional[List[str]] = None,
        search_content: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "updated_at",
        sort_order: str = "desc",
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[UserMemorySchema]:
        """List user memories with filtering and pagination.

        Args:
            user_id: Filter by user ID
            agent_id: Filter by agent ID
            team_id: Filter by team ID
            topics: Filter by topics
            search_content: Search within memory content
            limit: Number of memories per page
            page: Page number
            sort_by: Field to sort by
            sort_order: Sort order (asc or desc)
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            PaginatedResponse[UserMemorySchema]: Paginated list of memories

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "limit": limit,
            "page": page,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "db_id": db_id,
            "table": table,
            "user_id": user_id,
            "agent_id": agent_id,
            "team_id": team_id,
            "topics": topics,
            "search_content": search_content,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/memories", params=params, headers=headers)
        return PaginatedResponse[UserMemorySchema].model_validate(data)

    async def update_memory(
        self,
        memory_id: str,
        memory: str,
        user_id: str,
        topics: Optional[List[str]] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> UserMemorySchema:
        """Update an existing memory.

        Args:
            memory_id: ID of the memory to update
            memory: New memory content
            user_id: User ID associated with the memory
            topics: Optional new list of topics
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            UserMemorySchema: The updated memory

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params = {"db_id": db_id, "table": table}
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = UserMemoryCreateSchema(memory=memory, user_id=user_id, topics=topics)

        data = await self._apatch(
            f"/memories/{memory_id}", payload.model_dump(exclude_none=True), params=params, headers=headers
        )
        return UserMemorySchema.model_validate(data)

    async def delete_memory(
        self,
        memory_id: str,
        user_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Delete a specific memory.

        Args:
            memory_id: ID of the memory to delete
            user_id: Optional user ID filter
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params = {"db_id": db_id, "table": table, "user_id": user_id}
        params = {k: v for k, v in params.items() if v is not None}

        await self._adelete(f"/memories/{memory_id}", params=params, headers=headers)

    async def delete_memories(
        self,
        memory_ids: List[str],
        user_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Delete multiple memories.

        Args:
            memory_ids: List of memory IDs to delete
            user_id: Optional user ID filter
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params = {"db_id": db_id, "table": table}
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = DeleteMemoriesRequest(memory_ids=memory_ids, user_id=user_id)

        await self._adelete("/memories", payload.model_dump(exclude_none=True), params=params, headers=headers)

    async def get_memory_topics(
        self,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        user_id: Optional[str] = None,
    ) -> List[str]:
        """Get all unique memory topics.

        Args:
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)
            user_id: Optional user ID to filter topics for (keyword-only)

        Returns:
            List[str]: List of unique topic names

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params = {"user_id": user_id, "db_id": db_id, "table": table}
        params = {k: v for k, v in params.items() if v is not None}

        return await self._aget("/memory_topics", params=params, headers=headers)

    async def get_user_memory_stats(
        self,
        limit: int = 20,
        page: int = 1,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        user_id: Optional[str] = None,
    ) -> PaginatedResponse[UserStatsSchema]:
        """Get user memory statistics.

        Args:
            limit: Number of stats per page
            page: Page number
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)
            user_id: Optional user ID to filter statistics for (keyword-only)

        Returns:
            PaginatedResponse[UserStatsSchema]: Paginated user statistics

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"user_id": user_id, "limit": limit, "page": page, "db_id": db_id, "table": table}
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/user_memory_stats", params=params, headers=headers)
        return PaginatedResponse[UserStatsSchema].model_validate(data)

    async def optimize_memories(
        self,
        user_id: str,
        model: Optional[str] = None,
        apply: bool = True,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OptimizeMemoriesResponse:
        """Optimize user memories.

        Args:
            user_id: User ID to optimize memories for
            model: Optional model to use for optimization
            apply: If True, automatically replace memories in database
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            OptimizeMemoriesResponse
        """
        params: Dict[str, Any] = {"db_id": db_id, "table": table}
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = OptimizeMemoriesRequest(user_id=user_id, model=model, apply=apply)

        data = await self._apost(
            "/optimize-memories", payload.model_dump(exclude_none=True), params=params, headers=headers
        )
        return OptimizeMemoriesResponse.model_validate(data)

    # Session Operations
    async def create_session(
        self,
        session_type: SessionType = SessionType.AGENT,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        session_name: Optional[str] = None,
        session_state: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        db_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        """Create a new session.

        Args:
            session_type: Type of session to create (agent, team, or workflow)
            session_id: Optional session ID (auto-generated if not provided)
            user_id: User ID to associate with the session
            session_name: Optional session name
            session_state: Optional initial session state
            metadata: Optional session metadata
            agent_id: Agent ID (for agent sessions)
            team_id: Team ID (for team sessions)
            workflow_id: Workflow ID (for workflow sessions)
            db_id: Optional database ID to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            AgentSessionDetailSchema, TeamSessionDetailSchema, or WorkflowSessionDetailSchema

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"type": session_type.value, "db_id": db_id}
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = CreateSessionRequest(
            session_id=session_id,
            user_id=user_id,
            session_name=session_name,
            session_state=session_state,
            metadata=metadata,
            agent_id=agent_id,
            team_id=team_id,
            workflow_id=workflow_id,
        )

        data = await self._apost("/sessions", payload.model_dump(), params=params, headers=headers)

        if session_type == SessionType.AGENT:
            return AgentSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.TEAM:
            return TeamSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.WORKFLOW:
            return WorkflowSessionDetailSchema.model_validate(data)
        else:
            raise ValueError(f"Invalid session type: {session_type}")

    def search_sessions(
        self,
        filter_expr: Optional[Dict[str, Any]] = None,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[SessionSchema]:
        """Search sessions using the filter DSL, preserving database and user scope."""
        if user_id is not None:
            user_filter = {"op": "EQ", "key": "user_id", "value": user_id}
            filter_expr = {"op": "AND", "conditions": [user_filter, filter_expr]} if filter_expr else user_filter
        body = {
            "filter": filter_expr,
            "session_type": session_type.value if session_type else None,
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }
        params = {key: value for key, value in {"db_id": db_id, "table": table}.items() if value is not None}
        data = self._request("POST", "/sessions/search", data=body, params=params, headers=headers)
        return PaginatedResponse[SessionSchema].model_validate(data)

    async def asearch_sessions(
        self,
        filter_expr: Optional[Dict[str, Any]] = None,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[SessionSchema]:
        """Search sessions using the filter DSL, preserving database and user scope."""
        if user_id is not None:
            user_filter = {"op": "EQ", "key": "user_id", "value": user_id}
            filter_expr = {"op": "AND", "conditions": [user_filter, filter_expr]} if filter_expr else user_filter
        body = {
            "filter": filter_expr,
            "session_type": session_type.value if session_type else None,
            "page": page,
            "limit": limit,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }
        params = {key: value for key, value in {"db_id": db_id, "table": table}.items() if value is not None}
        data = await self._apost("/sessions/search", data=body, params=params, headers=headers)
        return PaginatedResponse[SessionSchema].model_validate(data)

    async def get_sessions(
        self,
        session_type: Optional[SessionType] = None,
        component_id: Optional[str] = None,
        user_id: Optional[str] = None,
        session_name: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[SessionSchema]:
        """Get a paginated list of sessions.

        Args:
            session_type: Type of session (agent, team, or workflow)
            component_id: Optional component ID filter
            user_id: Optional user ID filter
            session_name: Optional session name filter
            limit: Number of sessions per page
            page: Page number
            sort_by: Field to sort by
            sort_order: Sort order (asc or desc)
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            PaginatedResponse[SessionSchema]
        """
        params: Dict[str, Any] = {
            "type": session_type.value if session_type else None,
            "limit": str(limit),
            "page": str(page),
            "sort_by": sort_by,
            "sort_order": sort_order,
            "db_id": db_id,
            "table": table,
            "user_id": user_id,
            "session_name": session_name,
            "component_id": component_id,
        }

        params = {k: v for k, v in params.items() if v is not None}

        response = await self._aget("/sessions", params=params, headers=headers)
        data = response.get("data", [])
        pagination_info = PaginationInfo.model_validate(response.get("meta", {}))
        return PaginatedResponse[SessionSchema](
            data=[SessionSchema.from_dict(session) for session in data],
            meta=pagination_info,
        )

    async def get_session(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        """Get a specific session by ID.

        Args:
            session_id: ID of the session to retrieve
            session_type: Type of session (agent, team, or workflow). If None, auto-detected by the server.
            user_id: Optional user ID filter
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            AgentSessionDetailSchema, TeamSessionDetailSchema, or WorkflowSessionDetailSchema

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "type": session_type.value if session_type else None,
            "user_id": user_id,
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget(f"/sessions/{session_id}", params=params, headers=headers)

        # Pick the right schema based on type or response fields
        if session_type == SessionType.AGENT or (session_type is None and data.get("agent_id") is not None):
            return AgentSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.TEAM or (session_type is None and data.get("team_id") is not None):
            return TeamSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.WORKFLOW or (session_type is None and data.get("workflow_id") is not None):
            return WorkflowSessionDetailSchema.model_validate(data)
        else:
            raise ValueError(f"Could not determine session type for session {session_id}")

    @overload
    async def get_session_runs(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        created_after: Optional[int] = None,
        created_before: Optional[int] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        status: Optional[List[str]] = None,
        limit: None = None,
    ) -> List[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]]: ...

    @overload
    async def get_session_runs(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        created_after: Optional[int] = None,
        created_before: Optional[int] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        status: Optional[List[str]] = None,
        *,
        limit: int,
        before_run_index: Optional[int] = None,
        after_run_index: Optional[int] = None,
    ) -> RunsPage[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]]: ...

    async def get_session_runs(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        created_after: Optional[int] = None,
        created_before: Optional[int] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        status: Optional[List[str]] = None,
        limit: Optional[int] = None,
        before_run_index: Optional[int] = None,
        after_run_index: Optional[int] = None,
    ) -> Union[
        List[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]],
        RunsPage[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]],
    ]:
        """Get the runs for a specific session.

        Pagination is opt-in: without ``limit`` the server returns every run as a list. With
        ``limit`` it returns a :class:`RunsPage` holding the newest ``limit`` runs,
        or those before ``before_run_index`` / after ``after_run_index``. Pages count top-level
        runs; member and step runs come with their parent. Take the next cursor from
        ``meta.oldest_run_index`` (as ``before_run_index``) / ``meta.newest_run_index``
        (as ``after_run_index``). Runs are always in chronological
        order and carry their ``run_index``.

        Args:
            session_id: ID of the session
            session_type: Type of session (agent, team, or workflow). If None, auto-detected by the server.
            user_id: Optional user ID filter
            created_after: Filter runs created after this Unix timestamp
            created_before: Filter runs created before this Unix timestamp
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)
            status: Optional run status filter, matching any of the given statuses (case-insensitive)
            limit: Maximum number of runs to return (enables pagination)
            before_run_index: Return the newest runs with a lower run_index (requires limit)
            after_run_index: Return the oldest runs with a higher run_index (requires limit)

        Returns:
            A list of runs, or a RunsPage of runs when limit is provided.

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "type": session_type.value if session_type else None,
            "user_id": user_id,
            "created_after": created_after,
            "created_before": created_before,
            "status": status,
            "limit": limit,
            "before_run_index": before_run_index,
            "after_run_index": after_run_index,
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        response = await self._aget(f"/sessions/{session_id}/runs", params=params, headers=headers)

        # The server returns a bare list unless limit was passed, in which case it
        # returns a {"data": [...], "meta": {...}} envelope.
        raw_runs = response["data"] if isinstance(response, dict) else response
        runs: List[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]] = []
        for run in raw_runs:
            if run.get("workflow_id") is not None:
                runs.append(WorkflowRunSchema.model_validate(run))
            elif run.get("team_id") is not None:
                runs.append(TeamRunSchema.model_validate(run))
            else:
                runs.append(RunSchema.model_validate(run))

        if not isinstance(response, dict):
            return runs

        return RunsPage[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]](
            data=runs,
            meta=RunsPageInfo.model_validate(response["meta"]),
        )

    @staticmethod
    def _session_run_preview_params(
        session_type: Optional[SessionType],
        user_id: Optional[str],
        created_after: Optional[int],
        created_before: Optional[int],
        status: Optional[List[str]],
        db_id: Optional[str],
        table: Optional[str],
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "type": session_type.value if session_type else None,
            "user_id": user_id,
            "created_after": created_after,
            "created_before": created_before,
            "status": status,
            "db_id": db_id,
            "table": table,
        }
        return {k: v for k, v in params.items() if v is not None}

    def get_session_run_previews(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        created_after: Optional[int] = None,
        created_before: Optional[int] = None,
        status: Optional[List[str]] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> List[SessionRunPreviewSchema]:
        """Get lightweight previews of a session's runs: ids, status, timestamps, the full
        input and a truncated output preview, without messages, events, media or metrics.

        Args:
            session_id: ID of the session
            session_type: Type of session (agent, team, or workflow). If None, auto-detected by the server.
            user_id: Optional user ID filter
            created_after: Filter runs created after this Unix timestamp
            created_before: Filter runs created before this Unix timestamp
            status: Optional run status filter, matching any of the given statuses (case-insensitive)
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            List of SessionRunPreviewSchema

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params = self._session_run_preview_params(
            session_type, user_id, created_after, created_before, status, db_id, table
        )
        data = self._get(f"/sessions/{session_id}/run-previews", params=params, headers=headers)
        return [SessionRunPreviewSchema.model_validate(run) for run in data]

    async def aget_session_run_previews(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        created_after: Optional[int] = None,
        created_before: Optional[int] = None,
        status: Optional[List[str]] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> List[SessionRunPreviewSchema]:
        """Async variant of get_session_run_previews."""
        params = self._session_run_preview_params(
            session_type, user_id, created_after, created_before, status, db_id, table
        )
        data = await self._aget(f"/sessions/{session_id}/run-previews", params=params, headers=headers)
        return [SessionRunPreviewSchema.model_validate(run) for run in data]

    async def get_session_run(
        self,
        session_id: str,
        run_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Union[RunSchema, TeamRunSchema, WorkflowRunSchema]:
        """Get a specific run from a session.

        Args:
            session_id: ID of the session
            run_id: ID of the run to retrieve
            session_type: Type of session (agent, team, or workflow). If None, auto-detected by the server.
            user_id: Optional user ID filter
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            RunSchema, TeamRunSchema, or WorkflowRunSchema

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "type": session_type.value if session_type else None,
            "user_id": user_id,
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget(f"/sessions/{session_id}/runs/{run_id}", params=params, headers=headers)

        # Return appropriate schema based on run type
        if data.get("workflow_id") is not None:
            return WorkflowRunSchema.model_validate(data)
        elif data.get("team_id") is not None:
            return TeamRunSchema.model_validate(data)
        else:
            return RunSchema.model_validate(data)

    async def delete_session(
        self,
        session_id: str,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        user_id: Optional[str] = None,
    ) -> None:
        """Delete a specific session.

        Args:
            session_id: ID of the session to delete
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "user_id": user_id,
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        await self._adelete(f"/sessions/{session_id}", params=params, headers=headers)

    async def delete_sessions(
        self,
        session_ids: List[str],
        session_types: List[SessionType],
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        user_id: Optional[str] = None,
    ) -> None:
        """Delete multiple sessions.

        Args:
            session_ids: List of session IDs to delete
            session_types: List of session types corresponding to each session ID
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "user_id": user_id,
            "db_id": db_id,
            "table": table,
        }

        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = DeleteSessionRequest(session_ids=session_ids, session_types=session_types)

        await self._adelete("/sessions", payload.model_dump(mode="json"), params=params, headers=headers)

    async def rename_session(
        self,
        session_id: str,
        session_name: str,
        session_type: Optional[SessionType] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        user_id: Optional[str] = None,
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        """Rename a session.

        Args:
            session_id: ID of the session to rename
            session_name: New name for the session
            session_type: Type of session (agent, team, or workflow). If None, auto-detected by the server.
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            AgentSessionDetailSchema, TeamSessionDetailSchema, or WorkflowSessionDetailSchema

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "type": session_type.value if session_type else None,
            "user_id": user_id,
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        payload = {"session_name": session_name}
        data = await self._apost(f"/sessions/{session_id}/rename", payload, params=params, headers=headers)

        # Pick the right schema based on type or response fields
        if session_type == SessionType.AGENT or (session_type is None and data.get("agent_id") is not None):
            return AgentSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.TEAM or (session_type is None and data.get("team_id") is not None):
            return TeamSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.WORKFLOW or (session_type is None and data.get("workflow_id") is not None):
            return WorkflowSessionDetailSchema.model_validate(data)
        else:
            raise ValueError(f"Could not determine session type for session {session_id}")

    async def update_session(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        session_name: Optional[str] = None,
        session_state: Optional[Dict[str, Any]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        summary: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        """Update session properties.

        Args:
            session_id: ID of the session to update
            session_type: Type of session (agent, team, or workflow). If None, auto-detected by the server.
            session_name: Optional new session name
            session_state: Optional new session state
            metadata: Optional new metadata
            summary: Optional new summary
            user_id: Optional user ID
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            AgentSessionDetailSchema, TeamSessionDetailSchema, or WorkflowSessionDetailSchema

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "type": session_type.value if session_type else None,
            "user_id": user_id,
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = UpdateSessionRequest(
            session_name=session_name,
            session_state=session_state,
            metadata=metadata,
            summary=summary,
        )

        data = await self._apatch(
            f"/sessions/{session_id}", payload.model_dump(exclude_none=True), params=params, headers=headers
        )

        # Pick the right schema based on type or response fields
        if session_type == SessionType.AGENT or (session_type is None and data.get("agent_id") is not None):
            return AgentSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.TEAM or (session_type is None and data.get("team_id") is not None):
            return TeamSessionDetailSchema.model_validate(data)
        elif session_type == SessionType.WORKFLOW or (session_type is None and data.get("workflow_id") is not None):
            return WorkflowSessionDetailSchema.model_validate(data)
        else:
            raise ValueError(f"Could not determine session type for session {session_id}")

    # Eval Operations

    async def list_eval_runs(
        self,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        model_id: Optional[str] = None,
        filter_type: Optional[EvalFilterType] = None,
        eval_types: Optional[List[EvalType]] = None,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        status: Optional[EvalRunStatus] = None,
        suite_id: Optional[str] = None,
    ) -> PaginatedResponse[EvalSchema]:
        """List evaluation runs with filtering and pagination.

        Args:
            agent_id: Filter by agent ID
            team_id: Filter by team ID
            workflow_id: Filter by workflow ID
            model_id: Filter by model ID
            filter_type: Filter type (agent, team, workflow)
            eval_types: List of eval types to filter by (accuracy, performance, reliability)
            limit: Number of eval runs per page
            page: Page number
            sort_by: Field to sort by
            sort_order: Sort order (asc or desc)
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)
            suite_id: Filter by registered suite ID
            status: Filter by suite status (PASS, FAIL, RUNNING, ERROR or CANCELLED)

        Returns:
            PaginatedResponse[EvalSchema]: Paginated list of evaluation runs

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "limit": limit,
            "page": page,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "agent_id": agent_id,
            "team_id": team_id,
            "workflow_id": workflow_id,
            "model_id": model_id,
            "type": filter_type.value if filter_type else None,
            "eval_types": ",".join(et.value for et in eval_types) if eval_types else None,
            "status": status.value if status else None,
            "suite_id": suite_id,
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/eval-runs", params=params, headers=headers)
        return PaginatedResponse[EvalSchema].model_validate(data)

    async def get_eval_run(
        self,
        eval_run_id: str,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> EvalSchema:
        """Get a specific evaluation run by ID.

        Args:
            eval_run_id: ID of the evaluation run to retrieve
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            EvalSchema: The evaluation run details

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget(f"/eval-runs/{eval_run_id}", params=params, headers=headers)
        return EvalSchema.model_validate(data)

    def get_eval_run_comparison_sync(
        self,
        candidate_run_id: str,
        *,
        baseline_run_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SuiteComparison:
        """Read the live or final comparison. An explicit baseline changes only this read."""
        params = {"baseline_run_id": baseline_run_id, "db_id": db_id, "table": table}
        data = self._get(
            f"/eval-runs/{candidate_run_id}/comparison",
            params={k: v for k, v in params.items() if v is not None},
            headers=headers,
        )
        return SuiteComparison.model_validate(data)

    async def get_eval_run_comparison(
        self,
        candidate_run_id: str,
        *,
        baseline_run_id: Optional[str] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SuiteComparison:
        """Read the live or final comparison. An explicit baseline changes only this read."""
        params = {"baseline_run_id": baseline_run_id, "db_id": db_id, "table": table}
        data = await self._aget(
            f"/eval-runs/{candidate_run_id}/comparison",
            params={k: v for k, v in params.items() if v is not None},
            headers=headers,
        )
        return SuiteComparison.model_validate(data)

    async def delete_eval_runs(
        self,
        eval_run_ids: List[str],
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Delete multiple evaluation runs.

        Args:
            eval_run_ids: List of evaluation run IDs to delete
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = DeleteEvalRunsRequest(eval_run_ids=eval_run_ids)
        await self._adelete("/eval-runs", payload.model_dump(), params=params, headers=headers)

    async def update_eval_run(
        self,
        eval_run_id: str,
        name: str,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> EvalSchema:
        """Update an evaluation run (rename).

        Args:
            eval_run_id: ID of the evaluation run to update
            name: New name for the evaluation run
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            EvalSchema: The updated evaluation run

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = UpdateEvalRunRequest(name=name)
        data = await self._apatch(f"/eval-runs/{eval_run_id}", payload.model_dump(), params=params, headers=headers)
        return EvalSchema.model_validate(data)

    async def run_eval(
        self,
        eval_type: EvalType,
        input_text: str,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        model_id: Optional[str] = None,
        model_provider: Optional[str] = None,
        expected_output: Optional[str] = None,
        expected_tool_calls: Optional[List[str]] = None,
        allow_additional_tool_calls: bool = False,
        expected_tool_call_arguments: Optional[Dict[str, Union[Dict[str, Any], List[Dict[str, Any]]]]] = None,
        num_iterations: int = 1,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Optional[EvalSchema]:
        """Execute an evaluation on an agent or team.

        Args:
            eval_type: Type of evaluation (accuracy, performance, reliability)
            input_text: Input text for the evaluation
            agent_id: Agent ID to evaluate (mutually exclusive with team_id)
            team_id: Team ID to evaluate (mutually exclusive with agent_id)
            model_id: Optional model ID to use (overrides agent/team default)
            model_provider: Optional model provider to use
            expected_output: Expected output for accuracy evaluations
            expected_tool_calls: Expected tool calls for reliability evaluations
            allow_additional_tool_calls: When True, extra tool calls beyond expected are allowed
            expected_tool_call_arguments: Expected arguments for specific tool calls
            num_iterations: Number of iterations for performance evaluations
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            EvalSchema: The evaluation result, or None if evaluation against remote agents

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        # Use schema for type-safe payload construction
        payload = EvalRunInput(
            eval_type=eval_type,
            input=input_text,
            agent_id=agent_id,
            team_id=team_id,
            model_id=model_id,
            model_provider=model_provider,
            expected_output=expected_output,
            expected_tool_calls=expected_tool_calls,
            allow_additional_tool_calls=allow_additional_tool_calls,
            expected_tool_call_arguments=expected_tool_call_arguments,
            num_iterations=num_iterations,
        )

        endpoint = "/eval-runs"
        data = await self._apost(
            endpoint, payload.model_dump(exclude_none=True, mode="json"), params=params, headers=headers
        )
        if data is None:
            return None
        return EvalSchema.model_validate(data)

    async def create_saved_eval_suite(
        self,
        definition: SavedEvalSuiteDefinition,
        *,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SavedEvalSuite:
        """Save reusable checks without selecting or running a target."""
        data = await self._arequest(
            "POST",
            "/saved-eval-suites",
            data=definition._definition_payload(),
            params=_saved_suite_params(db_id=db_id, table=table),
            headers=headers,
        )
        return SavedEvalSuite.model_validate(data)

    def create_saved_eval_suite_sync(
        self,
        definition: SavedEvalSuiteDefinition,
        *,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SavedEvalSuite:
        """Save reusable checks without selecting or running a target."""
        data = self._request(
            "POST",
            "/saved-eval-suites",
            data=definition._definition_payload(),
            params=_saved_suite_params(db_id=db_id, table=table),
            headers=headers,
        )
        return SavedEvalSuite.model_validate(data)

    async def list_saved_eval_suites(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[SavedEvalSuiteSummary]:
        """List saved suite summaries without loading the cases."""
        data = await self._arequest(
            "GET",
            "/saved-eval-suites",
            params=_saved_suite_params(db_id=db_id, table=table, page=page, limit=limit),
            headers=headers,
        )
        return PaginatedResponse[SavedEvalSuiteSummary].model_validate(data)

    def list_saved_eval_suites_sync(
        self,
        *,
        page: int = 1,
        limit: int = 20,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[SavedEvalSuiteSummary]:
        """List saved suite summaries without loading the cases."""
        data = self._request(
            "GET",
            "/saved-eval-suites",
            params=_saved_suite_params(db_id=db_id, table=table, page=page, limit=limit),
            headers=headers,
        )
        return PaginatedResponse[SavedEvalSuiteSummary].model_validate(data)

    async def get_saved_eval_suite(
        self,
        suite_id: str,
        *,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SavedEvalSuite:
        """Get the saved cases and their current revision."""
        data = await self._arequest(
            "GET",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}",
            params=_saved_suite_params(db_id=db_id, table=table),
            headers=headers,
        )
        return SavedEvalSuite.model_validate(data)

    def get_saved_eval_suite_sync(
        self,
        suite_id: str,
        *,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SavedEvalSuite:
        """Get the saved cases and their current revision."""
        data = self._request(
            "GET",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}",
            params=_saved_suite_params(db_id=db_id, table=table),
            headers=headers,
        )
        return SavedEvalSuite.model_validate(data)

    async def update_saved_eval_suite(
        self,
        suite_id: str,
        definition: SavedEvalSuiteDefinition,
        *,
        expected_revision: int,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SavedEvalSuite:
        """Replace the entire definition if its revision still matches."""
        data = await self._arequest(
            "PUT",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}",
            data=definition._definition_payload(),
            params=_saved_suite_params(db_id=db_id, table=table, expected_revision=expected_revision),
            headers=headers,
        )
        return SavedEvalSuite.model_validate(data)

    def update_saved_eval_suite_sync(
        self,
        suite_id: str,
        definition: SavedEvalSuiteDefinition,
        *,
        expected_revision: int,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> SavedEvalSuite:
        """Replace the entire definition if its revision still matches."""
        data = self._request(
            "PUT",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}",
            data=definition._definition_payload(),
            params=_saved_suite_params(db_id=db_id, table=table, expected_revision=expected_revision),
            headers=headers,
        )
        return SavedEvalSuite.model_validate(data)

    async def delete_saved_eval_suite(
        self,
        suite_id: str,
        *,
        expected_revision: int,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Delete one revision without deleting its historical runs."""
        await self._arequest(
            "DELETE",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}",
            params=_saved_suite_params(db_id=db_id, table=table, expected_revision=expected_revision),
            headers=headers,
        )

    def delete_saved_eval_suite_sync(
        self,
        suite_id: str,
        *,
        expected_revision: int,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Delete one revision without deleting its historical runs."""
        self._request(
            "DELETE",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}",
            params=_saved_suite_params(db_id=db_id, table=table, expected_revision=expected_revision),
            headers=headers,
        )

    async def run_saved_eval_suite(
        self,
        suite_id: str,
        *,
        revision: int,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        version: Optional[int] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> EvalSchema:
        """Run a saved revision against exactly one agent or team."""
        data = await self._arequest(
            "POST",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}/runs",
            data=SavedEvalSuiteRunInput(
                revision=revision, agent_id=agent_id, team_id=team_id, version=version
            ).model_dump(exclude_none=True),
            params=_saved_suite_params(db_id=db_id, table=table),
            headers=headers,
        )
        return EvalSchema.model_validate(data)

    def run_saved_eval_suite_sync(
        self,
        suite_id: str,
        *,
        revision: int,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        version: Optional[int] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> EvalSchema:
        """Run a saved revision against exactly one agent or team."""
        data = self._request(
            "POST",
            f"/saved-eval-suites/{_segment(suite_id, 'suite_id')}/runs",
            data=SavedEvalSuiteRunInput(
                revision=revision, agent_id=agent_id, team_id=team_id, version=version
            ).model_dump(exclude_none=True),
            params=_saved_suite_params(db_id=db_id, table=table),
            headers=headers,
        )
        return EvalSchema.model_validate(data)

    async def list_eval_suites(self, headers: Optional[Dict[str, str]] = None) -> List[EvalSuiteSchema]:
        """List the eval suites registered on the OS that the caller may read.

        Args:
            headers: HTTP headers to include in the request (optional)

        Returns:
            List[EvalSuiteSchema]: The registered eval suites with their cases

        Raises:
            HTTPStatusError: On HTTP errors
        """
        data = await self._aget("/eval-suites", headers=headers)
        return [EvalSuiteSchema.model_validate(item) for item in data]

    async def get_eval_suite(self, suite_id: str, headers: Optional[Dict[str, str]] = None) -> EvalSuiteSchema:
        """Get a registered eval suite by ID.

        Args:
            suite_id: ID of the eval suite to retrieve
            headers: HTTP headers to include in the request (optional)

        Returns:
            EvalSuiteSchema: The eval suite and its cases

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        data = await self._aget(f"/eval-suites/{suite_id}", headers=headers)
        return EvalSuiteSchema.model_validate(data)

    async def run_eval_suite(
        self,
        suite_id: str,
        tag: Optional[str] = None,
        case_name: Optional[str] = None,
        default_timeout: int = 120,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        background: bool = False,
        headers: Optional[Dict[str, str]] = None,
        baseline_run_id: Optional[str] = None,
    ) -> EvalSchema:
        """Run a registered eval suite, or the cases selected by tag or name.

        By default the call returns when every selected case has finished, so the client timeout
        (``AgentOSClient(timeout=...)``, 60 seconds by default) must cover the whole suite.
        With background=True the server returns 202 with the run while its summary status is
        RUNNING; poll get_eval_run until it is PASS, FAIL, ERROR or CANCELLED.

        Args:
            suite_id: ID of the eval suite to run
            baseline_run_id: Completed run of the same suite to compare against
            tag: Run only the cases with this tag
            case_name: Run only the case with this name
            default_timeout: Default per-case timeout in seconds
            db_id: Optional database ID to use
            table: Optional table name to use
            background: Run the cases in the background and return the running eval run
            headers: HTTP headers to include in the request (optional)

        Returns:
            EvalSchema: The suite run, with per-case results in eval_data

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}
        if background:
            params["background"] = True

        # Use schema for type-safe payload construction
        payload = EvalSuiteRunInput(
            baseline_run_id=baseline_run_id, tag=tag, case_name=case_name, default_timeout=default_timeout
        )
        data = await self._apost(
            f"/eval-suites/{suite_id}/runs",
            payload.model_dump(exclude_none=True, mode="json"),
            params=params,
            headers=headers,
        )
        return EvalSchema.model_validate(data)

    async def run_eval_suite_from_body(
        self,
        name: str,
        cases: List[EvalSuiteCaseInput],
        tag: Optional[str] = None,
        case_name: Optional[str] = None,
        default_timeout: int = 120,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        background: bool = False,
        headers: Optional[Dict[str, str]] = None,
        version: Optional[int] = None,
    ) -> EvalSchema:
        """Run eval cases sent in the request against an agent or team.

        By default the call returns when every selected case has finished, so the client timeout
        (``AgentOSClient(timeout=...)``, 60 seconds by default) must cover the whole suite.
        With background=True the server returns 202 with the run while its summary status is
        RUNNING; poll get_eval_run until it is PASS, FAIL, ERROR or CANCELLED.

        Args:
            name: Name for the suite run
            cases: The cases to run; all must target the same agent or team
            version: Exact Studio version. Drafts require preview access.
            tag: Run only the cases with this tag
            case_name: Run only the case with this name
            default_timeout: Default per-case timeout in seconds
            db_id: Optional database ID to use
            table: Optional table name to use
            background: Run the cases in the background and return the running eval run
            headers: HTTP headers to include in the request (optional)

        Returns:
            EvalSchema: The suite run, with per-case results in eval_data

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}
        if background:
            params["background"] = True

        # Use schema for type-safe payload construction
        payload = EvalSuiteInput(
            name=name, cases=cases, tag=tag, case_name=case_name, default_timeout=default_timeout, version=version
        )
        data = await self._apost(
            "/eval-suites", payload.model_dump(exclude_none=True, mode="json"), params=params, headers=headers
        )
        return EvalSchema.model_validate(data)

    async def cancel_eval_run(
        self,
        eval_run_id: str,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Cancel a background eval suite run.

        The run is kept with summary status CANCELLED once its cases stop; poll get_eval_run to see it.

        Args:
            eval_run_id: ID of the evaluation run to cancel
            db_id: Optional database ID to use
            table: Optional table name to use
            headers: HTTP headers to include in the request (optional)

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
        }
        params = {k: v for k, v in params.items() if v is not None}

        await self._apost(f"/eval-runs/{eval_run_id}/cancel", params=params, headers=headers)

    # Knowledge Operations

    async def _apost_multipart(
        self,
        endpoint: str,
        form_data: Dict[str, Any],
        files: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        """Execute asynchronous POST request with multipart form data and optional files.

        Args:
            endpoint: API endpoint path (without base URL)
            form_data: Form data dictionary
            files: Optional files dictionary for multipart upload
            params: Query parameters (optional)
            headers: HTTP headers to include in the request (optional)

        Returns:
            Parsed JSON response

        Raises:
            RemoteServerUnavailableError: When the remote server is unavailable
            HTTPStatusError: On HTTP errors (4xx, 5xx)
        """
        url = f"{self.base_url}{endpoint}"

        async_client = get_default_async_client()

        try:
            response = await async_client.post(
                url,
                data=form_data,
                files=files,
                params=params,
                timeout=self.timeout,
                headers=self._request_headers(headers),
                follow_redirects=False,
            )
            response = await follow_redirects(async_client, response)
            response.raise_for_status()
            return response.json()
        except (ConnectError, ConnectTimeout) as e:
            raise RemoteServerUnavailableError(
                message=f"Failed to connect to remote server at {self.base_url}",
                base_url=self.base_url,
                original_error=e,
            ) from e
        except TimeoutException as e:
            raise RemoteServerUnavailableError(
                message=f"Request to remote server at {self.base_url} timed out after {self.timeout} seconds.",
                base_url=self.base_url,
                original_error=e,
            ) from e

    async def get_knowledge_status(
        self, knowledge_id: Optional[str] = None, *, headers: Optional[Dict[str, str]] = None
    ) -> List[CollectionStatus]:
        """List readable managed collections and their refresh history."""
        data = await self._arequest(
            "GET",
            "/knowledge/status",
            params={"knowledge_id": knowledge_id} if knowledge_id is not None else None,
            headers=headers,
        )
        results = TypeAdapter(List[CollectionStatus]).validate_python(data)
        if knowledge_id is not None and [item.knowledge_id for item in results] != [knowledge_id]:
            raise ValueError("AgentOS returned a different knowledge_id")
        return results

    async def preview_knowledge_refresh(
        self,
        knowledge_id: Optional[str] = None,
        *,
        force: bool = False,
        reindex: bool = False,
        headers: Optional[Dict[str, str]] = None,
    ) -> RefreshPreview:
        """Preview a managed refresh without publishing or embedding pages."""
        options = RefreshRequest(force=force, reindex=reindex)
        data = await self._arequest(
            "POST",
            "/knowledge/refresh/preview",
            redirect=False,
            data=options.model_dump(exclude_none=True),
            params={"knowledge_id": knowledge_id} if knowledge_id is not None else None,
            headers=headers,
        )
        preview = RefreshPreview.model_validate(data)
        if knowledge_id is not None and preview.knowledge_id != knowledge_id:
            raise ValueError("AgentOS returned a different knowledge_id")
        return preview

    async def refresh_knowledge(
        self,
        knowledge_id: Optional[str] = None,
        *,
        reason: Optional[str] = None,
        force: bool = False,
        reindex: bool = False,
        idempotency_key: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> RefreshReceipt:
        """Submit a managed refresh. Reindexing regenerates embeddings and may incur additional costs."""
        options = RefreshRequest(reason=reason, force=force, reindex=reindex)
        if idempotency_key is not None:
            headers = {**(headers or {}), "Idempotency-Key": idempotency_key}
        data = await self._arequest(
            "POST",
            "/knowledge/refresh",
            data=options.model_dump(exclude_none=True),
            params={"knowledge_id": knowledge_id} if knowledge_id is not None else None,
            headers=headers,
        )
        receipt = RefreshReceipt.model_validate(data)
        if knowledge_id is not None and knowledge_id != receipt.knowledge_id:
            raise ValueError("AgentOS returned a different knowledge_id")
        return receipt

    async def get_knowledge_refresh(self, run_id: str, headers: Optional[Dict[str, str]] = None) -> RefreshRun:
        """Inspect a knowledge refresh by run ID."""
        data = await self._arequest("GET", f"/knowledge/refresh/{_segment(run_id, 'run_id')}", headers=headers)
        return _refresh_result(data, run_id)

    async def cancel_knowledge_refresh(self, run_id: str, headers: Optional[Dict[str, str]] = None) -> RefreshRun:
        """Request cancellation of a knowledge refresh by run ID."""
        data = await self._arequest("POST", f"/knowledge/refresh/{_segment(run_id, 'run_id')}/cancel", headers=headers)
        return _refresh_result(data, run_id)

    async def wait_for_knowledge_refresh(
        self, run_id: str, *, wait: Wait = Wait(timeout=2400), headers: Optional[Dict[str, str]] = None
    ) -> RefreshRun:
        """Wait for a terminal result. A timeout leaves the server run intact."""
        return await poll(
            lambda: self.get_knowledge_refresh(run_id, headers),
            lambda run: run.status not in (RunStatus.pending, RunStatus.running),
            wait,
            TimeoutError(f"Timed out waiting for knowledge refresh {run_id}"),
            max_retries=3 if wait.timeout is None else None,
        )

    def get_knowledge_status_sync(
        self, knowledge_id: Optional[str] = None, *, headers: Optional[Dict[str, str]] = None
    ) -> List[CollectionStatus]:
        """List readable managed collections and their refresh history."""
        data = self._request(
            "GET",
            "/knowledge/status",
            params={"knowledge_id": knowledge_id} if knowledge_id is not None else None,
            headers=headers,
        )
        results = TypeAdapter(List[CollectionStatus]).validate_python(data)
        if knowledge_id is not None and [item.knowledge_id for item in results] != [knowledge_id]:
            raise ValueError("AgentOS returned a different knowledge_id")
        return results

    def preview_knowledge_refresh_sync(
        self,
        knowledge_id: Optional[str] = None,
        *,
        force: bool = False,
        reindex: bool = False,
        headers: Optional[Dict[str, str]] = None,
    ) -> RefreshPreview:
        """Preview a managed refresh without publishing or embedding pages."""
        options = RefreshRequest(force=force, reindex=reindex)
        data = self._request(
            "POST",
            "/knowledge/refresh/preview",
            redirect=False,
            data=options.model_dump(exclude_none=True),
            params={"knowledge_id": knowledge_id} if knowledge_id is not None else None,
            headers=headers,
        )
        preview = RefreshPreview.model_validate(data)
        if knowledge_id is not None and preview.knowledge_id != knowledge_id:
            raise ValueError("AgentOS returned a different knowledge_id")
        return preview

    def refresh_knowledge_sync(
        self,
        knowledge_id: Optional[str] = None,
        *,
        reason: Optional[str] = None,
        force: bool = False,
        reindex: bool = False,
        idempotency_key: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> RefreshReceipt:
        """Submit a managed refresh. Reindexing regenerates embeddings and may incur additional costs."""
        options = RefreshRequest(reason=reason, force=force, reindex=reindex)
        if idempotency_key is not None:
            headers = {**(headers or {}), "Idempotency-Key": idempotency_key}
        data = self._request(
            "POST",
            "/knowledge/refresh",
            data=options.model_dump(exclude_none=True),
            params={"knowledge_id": knowledge_id} if knowledge_id is not None else None,
            headers=headers,
        )
        receipt = RefreshReceipt.model_validate(data)
        if knowledge_id is not None and knowledge_id != receipt.knowledge_id:
            raise ValueError("AgentOS returned a different knowledge_id")
        return receipt

    def get_knowledge_refresh_sync(self, run_id: str, headers: Optional[Dict[str, str]] = None) -> RefreshRun:
        """Inspect a knowledge refresh by run ID."""
        data = self._request("GET", f"/knowledge/refresh/{_segment(run_id, 'run_id')}", headers=headers)
        return _refresh_result(data, run_id)

    def cancel_knowledge_refresh_sync(self, run_id: str, headers: Optional[Dict[str, str]] = None) -> RefreshRun:
        """Request cancellation of a knowledge refresh by run ID."""
        data = self._request("POST", f"/knowledge/refresh/{_segment(run_id, 'run_id')}/cancel", headers=headers)
        return _refresh_result(data, run_id)

    def wait_for_knowledge_refresh_sync(
        self, run_id: str, *, wait: Wait = Wait(timeout=2400), headers: Optional[Dict[str, str]] = None
    ) -> RefreshRun:
        """Wait for a terminal result. A timeout leaves the server run intact."""
        return poll_sync(
            lambda deadline: _refresh_result(
                self._request(
                    "GET", f"/knowledge/refresh/{_segment(run_id, 'run_id')}", headers=headers, deadline=deadline
                ),
                run_id,
            ),
            lambda run: run.status not in (RunStatus.pending, RunStatus.running),
            wait,
            TimeoutError(f"Timed out waiting for knowledge refresh {run_id}"),
            max_retries=3 if wait.timeout is None else None,
        )

    async def upload_knowledge_content(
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
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ContentResponseSchema:
        """Upload content to the knowledge base.

        Args:
            name: Content name (auto-generated from file/URL if not provided)
            description: Content description
            url: A single URL to fetch content from. Upload each URL in a separate call.
            metadata: Metadata dictionary for the content
            file: File object containing content (bytes or file-like object), filename, and mime_type. Can also be a FastAPI UploadFile.
            text_content: Raw text content to process
            reader_id: ID of the reader to use for processing
            chunker: Chunking strategy to apply
            chunk_size: Chunk size for processing
            chunk_overlap: Chunk overlap for processing
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            ContentResponseSchema: The uploaded content info

        Raises:
            HTTPStatusError: On HTTP errors

        """
        params: Dict[str, Any] = {"db_id": db_id, "knowledge_id": knowledge_id}
        params = {k: v for k, v in params.items() if v is not None}

        # Build multipart form data
        form_data: Dict[str, Any] = {}
        files: Optional[Dict[str, Any]] = None

        if name:
            form_data["name"] = name
        if description:
            form_data["description"] = description
        if url:
            form_data["url"] = url
        if metadata:
            form_data["metadata"] = json.dumps(metadata)
        if text_content:
            form_data["text_content"] = text_content
        if reader_id:
            form_data["reader_id"] = reader_id
        if chunker:
            form_data["chunker"] = chunker
        if chunk_size:
            form_data["chunk_size"] = str(chunk_size)
        if chunk_overlap:
            form_data["chunk_overlap"] = str(chunk_overlap)

        if file:
            # Handle both agno.media.File and FastAPI UploadFile
            if isinstance(file, UploadFile):
                files = {
                    "file": (file.filename or "upload", file.file, file.content_type or "application/octet-stream")
                }
            elif file.content:
                files = {
                    "file": (file.filename or "upload", file.content, file.mime_type or "application/octet-stream")
                }

        data = await self._apost_multipart("/knowledge/content", form_data, files=files, params=params, headers=headers)
        return ContentResponseSchema.model_validate(data)

    async def update_knowledge_content(
        self,
        content_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        reader_id: Optional[str] = None,
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ContentResponseSchema:
        """Update content properties.

        Args:
            content_id: ID of the content to update
            name: New content name
            description: New content description
            metadata: New metadata dictionary
            reader_id: ID of the reader to use
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            ContentResponseSchema: The updated content

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {"db_id": db_id, "knowledge_id": knowledge_id}
        params = {k: v for k, v in params.items() if v is not None}

        form_data: Dict[str, Any] = {}
        if name:
            form_data["name"] = name
        if description:
            form_data["description"] = description
        if metadata:
            form_data["metadata"] = json.dumps(metadata)
        if reader_id:
            form_data["reader_id"] = reader_id

        data = await self._arequest(
            "PATCH", f"/knowledge/content/{content_id}", data=form_data, params=params, headers=headers, as_form=True
        )
        return ContentResponseSchema.model_validate(data)

    async def list_knowledge_content(
        self,
        limit: Optional[int] = 20,
        page: Optional[int] = 1,
        sort_by: Optional[str] = "created_at",
        sort_order: Optional[str] = "desc",
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[ContentResponseSchema]:
        """List all content in the knowledge base.

        Args:
            limit: Number of content entries per page
            page: Page number
            sort_by: Field to sort by
            sort_order: Sort order (asc or desc)
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            PaginatedResponse[ContentResponseSchema]: Paginated list of content

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "limit": limit,
            "page": page,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "db_id": db_id,
            "knowledge_id": knowledge_id,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/knowledge/content", params=params, headers=headers)
        return PaginatedResponse[ContentResponseSchema].model_validate(data)

    async def get_knowledge_content(
        self,
        content_id: str,
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ContentResponseSchema:
        """Get a specific content by ID.

        Args:
            content_id: ID of the content to retrieve
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            ContentResponseSchema: The content details

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {"db_id": db_id, "knowledge_id": knowledge_id}
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget(f"/knowledge/content/{content_id}", params=params, headers=headers)
        return ContentResponseSchema.model_validate(data)

    async def delete_knowledge_content(
        self,
        content_id: str,
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ContentResponseSchema:
        """Delete a specific content.

        Args:
            content_id: ID of the content to delete
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            ContentResponseSchema: The deleted content info

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {"db_id": db_id, "knowledge_id": knowledge_id}
        params = {k: v for k, v in params.items() if v is not None}

        endpoint = f"/knowledge/content/{content_id}"

        data = await self._arequest("DELETE", endpoint, params=params, headers=headers)
        return ContentResponseSchema.model_validate(data)

    async def delete_all_knowledge_content(
        self,
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> str:
        """Delete all content from the knowledge base.

        WARNING: This is a destructive operation that cannot be undone.

        Args:
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            str: "success" if successful

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"db_id": db_id, "knowledge_id": knowledge_id}
        params = {k: v for k, v in params.items() if v is not None}

        endpoint = "/knowledge/content"

        return await self._arequest("DELETE", endpoint, params=params, headers=headers)

    async def get_knowledge_content_status(
        self,
        content_id: str,
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> ContentStatusResponse:
        """Get the processing status of a content item.

        Args:
            content_id: ID of the content
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            ContentStatusResponse: The content processing status

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"db_id": db_id, "knowledge_id": knowledge_id}
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget(f"/knowledge/content/{content_id}/status", params=params, headers=headers)
        return ContentStatusResponse.model_validate(data)

    async def search_knowledge(
        self,
        query: str,
        max_results: Optional[int] = None,
        filters: Optional[Dict[str, Any]] = None,
        search_type: Optional[str] = None,
        vector_db_ids: Optional[List[str]] = None,
        limit: int = 20,
        page: int = 1,
        db_id: Optional[str] = None,
        knowledge_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[VectorSearchResult]:
        """Search the knowledge base.

        Args:
            query: Search query string
            max_results: Maximum number of results to return from search
            filters: Optional filters to apply
            search_type: Type of search (vector, keyword, hybrid)
            vector_db_ids: Optional list of vector DB IDs to search
            limit: Number of results per page
            page: Page number
            db_id: Optional database ID to use
            knowledge_id: Optional knowledge instance ID for content isolation
            headers: HTTP headers to include in the request (optional)

        Returns:
            PaginatedResponse[VectorSearchResult]: Paginated search results

        Raises:
            HTTPStatusError: On HTTP errors
        """
        payload: Dict[str, Any] = {"query": query}
        if max_results:
            payload["max_results"] = max_results
        if filters:
            payload["filters"] = filters
        if search_type:
            payload["search_type"] = search_type
        if vector_db_ids:
            payload["vector_db_ids"] = vector_db_ids
        payload["meta"] = {"limit": limit, "page": page}
        if db_id:
            payload["db_id"] = db_id
        if knowledge_id:
            payload["knowledge_id"] = knowledge_id

        data = await self._apost("/knowledge/search", payload, headers=headers)
        return PaginatedResponse[VectorSearchResult].model_validate(data)

    async def get_knowledge_config(
        self,
        db_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        knowledge_id: Optional[str] = None,
    ) -> KnowledgeConfigResponse:
        """Get knowledge base configuration.

        Returns available readers, chunkers, vector DBs, filters and managed refresh history.

        Args:
            db_id: Optional database ID to filter by
            knowledge_id: AgentOS collection ID when several share a database
            headers: HTTP headers to include in the request (optional)

        Returns:
            KnowledgeConfigResponse: Knowledge configuration

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"db_id": db_id, "knowledge_id": knowledge_id}
        params = {k: v for k, v in params.items() if v is not None}
        data = await self._aget("/knowledge/config", params=params, headers=headers)
        return KnowledgeConfigResponse.model_validate(data)

    # Trace Operations
    async def get_traces(
        self,
        run_id: Optional[str] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        status: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
        db_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[TraceSummary]:
        """List execution traces with filtering and pagination.

        Traces provide observability into agent execution flows, model invocations,
        tool calls, errors, and performance bottlenecks.

        Args:
            run_id: Filter by run ID
            session_id: Filter by session ID
            user_id: Filter by user ID
            agent_id: Filter by agent ID
            team_id: Filter by team ID
            workflow_id: Filter by workflow ID
            status: Filter by status (OK, ERROR)
            start_time: Filter traces starting after this time (ISO 8601 format)
            end_time: Filter traces ending before this time (ISO 8601 format)
            page: Page number (1-indexed)
            limit: Number of traces per page
            db_id: Optional database ID to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            PaginatedResponse[TraceSummary]: Paginated list of trace summaries

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "page": page,
            "limit": limit,
            "run_id": run_id,
            "session_id": session_id,
            "user_id": user_id,
            "agent_id": agent_id,
            "team_id": team_id,
            "workflow_id": workflow_id,
            "status": status,
            "start_time": start_time,
            "end_time": end_time,
            "db_id": db_id,
        }

        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/traces", params=params, headers=headers)
        return PaginatedResponse[TraceSummary].model_validate(data)

    async def get_trace(
        self,
        trace_id: str,
        span_id: Optional[str] = None,
        run_id: Optional[str] = None,
        db_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Union[TraceDetail, TraceNode]:
        """Get detailed trace information with hierarchical span tree, or a specific span.

        Without span_id: Returns the full trace with hierarchical span tree including
        trace metadata, timing, status, and all spans organized hierarchically.

        With span_id: Returns details for a specific span within the trace including
        span metadata, timing, status, and type-specific attributes.

        Args:
            trace_id: ID of the trace to retrieve
            span_id: Optional span ID to retrieve a specific span
            run_id: Optional run ID to retrieve trace for
            db_id: Optional database ID to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            TraceDetail if no span_id provided, TraceNode if span_id provided

        Raises:
            HTTPStatusError: On HTTP errors (404 if not found)
        """
        params: Dict[str, Any] = {
            "span_id": span_id,
            "run_id": run_id,
            "db_id": db_id,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget(f"/traces/{trace_id}", params=params, headers=headers)

        # If span_id was provided, return TraceNode, otherwise TraceDetail
        if span_id:
            return TraceNode.model_validate(data)
        return TraceDetail.model_validate(data)

    async def get_trace_session_stats(
        self,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        page: int = 1,
        limit: int = 20,
        db_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> PaginatedResponse[TraceSessionStats]:
        """Get aggregated trace statistics grouped by session ID.

        Provides insights into total traces per session, first and last trace
        timestamps, and associated user and agent information.

        Args:
            user_id: Filter by user ID
            agent_id: Filter by agent ID
            team_id: Filter by team ID
            workflow_id: Filter by workflow ID
            start_time: Filter sessions with traces created after this time (ISO 8601 format)
            end_time: Filter sessions with traces created before this time (ISO 8601 format)
            page: Page number (1-indexed)
            limit: Number of sessions per page
            db_id: Optional database ID to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            PaginatedResponse[TraceSessionStats]: Paginated list of session statistics

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "page": page,
            "limit": limit,
            "user_id": user_id,
            "agent_id": agent_id,
            "team_id": team_id,
            "workflow_id": workflow_id,
            "start_time": start_time,
            "end_time": end_time,
            "db_id": db_id,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/trace_session_stats", params=params, headers=headers)
        return PaginatedResponse[TraceSessionStats].model_validate(data)

    async def search_traces(
        self,
        filter_expr: Optional[Dict[str, Any]] = None,
        group_by: TraceSearchGroupBy = TraceSearchGroupBy.RUN,
        page: int = 1,
        limit: int = 20,
        db_id: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> Union[PaginatedResponse[TraceDetail], PaginatedResponse[TraceSessionStats]]:
        """Search traces using the FilterExpr DSL for composable queries.

        Supports operators: EQ, NEQ, GT, GTE, LT, LTE, IN, CONTAINS, STARTSWITH,
        AND, OR, NOT.

        Args:
            filter_expr: FilterExpr DSL as a dict (e.g., {"op": "EQ", "key": "status", "value": "OK"})
            group_by: Grouping mode - TraceSearchGroupBy.RUN (default) returns TraceDetail,
                TraceSearchGroupBy.SESSION returns TraceSessionStats
            page: Page number (1-indexed)
            limit: Number of traces per page (max 100)
            db_id: Optional database ID to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            PaginatedResponse[TraceDetail] if group_by=RUN, PaginatedResponse[TraceSessionStats] if group_by=SESSION

        Raises:
            HTTPStatusError: On HTTP errors (400 for invalid filter)
        """
        body: Dict[str, Any] = {
            "filter": filter_expr,
            "group_by": group_by.value,
            "page": page,
            "limit": limit,
        }
        params: Dict[str, Any] = {}
        if db_id is not None:
            params["db_id"] = db_id

        data = await self._apost("/traces/search", data=body, params=params if params else None, headers=headers)

        if group_by == TraceSearchGroupBy.SESSION:
            return PaginatedResponse[TraceSessionStats].model_validate(data)
        return PaginatedResponse[TraceDetail].model_validate(data)

    # Metrics Operations
    async def get_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        user_id: Optional[str] = None,
    ) -> MetricsResponse:
        """Retrieve AgentOS metrics and analytics data for a specified date range.

        If no date range is specified, returns all available metrics.

        Args:
            starting_date: Starting date for metrics range (YYYY-MM-DD format)
            ending_date: Ending date for metrics range (YYYY-MM-DD format)
            db_id: Optional database ID to use
            table: Optional database table to use
            headers: HTTP headers to include in the request (optional)
            user_id: Optional user ID

        Returns:
            MetricsResponse: Metrics data including daily aggregated metrics and the refresh status

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "starting_date": starting_date.strftime("%Y-%m-%d") if starting_date else None,
            "ending_date": ending_date.strftime("%Y-%m-%d") if ending_date else None,
            "db_id": db_id,
            "table": table,
            "user_id": user_id,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/metrics", params=params, headers=headers)
        return MetricsResponse.model_validate(data)

    async def refresh_metrics(
        self,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        background: bool = False,
        headers: Optional[Dict[str, str]] = None,
        user_id: Optional[str] = None,
        rebuild_from: Optional[date] = None,
    ) -> Union[List[DayAggregatedMetrics], MetricsRefreshResponse]:
        """Manually trigger recalculation of system metrics from raw data.

        This operation analyzes system activity logs and regenerates aggregated metrics.
        Useful for ensuring metrics are up-to-date or after system maintenance.
        By default the refresh runs synchronously and returns the refreshed metrics.
        With background=True the server returns 202 immediately and runs the refresh
        in the background; poll get_metrics for results. Servers that predate
        background support ignore the flag and refresh synchronously.

        Args:
            db_id: Optional database ID to use
            table: Optional database table to use
            background: Run the refresh in the background and return immediately
            headers: HTTP headers to include in the request (optional)
            user_id: Optional user ID
            rebuild_from: Also rebuild every day from this date to today (YYYY-MM-DD format)

        Returns:
            List[DayAggregatedMetrics]: The refreshed daily aggregated metrics (synchronous refresh)
            MetricsRefreshResponse: Status of the refresh request (background refresh)

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "db_id": db_id,
            "table": table,
            "user_id": user_id,
            "rebuild_from": rebuild_from.strftime("%Y-%m-%d") if rebuild_from else None,
        }
        params = {k: v for k, v in params.items() if v is not None}
        if background:
            params["background"] = True

        data = await self._apost("/metrics/refresh", params=params, headers=headers)
        if isinstance(data, list):
            return [DayAggregatedMetrics.model_validate(m) for m in data]
        return MetricsRefreshResponse.model_validate(data)

    async def get_metrics_refresh_status(
        self,
        db_id: Optional[str] = None,
        table: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> MetricsRefreshStatusResponse:
        """Get the status of the most recent metrics refresh for the target database.

        Returns 'running' while a refresh is in progress, then 'completed' or 'failed'
        with the finish timestamp. The state updates even when a refresh completes
        without writing new data. Returns 'idle' if no refresh has run on the
        database. Intended for polling after starting a background refresh via
        refresh_metrics(background=True).

        Args:
            db_id: Optional database ID to use
            table: Optional database table to use
            headers: HTTP headers to include in the request (optional)

        Returns:
            MetricsRefreshStatusResponse: Status of the most recent refresh

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"db_id": db_id, "table": table}
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/metrics/refresh/status", params=params, headers=headers)
        return MetricsRefreshStatusResponse.model_validate(data)

    async def get_os_session_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
        db_id: Optional[List[str]] = None,
        timeout_seconds: Optional[float] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSSessionMetricsResponse:
        """Retrieve the sessions created on each day of a date range, their total, and how that total
        compares with the date range of the same length before it.

        If no date range is specified, covers the last 30 days.

        Args:
            starting_date: Starting date for metrics range (YYYY-MM-DD format)
            ending_date: Ending date for metrics range (YYYY-MM-DD format)
            user_id: Optional user ID
            db_id: Optional database IDs to read, every database by default
            timeout_seconds: Optional seconds to wait for each database to answer
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSSessionMetricsResponse: Session counts per day, their total and its change

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "starting_date": starting_date.strftime("%Y-%m-%d") if starting_date else None,
            "ending_date": ending_date.strftime("%Y-%m-%d") if ending_date else None,
            "user_id": user_id,
            "db_id": db_id,
            "timeout_seconds": timeout_seconds,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/os/metrics/sessions", params=params, headers=headers)
        return OSSessionMetricsResponse.model_validate(data)

    async def get_os_token_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
        db_id: Optional[List[str]] = None,
        timeout_seconds: Optional[float] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSTokenMetricsResponse:
        """Retrieve the tokens used on each day of a date range, their total, and how that total
        compares with the date range of the same length before it.

        If no date range is specified, covers the last 30 days.

        Args:
            starting_date: Starting date for metrics range (YYYY-MM-DD format)
            ending_date: Ending date for metrics range (YYYY-MM-DD format)
            user_id: Optional user ID
            db_id: Optional database IDs to read, every database by default
            timeout_seconds: Optional seconds to wait for each database to answer
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSTokenMetricsResponse: Token counts per day, their total and its change

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "starting_date": starting_date.strftime("%Y-%m-%d") if starting_date else None,
            "ending_date": ending_date.strftime("%Y-%m-%d") if ending_date else None,
            "user_id": user_id,
            "db_id": db_id,
            "timeout_seconds": timeout_seconds,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/os/metrics/tokens", params=params, headers=headers)
        return OSTokenMetricsResponse.model_validate(data)

    async def get_os_user_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSUserMetricsResponse:
        """Retrieve the users in the user directory at the end of each day of a date range, their total,
        and how that total compares with the date range of the same length before it.

        If no date range is specified, covers the last 30 days.

        Args:
            starting_date: Starting date for metrics range (YYYY-MM-DD format)
            ending_date: Ending date for metrics range (YYYY-MM-DD format)
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSUserMetricsResponse: User counts per day, their total and its change

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "starting_date": starting_date.strftime("%Y-%m-%d") if starting_date else None,
            "ending_date": ending_date.strftime("%Y-%m-%d") if ending_date else None,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/os/metrics/users", params=params, headers=headers)
        return OSUserMetricsResponse.model_validate(data)

    async def get_os_model_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
        db_id: Optional[List[str]] = None,
        timeout_seconds: Optional[float] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSModelMetricsResponse:
        """Retrieve how many runs each model served over a date range.

        If no date range is specified, covers the last 30 days.

        Args:
            starting_date: Starting date for metrics range (YYYY-MM-DD format)
            ending_date: Ending date for metrics range (YYYY-MM-DD format)
            user_id: Optional user ID
            db_id: Optional database IDs to read, every database by default
            timeout_seconds: Optional seconds to wait for each database to answer
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSModelMetricsResponse: Run counts and shares per model

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "starting_date": starting_date.strftime("%Y-%m-%d") if starting_date else None,
            "ending_date": ending_date.strftime("%Y-%m-%d") if ending_date else None,
            "user_id": user_id,
            "db_id": db_id,
            "timeout_seconds": timeout_seconds,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/os/metrics/models", params=params, headers=headers)
        return OSModelMetricsResponse.model_validate(data)

    async def get_os_run_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
        db_id: Optional[List[str]] = None,
        timeout_seconds: Optional[float] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSRunMetricsResponse:
        """Retrieve the runs started on each day of a date range by status, their total and success rate,
        and how that total compares with the date range of the same length before it.

        If no date range is specified, covers the last 30 days.

        Args:
            starting_date: Starting date for metrics range (YYYY-MM-DD format)
            ending_date: Ending date for metrics range (YYYY-MM-DD format)
            user_id: Optional user ID
            db_id: Optional database IDs to read, every database by default
            timeout_seconds: Optional seconds to wait for each database to answer
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSRunMetricsResponse: Run counts per day by status, their total and its change

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "starting_date": starting_date.strftime("%Y-%m-%d") if starting_date else None,
            "ending_date": ending_date.strftime("%Y-%m-%d") if ending_date else None,
            "user_id": user_id,
            "db_id": db_id,
            "timeout_seconds": timeout_seconds,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/os/metrics/runs", params=params, headers=headers)
        return OSRunMetricsResponse.model_validate(data)

    async def get_os_latency_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
        db_id: Optional[List[str]] = None,
        timeout_seconds: Optional[float] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSLatencyMetricsResponse:
        """Retrieve the average, median, p95 and slowest duration, time to the first token and model call
        of the completed runs on each day of a date range and across it.

        If no date range is specified, covers the last 30 days.

        Args:
            starting_date: Starting date for metrics range (YYYY-MM-DD format)
            ending_date: Ending date for metrics range (YYYY-MM-DD format)
            user_id: Optional user ID
            db_id: Optional database IDs to read, every database by default
            timeout_seconds: Optional seconds to wait for each database to answer
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSLatencyMetricsResponse: Latency per day and across the window

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {
            "starting_date": starting_date.strftime("%Y-%m-%d") if starting_date else None,
            "ending_date": ending_date.strftime("%Y-%m-%d") if ending_date else None,
            "user_id": user_id,
            "db_id": db_id,
            "timeout_seconds": timeout_seconds,
        }
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/os/metrics/latency", params=params, headers=headers)
        return OSLatencyMetricsResponse.model_validate(data)

    async def refresh_os_metrics(
        self,
        db_id: Optional[List[str]] = None,
        timeout_seconds: Optional[float] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSMetricsRefreshResponse:
        """Recalculate the metrics of every database the /os/metrics routes read, in the background.

        Returns at once with the status of each database. Poll get_os_metrics_refresh_status for the outcome.

        Args:
            db_id: Optional database IDs to refresh, every database by default
            timeout_seconds: Optional seconds to wait for each database to answer
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSMetricsRefreshResponse: The status of the refresh of each database

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"db_id": db_id, "timeout_seconds": timeout_seconds}
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._apost("/os/metrics/refresh", params=params, headers=headers)
        return OSMetricsRefreshResponse.model_validate(data)

    async def get_os_metrics_refresh_status(
        self,
        db_id: Optional[List[str]] = None,
        timeout_seconds: Optional[float] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> OSMetricsRefreshStatusResponse:
        """Get the status of the most recent metrics refresh of every database the /os/metrics routes read.

        Args:
            db_id: Optional database IDs to read, every database by default
            timeout_seconds: Optional seconds to wait for each database to answer
            headers: HTTP headers to include in the request (optional)

        Returns:
            OSMetricsRefreshStatusResponse: The status that answers for every database, and each database's own

        Raises:
            HTTPStatusError: On HTTP errors
        """
        params: Dict[str, Any] = {"db_id": db_id, "timeout_seconds": timeout_seconds}
        params = {k: v for k, v in params.items() if v is not None}

        data = await self._aget("/os/metrics/refresh/status", params=params, headers=headers)
        return OSMetricsRefreshStatusResponse.model_validate(data)
