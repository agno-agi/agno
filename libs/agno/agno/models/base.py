import asyncio
import collections.abc
import functools
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from hashlib import md5
from pathlib import Path
from time import perf_counter, sleep, time
from types import AsyncGeneratorType, GeneratorType
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncIterator,
    Awaitable,
    Callable,
    Dict,
    Iterator,
    List,
    Literal,
    Optional,
    Sequence,
    Tuple,
    Type,
    Union,
)

if TYPE_CHECKING:
    from agno.compression.manager import CompressionManager
    from agno.offload.store import ResultStore
from uuid import uuid4

from pydantic import BaseModel, PydanticUserError

from agno.exceptions import (
    AgentRunException,
    ContextWindowExceededError,
    ModelProviderError,
    RetryableModelProviderError,
    RunCancelledException,
    RunInterrupted,
)
from agno.media import Audio, File, Image, Video
from agno.metrics import MessageMetrics, ModelType, ToolCallMetrics
from agno.models.message import Citations, Message
from agno.models.response import ModelResponse, ModelResponseEvent, ToolExecution
from agno.run.agent import RUN_OUTPUT_EVENT_TYPES, CustomEvent, RunContentEvent, RunOutput, RunOutputEvent
from agno.run.requirement import RunRequirement
from agno.run.steer import (
    AsyncToolBatchCallback,
    BaseToolBatchCallback,
    RunInterrupt,
    ToolBatchCallback,
    ToolBatchInterrupt,
    ainterruptible,
    arun_interruptible,
    uninterrupted,
)
from agno.run.team import TEAM_RUN_OUTPUT_EVENT_TYPES, TeamRunOutput, TeamRunOutputEvent
from agno.run.team import RunContentEvent as TeamRunContentEvent
from agno.run.workflow import WORKFLOW_RUN_OUTPUT_EVENT_TYPES
from agno.tools.function import (
    Function,
    FunctionCall,
    FunctionExecutionResult,
    UserFeedbackOption,
    UserFeedbackQuestion,
    UserInputField,
)
from agno.tools.input_required import ToolInputRequired
from agno.utils.log import log_debug, log_error, log_info, log_warning
from agno.utils.timer import Timer
from agno.utils.tools import get_function_call_for_tool_call, get_function_call_for_tool_execution

# Every run-event type a tool-result generator can bubble up, cached once:
# these isinstance checks run per streamed item on the hot path.
_ALL_RUN_OUTPUT_EVENT_TYPES = RUN_OUTPUT_EVENT_TYPES + TEAM_RUN_OUTPUT_EVENT_TYPES + WORKFLOW_RUN_OUTPUT_EVENT_TYPES

# What one model call answers into the response of a non-streaming loop.
_ANSWER_FIELDS = (
    "content",
    "reasoning_content",
    "redacted_reasoning_content",
    "citations",
    "audio",
    "images",
    "videos",
)


@dataclass
class MessageData:
    response_role: Optional[Literal["system", "user", "assistant", "tool"]] = None
    response_content: Any = ""
    response_reasoning_content: Any = ""
    response_redacted_reasoning_content: Any = ""
    response_citations: Optional[Citations] = None
    response_tool_calls: List[Dict[str, Any]] = field(default_factory=list)

    response_audio: Optional[Audio] = None
    response_image: Optional[Image] = None
    response_video: Optional[Video] = None
    response_file: Optional[File] = None

    response_metrics: Optional[MessageMetrics] = None

    # Data from the provider that we might need on subsequent messages
    response_provider_data: Optional[Dict[str, Any]] = None

    extra: Optional[Dict[str, Any]] = None


def _tool_call_metrics(timer: Timer, clock_offset: float) -> Optional[ToolCallMetrics]:
    if timer.end_time is None or timer.elapsed <= 0:
        return None
    # Timer records monotonic seconds. Use its actual stop time even when the
    # model receives this result after waiting for other calls in the batch.
    end_time = clock_offset + timer.end_time
    return ToolCallMetrics(timer=timer, duration=timer.elapsed, start_time=end_time - timer.elapsed, end_time=end_time)


def _log_messages(messages: List[Message]) -> None:
    """
    Log messages for debugging.
    """
    for m in messages:
        # Don't log metrics for input messages
        m.log(metrics=False)


def _handle_agent_exception(a_exc: AgentRunException, additional_input: Optional[List[Message]] = None) -> None:
    """Handle AgentRunException and collect additional messages."""
    if additional_input is None:
        additional_input = []
    if a_exc.user_message is not None:
        msg = (
            Message(role="user", content=a_exc.user_message)
            if isinstance(a_exc.user_message, str)
            else a_exc.user_message
        )
        additional_input.append(msg)

    if a_exc.agent_message is not None:
        msg = (
            Message(role="assistant", content=a_exc.agent_message)
            if isinstance(a_exc.agent_message, str)
            else a_exc.agent_message
        )
        additional_input.append(msg)

    if a_exc.messages:
        for m in a_exc.messages:
            if isinstance(m, Message):
                additional_input.append(m)
            elif isinstance(m, dict):
                try:
                    additional_input.append(Message(**m))
                except Exception as e:
                    log_warning(f"Failed to convert dict to Message: {str(e)}")

    if a_exc.stop_execution:
        for m in additional_input:
            m.stop_after_tool_call = True


def _steers_wait(after_tool_results: Any) -> bool:
    """Whether steers wait for the run that is about to be answered from the cache.

    A cached answer is the answer to the run's input alone, and returning it ends the model loop
    before any point where a steer is taken in. With a steer waiting the model is asked instead.
    """
    return isinstance(after_tool_results, ToolBatchCallback) and after_tool_results.steers_wait()


async def _asteers_wait(after_tool_results: Any) -> bool:
    """Async variant of :func:`_steers_wait`."""
    return isinstance(after_tool_results, AsyncToolBatchCallback) and await after_tool_results.steers_wait()


def _steers_taken_in(after_tool_results: Any) -> int:
    """How many steers the hook has taken in. A hook that is not a run's own takes none in."""
    return after_tool_results.taken_in if isinstance(after_tool_results, BaseToolBatchCallback) else 0


def _steered_before_stop(after_tool_results: Any, model_response: ModelResponse) -> bool:
    """Whether the run took a steer in where the model loop was about to stop: the model is called once more.

    A steer sent while the model answered would otherwise be accepted and never read. The answer it
    came after is superseded, so the content gathered so far is dropped: the next answer is the run's.
    """
    if not isinstance(after_tool_results, ToolBatchCallback):
        return False
    try:
        steered = after_tool_results.before_stop(model_response)
    except Exception as e:
        log_error(f"after_tool_results callback failed before the stop: {e}")
        return False
    if steered:
        model_response.content = None
        model_response.reasoning_content = None
        model_response.parsed = None
    return steered


async def _asteered_before_stop(after_tool_results: Any, model_response: ModelResponse) -> bool:
    """Async variant of :func:`_steered_before_stop`."""
    if not isinstance(after_tool_results, AsyncToolBatchCallback):
        return False
    try:
        steered = await after_tool_results.before_stop(model_response)
    except Exception as e:
        log_error(f"after_tool_results callback failed before the stop: {e}")
        return False
    if steered:
        model_response.content = None
        model_response.reasoning_content = None
        model_response.parsed = None
    return steered


@dataclass
class Model(ABC):
    # ID of the model to use.
    id: str
    # Name for this Model. This is not sent to the Model API.
    name: Optional[str] = None
    # Provider for this Model. This is not sent to the Model API.
    provider: Optional[str] = None
    # Functional role of this model (e.g., MODEL, OUTPUT_MODEL, PARSER_MODEL).
    # Set by the agent during initialization; defaults to MODEL.
    model_type: ModelType = ModelType.MODEL

    # -*- Do not set the following attributes directly -*-
    # -*- Set them on the Agent instead -*-

    # True if the Model supports structured outputs natively (e.g. OpenAI)
    supports_native_structured_outputs: bool = False
    # True if the Model requires a json_schema for structured outputs (e.g. LMStudio)
    supports_json_schema_outputs: bool = False

    # Controls which (if any) function is called by the model.
    # "none" means the model will not call a function and instead generates a message.
    # "auto" means the model can pick between generating a message or calling a function.
    # Specifying a particular function via {"type: "function", "function": {"name": "my_function"}}
    #   forces the model to call that function.
    # "none" is the default when no functions are present. "auto" is the default if functions are present.
    _tool_choice: Optional[Union[str, Dict[str, Any]]] = None

    # System prompt from the model added to the Agent.
    system_prompt: Optional[str] = None
    # Instructions from the model added to the Agent.
    instructions: Optional[List[str]] = None

    # The role of the tool message.
    tool_message_role: str = "tool"
    # The role of the assistant message.
    assistant_message_role: str = "assistant"

    # Cache model responses to avoid redundant API calls during development
    cache_response: bool = False
    cache_ttl: Optional[int] = None
    cache_dir: Optional[str] = None

    # Retry configuration for model provider errors
    # Number of retries to attempt when a ModelProviderError occurs
    retries: int = 0
    # Delay between retries (in seconds)
    delay_between_retries: int = 1
    # Exponential backoff: if True, the delay between retries is doubled each time
    exponential_backoff: bool = False
    # Enable retrying a model invocation once with a guidance message.
    # This is useful for known errors avoidable with extra instructions.
    retry_with_guidance: bool = True
    # Set the number of times to retry the model invocation with guidance.
    retry_with_guidance_limit: int = 1

    def __post_init__(self):
        if self.provider is None and self.name is not None:
            self.provider = f"{self.name} ({self.id})"

    def _get_retry_delay(self, attempt: int) -> float:
        """Calculate the delay before the next retry attempt."""
        if self.exponential_backoff:
            return self.delay_between_retries * (2**attempt)
        return self.delay_between_retries

    def _is_retryable_error(self, error: ModelProviderError) -> bool:
        """Determine if an error is worth retrying.

        Non-retryable errors include:
        - ContextWindowExceededError (fast path after ModelProviderError.classify)
        - Client errors (400, 401, 403, 404, 413, 422) that won't change on retry
        - Context window/token limit patterns in error message (defense-in-depth)

        Retryable errors include:
        - Rate limit errors (429)
        - Server errors (500, 502, 503, 504)
        - Anything else not explicitly non-retryable
        """
        # Fast path: already classified by ModelProviderError.classify()
        if isinstance(error, ContextWindowExceededError):
            return False

        if error.status_code in ModelProviderError.NON_RETRYABLE_STATUS_CODES:
            return False

        # Defense-in-depth: catch context window errors even if not pre-classified
        error_msg = str(error.message).lower()
        if any(pattern in error_msg for pattern in ModelProviderError.CONTEXT_WINDOW_PATTERNS):
            return False

        return True

    def _invoke_with_retry(self, **kwargs) -> ModelResponse:
        """
        Invoke the model with retry logic for ModelProviderError.

        This method wraps the invoke() call and retries on ModelProviderError
        with optional exponential backoff.
        """
        last_exception: Optional[ModelProviderError] = None
        retries_with_guidance_count = kwargs.pop("retries_with_guidance_count", 0)

        for attempt in range(self.retries + 1):
            try:
                return self.invoke(**kwargs)
            except ModelProviderError as e:
                last_exception = ModelProviderError.classify(e)
                # Check if error is non-retryable
                if not self._is_retryable_error(last_exception):
                    log_error(f"Non-retryable model provider error: {str(e)}")
                    raise last_exception from e
                if attempt < self.retries:
                    delay = self._get_retry_delay(attempt)
                    log_warning(
                        f"Model provider error (attempt {attempt + 1}/{self.retries + 1}): {last_exception}. Retrying in {delay}s...: {e}",
                    )

                    sleep(delay)
                else:
                    if self.retries > 0:
                        log_error(f"Model provider error after {self.retries + 1} attempts: {str(e)}")
            except RetryableModelProviderError as e:
                current_count = retries_with_guidance_count
                if current_count >= self.retry_with_guidance_limit:
                    raise ModelProviderError(
                        message=f"Max retries with guidance reached. Error: {e.original_error}",
                        model_name=self.name,
                        model_id=self.id,
                    )
                kwargs.pop("retry_with_guidance", None)
                kwargs["retries_with_guidance_count"] = current_count + 1

                # Append the guidance message to help the model avoid the error in the next invoke.
                kwargs["messages"].append(Message(role="user", content=e.retry_guidance_message, temporary=True))

                return self._invoke_with_retry(**kwargs, retry_with_guidance=True)

        # If we've exhausted all retries, raise the last exception
        raise last_exception  # type: ignore

    async def _ainvoke_with_retry(self, **kwargs) -> ModelResponse:
        """
        Asynchronously invoke the model with retry logic for ModelProviderError.

        This method wraps the ainvoke() call and retries on ModelProviderError
        with optional exponential backoff.
        """
        last_exception: Optional[ModelProviderError] = None
        retries_with_guidance_count = kwargs.pop("retries_with_guidance_count", 0)

        for attempt in range(self.retries + 1):
            try:
                return await self.ainvoke(**kwargs)
            except ModelProviderError as e:
                last_exception = ModelProviderError.classify(e)
                # Check if error is non-retryable
                if not self._is_retryable_error(last_exception):
                    log_error(f"Non-retryable model provider error: {str(e)}")
                    raise last_exception from e
                if attempt < self.retries:
                    delay = self._get_retry_delay(attempt)
                    log_warning(
                        f"Model provider error (attempt {attempt + 1}/{self.retries + 1}): {last_exception}. Retrying in {delay}s...: {e}",
                    )

                    await asyncio.sleep(delay)
                else:
                    if self.retries > 0:
                        log_error(f"Model provider error after {self.retries + 1} attempts: {str(e)}")
            except RetryableModelProviderError as e:
                current_count = retries_with_guidance_count
                if current_count >= self.retry_with_guidance_limit:
                    raise ModelProviderError(
                        message=f"Max retries with guidance reached. Error: {e.original_error}",
                        model_name=self.name,
                        model_id=self.id,
                    )

                kwargs.pop("retry_with_guidance", None)
                kwargs["retries_with_guidance_count"] = current_count + 1

                # Append the guidance message to help the model avoid the error in the next invoke.
                kwargs["messages"].append(Message(role="user", content=e.retry_guidance_message, temporary=True))

                return await self._ainvoke_with_retry(**kwargs, retry_with_guidance=True)

        # If we've exhausted all retries, raise the last exception
        raise last_exception  # type: ignore

    def _invoke_stream_with_retry(self, **kwargs) -> Iterator[ModelResponse]:
        """
        Invoke the model stream with retry logic for ModelProviderError.

        This method wraps the invoke_stream() call and retries on ModelProviderError
        with optional exponential backoff. Note that retries restart the entire stream.
        """
        last_exception: Optional[ModelProviderError] = None
        retries_with_guidance_count = kwargs.pop("retries_with_guidance_count", 0)

        for attempt in range(self.retries + 1):
            try:
                yield from self.invoke_stream(**kwargs)
                return  # Success, exit the retry loop
            except ModelProviderError as e:
                last_exception = ModelProviderError.classify(e)
                # Check if error is non-retryable (e.g., context window exceeded, auth errors)
                if not self._is_retryable_error(last_exception):
                    log_error(f"Non-retryable model provider error: {str(e)}")
                    raise last_exception from e
                if attempt < self.retries:
                    delay = self._get_retry_delay(attempt)
                    log_warning(
                        f"Model provider error during stream (attempt {attempt + 1}/{self.retries + 1}): {last_exception}. : {e}"
                        f"Retrying in {delay}s...: {e}",
                    )

                    sleep(delay)
                else:
                    if self.retries > 0:
                        log_error(f"Model provider error after {self.retries + 1} attempts: {str(e)}")
            except RetryableModelProviderError as e:
                current_count = retries_with_guidance_count
                if current_count >= self.retry_with_guidance_limit:
                    raise ModelProviderError(
                        message=f"Max retries with guidance reached. Error: {e.original_error}",
                        model_name=self.name,
                        model_id=self.id,
                    )

                kwargs.pop("retry_with_guidance", None)
                kwargs["retries_with_guidance_count"] = current_count + 1

                # Append the guidance message to help the model avoid the error in the next invoke.
                kwargs["messages"].append(Message(role="user", content=e.retry_guidance_message, temporary=True))

                yield from self._invoke_stream_with_retry(**kwargs, retry_with_guidance=True)
                return  # Success, exit after regeneration

        # If we've exhausted all retries, raise the last exception
        raise last_exception  # type: ignore

    async def _ainvoke_stream_with_retry(self, **kwargs) -> AsyncIterator[ModelResponse]:
        """
        Asynchronously invoke the model stream with retry logic for ModelProviderError.

        This method wraps the ainvoke_stream() call and retries on ModelProviderError
        with optional exponential backoff. Note that retries restart the entire stream.
        """
        last_exception: Optional[ModelProviderError] = None
        retries_with_guidance_count = kwargs.pop("retries_with_guidance_count", 0)

        for attempt in range(self.retries + 1):
            try:
                async for response in self.ainvoke_stream(**kwargs):
                    yield response
                return  # Success, exit the retry loop
            except ModelProviderError as e:
                last_exception = ModelProviderError.classify(e)
                # Check if error is non-retryable
                if not self._is_retryable_error(last_exception):
                    log_error(f"Non-retryable model provider error: {str(e)}")
                    raise last_exception from e
                if attempt < self.retries:
                    delay = self._get_retry_delay(attempt)
                    log_warning(
                        f"Model provider error during stream (attempt {attempt + 1}/{self.retries + 1}): {last_exception}. : {e}"
                        f"Retrying in {delay}s...: {e}",
                    )

                    await asyncio.sleep(delay)
                else:
                    if self.retries > 0:
                        log_error(f"Model provider error after {self.retries + 1} attempts: {str(e)}")
            except RetryableModelProviderError as e:
                current_count = retries_with_guidance_count
                if current_count >= self.retry_with_guidance_limit:
                    raise ModelProviderError(
                        message=f"Max retries with guidance reached. Error: {e.original_error}",
                        model_name=self.name,
                        model_id=self.id,
                    )

                kwargs.pop("retry_with_guidance", None)
                kwargs["retries_with_guidance_count"] = current_count + 1

                # Append the guidance message to help the model avoid the error in the next invoke.
                kwargs["messages"].append(Message(role="user", content=e.retry_guidance_message, temporary=True))

                async for response in self._ainvoke_stream_with_retry(**kwargs, retry_with_guidance=True):
                    yield response
                return  # Success, exit after regeneration

        # If we've exhausted all retries, raise the last exception
        raise last_exception  # type: ignore

    def to_dict(self) -> Dict[str, Any]:
        fields = {"name", "id", "provider"}
        _dict = {field: getattr(self, field) for field in fields if getattr(self, field) is not None}
        return _dict

    def _remove_temporary_messages(self, messages: List[Message]) -> None:
        """Remove temporary messages from the given list.

        Args:
            messages: The list of messages to filter (modified in place).
        """
        messages[:] = [m for m in messages if not m.temporary]

    def get_provider(self) -> str:
        return self.provider or self.name or self.__class__.__name__

    def _get_model_cache_key(self, messages: List[Message], stream: bool, **kwargs: Any) -> str:
        """Generate a cache key based on model messages and core parameters."""
        message_data = []
        for msg in messages:
            msg_dict = {
                "role": msg.role,
                "content": msg.content,
            }
            message_data.append(msg_dict)

        # Include tools parameter in cache key
        has_tools = bool(kwargs.get("tools"))

        cache_data = {
            "model_id": self.id,
            "messages": message_data,
            "has_tools": has_tools,
            "response_format": kwargs.get("response_format"),
            "stream": stream,
        }

        def _cache_default(obj: Any) -> Any:
            if isinstance(obj, type):
                if issubclass(obj, BaseModel):
                    try:
                        return obj.model_json_schema()
                    except PydanticUserError:
                        # Some models (e.g. arbitrary types, Callable fields) have no JSON schema
                        return f"{obj.__module__}.{obj.__qualname__}"
                return obj.__name__
            if hasattr(obj, "model_dump"):
                return obj.model_dump()
            raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

        cache_str = json.dumps(cache_data, sort_keys=True, default=_cache_default)
        return md5(cache_str.encode()).hexdigest()

    def _get_model_cache_file_path(self, cache_key: str) -> Path:
        """Get the file path for a cache key."""
        if self.cache_dir:
            cache_dir = Path(self.cache_dir)
        else:
            cache_dir = Path.home() / ".agno" / "cache" / "model_responses"

        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir / f"{cache_key}.json"

    def _get_cached_model_response(self, cache_key: str) -> Optional[Dict[str, Any]]:
        """Retrieve a cached response if it exists and is not expired."""
        cache_file = self._get_model_cache_file_path(cache_key)

        if not cache_file.exists():
            return None

        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_data = json.load(f)

            # Check TTL if set (None means no expiration)
            if self.cache_ttl is not None:
                if time() - cached_data["timestamp"] > self.cache_ttl:
                    return None

            return cached_data
        except Exception:
            return None

    def _save_model_response_to_cache(self, cache_key: str, result: ModelResponse, is_streaming: bool = False) -> None:
        """Save a model response to cache."""
        try:
            cache_file = self._get_model_cache_file_path(cache_key)

            cache_data = {
                "timestamp": int(time()),
                "is_streaming": is_streaming,
                "result": result.to_dict(),
            }
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(cache_data, f)
        except Exception:
            pass

    def _save_streaming_responses_to_cache(self, cache_key: str, responses: List[ModelResponse]) -> None:
        """Save streaming responses to cache."""
        cache_file = self._get_model_cache_file_path(cache_key)

        cache_data = {
            "timestamp": int(time()),
            "is_streaming": True,
            "streaming_responses": [r.to_dict() for r in responses],
        }

        try:
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump(cache_data, f)
        except Exception:
            pass

    def _model_response_from_cache(self, cached_data: Dict[str, Any]) -> ModelResponse:
        """Reconstruct a ModelResponse from cached data."""
        return ModelResponse.from_dict(cached_data["result"])

    def _streaming_responses_from_cache(self, cached_data: list) -> Iterator[ModelResponse]:
        """Reconstruct streaming responses from cached data."""
        for cached_response in cached_data:
            yield ModelResponse.from_dict(cached_response)

    @abstractmethod
    def invoke(self, *args, **kwargs) -> ModelResponse:
        pass

    @abstractmethod
    async def ainvoke(self, *args, **kwargs) -> ModelResponse:
        pass

    @abstractmethod
    def invoke_stream(self, *args, **kwargs) -> Iterator[ModelResponse]:
        pass

    @abstractmethod
    def ainvoke_stream(self, *args, **kwargs) -> AsyncIterator[ModelResponse]:
        pass

    @abstractmethod
    def _parse_provider_response(self, response: Any, **kwargs) -> ModelResponse:
        """
        Parse the raw response from the model provider into a ModelResponse.

        Args:
            response: Raw response from the model provider

        Returns:
            ModelResponse: Parsed response data
        """
        pass

    @abstractmethod
    def _parse_provider_response_delta(self, response: Any) -> ModelResponse:
        """
        Parse the streaming response from the model provider into ModelResponse objects.

        Args:
            response: Raw response chunk from the model provider

        Returns:
            ModelResponse: Parsed response delta
        """
        pass

    @staticmethod
    def _tool_name(t: Dict[str, Any]) -> str:
        """Extract a tool's name for deterministic sorting."""
        fn = t.get("function")
        if isinstance(fn, dict):
            return str(fn.get("name", ""))
        return str(t.get("name", ""))

    def _format_tools(self, tools: Optional[List[Union[Function, dict]]]) -> List[Dict[str, Any]]:
        _tool_dicts = []
        for tool in tools or []:
            if isinstance(tool, Function):
                _tool_dicts.append({"type": "function", "function": self._format_function(tool)})
            else:
                # If a dict is passed, it is a builtin tool
                _tool_dicts.append(tool)
        # Deterministic ordering so prompt caching gets consistent cache hits.
        # Applies across providers — Anthropic, OpenAI, and Gemini prompt/context
        # caching all require stable request prefixes.
        _tool_dicts.sort(key=self._tool_name)
        return _tool_dicts

    def _format_function(self, function: Function) -> Dict[str, Any]:
        """The function definition sent in a request."""
        return function.to_dict()

    def _ensure_message_metrics_initialized(self, assistant_message: Message) -> None:
        """
        Ensure message metrics are initialized and timer is started.

        Args:
            assistant_message: The assistant message to initialize metrics for
        """
        if assistant_message.metrics is None:
            assistant_message.metrics = MessageMetrics()
        if assistant_message.metrics.timer is None or assistant_message.metrics.timer.start_time is None:
            assistant_message.metrics.start_timer()

    def count_tokens(
        self,
        messages: List[Message],
        tools: Optional[Sequence[Union[Function, Dict[str, Any]]]] = None,
        output_schema: Optional[Union[Dict, Type[BaseModel]]] = None,
    ) -> int:
        from agno.utils.tokens import count_tokens

        return count_tokens(
            messages,
            tools=list(tools) if tools else None,
            model_id=self.id,
            output_schema=output_schema,
        )

    async def acount_tokens(
        self,
        messages: List[Message],
        tools: Optional[Sequence[Union[Function, Dict[str, Any]]]] = None,
        output_schema: Optional[Union[Dict, Type[BaseModel]]] = None,
    ) -> int:
        return self.count_tokens(messages, tools, output_schema=output_schema)

    def response(
        self,
        messages: List[Message],
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Union[Function, dict]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        tool_call_limit: Optional[int] = None,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        send_media_to_model: bool = True,
        compression_manager: Optional["CompressionManager"] = None,
        result_store: Optional["ResultStore"] = None,
        after_tool_results: Optional[Callable[["ModelResponse"], None]] = None,
    ) -> ModelResponse:
        """
        Generate a response from the model.

        Args:
            messages: List of messages to send to the model
            response_format: Response format to use
            tools: List of tools to use. This includes the original Function objects and dicts for built-in tools.
            tool_choice: Tool choice to use
            tool_call_limit: Tool call limit
            run_response: Run response to use
            send_media_to_model: Whether to send media to the model
            after_tool_results: Optional callback invoked once per tool batch, after tool result
                messages are appended to ``messages`` and before the next model call (or break).
                Receives the current ``ModelResponse`` (with accumulated ``tool_executions``)
                as its single argument. Used by Agent-level checkpointing
                (``checkpoint="tool-batch"``) to persist mid-run state. Exceptions are caught and
                logged — a failed callback must not kill the run.
        """
        # Check cache if enabled
        if self.cache_response:
            cache_key = self._get_model_cache_key(messages, stream=False, response_format=response_format, tools=tools)
            cached_data = self._get_cached_model_response(cache_key)

            if cached_data and not _steers_wait(after_tool_results):
                log_info("Cache hit for model response")
                return self._model_response_from_cache(cached_data)

        log_debug(f"{self.get_provider()} Response Start", center=True, symbol="-")
        log_debug(f"Model: {self.id}", center=True, symbol="-")

        _log_messages(messages)
        model_response = ModelResponse()

        function_call_count = 0
        # Whether the run took a steer in: what it answers then is not the answer to its input alone
        steered = False

        _tool_dicts = self._format_tools(tools) if tools is not None else []
        _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)} if tools is not None else {}

        _compress_tool_results = compression_manager is not None and compression_manager.compress_tool_results
        _compression_manager = compression_manager if _compress_tool_results else None

        while True:
            # Compress tool results if compression is enabled and threshold is met
            if _compression_manager is not None and _compression_manager.should_compress(
                messages, tools, model=self, response_format=response_format
            ):
                _compression_manager.compress(
                    messages, run_metrics=run_response.metrics if run_response is not None else None
                )

            # Get response from model
            assistant_message = Message(role=self.assistant_message_role)
            # Initialize message metrics and start timer before model call
            self._ensure_message_metrics_initialized(assistant_message)
            try:
                self._process_model_response(
                    messages=messages,
                    assistant_message=assistant_message,
                    model_response=model_response,
                    response_format=response_format,
                    tools=_tool_dicts,
                    tool_choice=tool_choice or self._tool_choice,
                    run_response=run_response,
                    compress_tool_results=_compress_tool_results,
                )
            except ModelProviderError as e:
                # What the tool loop gathered before this call failed. A caller that shrinks the
                # request and calls again starts a new response, and needs it carried over.
                e.partial_response = model_response
                raise

            # Accumulate metrics for non-stream responses
            if run_response is not None and model_response.response_usage is not None:
                from agno.metrics import accumulate_model_metrics

                accumulate_model_metrics(model_response, self, self.model_type, run_response.metrics)

            # Add assistant message to messages
            messages.append(assistant_message)

            # Log response and metrics
            assistant_message.log(metrics=True, use_compressed_content=_compress_tool_results)

            # Handle tool calls if present
            if assistant_message.tool_calls:
                # Prepare function calls
                function_calls_to_run = self._prepare_function_calls(
                    assistant_message=assistant_message,
                    messages=messages,
                    model_response=model_response,
                    functions=_functions,
                )
                function_call_results: List[Message] = []

                # Execute function calls
                for function_call_response in self.run_function_calls(
                    function_calls=function_calls_to_run,
                    function_call_results=function_call_results,
                    current_function_call_count=function_call_count,
                    function_call_limit=tool_call_limit,
                    result_store=result_store,
                ):
                    if isinstance(function_call_response, ModelResponse):
                        # The session state is updated by the function call
                        if function_call_response.updated_session_state is not None:
                            model_response.updated_session_state = function_call_response.updated_session_state

                        # Media artifacts are generated by the function call
                        if function_call_response.images is not None:
                            if model_response.images is None:
                                model_response.images = []
                            model_response.images.extend(function_call_response.images)

                        if function_call_response.audios is not None:
                            if model_response.audios is None:
                                model_response.audios = []
                            model_response.audios.extend(function_call_response.audios)

                        if function_call_response.videos is not None:
                            if model_response.videos is None:
                                model_response.videos = []
                            model_response.videos.extend(function_call_response.videos)

                        if function_call_response.files is not None:
                            if model_response.files is None:
                                model_response.files = []
                            model_response.files.extend(function_call_response.files)

                        if (
                            function_call_response.event
                            in [
                                ModelResponseEvent.tool_call_completed.value,
                                ModelResponseEvent.tool_call_paused.value,
                            ]
                            and function_call_response.tool_executions is not None
                        ):
                            # Record the tool execution in the model response
                            if model_response.tool_executions is None:
                                model_response.tool_executions = []
                            model_response.tool_executions.extend(function_call_response.tool_executions)

                            # If the tool is currently paused (HITL flow), add the requirement to the run response
                            if (
                                function_call_response.event == ModelResponseEvent.tool_call_paused.value
                                and run_response is not None
                            ):
                                current_tool_execution = function_call_response.tool_executions[-1]
                                if run_response.requirements is None:
                                    run_response.requirements = []
                                run_response.requirements.append(RunRequirement(tool_execution=current_tool_execution))

                        elif function_call_response.event not in [
                            ModelResponseEvent.tool_call_started.value,
                            ModelResponseEvent.tool_call_completed.value,
                        ]:
                            if function_call_response.content:
                                model_response.content += function_call_response.content  # type: ignore

                # Add a function call for each successful execution
                function_call_count += self._limit_charge_for(function_call_results, result_store)

                # Format and add results to messages
                self.format_function_call_results(
                    messages=messages,
                    function_call_results=function_call_results,
                    compress_tool_results=_compress_tool_results,
                    **model_response.extra or {},
                )

                if any(msg.images or msg.videos or msg.audio or msg.files for msg in function_call_results):
                    # Handle function call media
                    self._handle_function_call_media(
                        messages=messages,
                        function_call_results=function_call_results,
                        send_media_to_model=send_media_to_model,
                    )

                for function_call_result in function_call_results:
                    function_call_result.log(metrics=True, use_compressed_content=_compress_tool_results)

                # Check if we should stop after tool calls
                if any(m.stop_after_tool_call for m in function_call_results):
                    # A steer sent while the tool ran is answered before the tool ends the run. It was
                    # accepted, and would never be read otherwise. What the tool showed as the run's
                    # answer is dropped with the rest: the answer to the steer is the run's.
                    if _steered_before_stop(after_tool_results, model_response):
                        steered = True
                        continue
                    break

                # Per-turn checkpoint hook: post-gather barrier. Tool results have been
                # appended to messages; fire the hook before deciding whether to loop or break.
                # Failure to checkpoint must not kill a working run — log and continue.
                if after_tool_results is not None:
                    taken_in = _steers_taken_in(after_tool_results)
                    try:
                        after_tool_results(model_response)
                    except Exception as e:
                        log_error(f"after_tool_results callback failed: {e}")
                    steered = steered or _steers_taken_in(after_tool_results) > taken_in

                # If we have any tool calls that require confirmation, break the loop
                if any(tc.requires_confirmation for tc in model_response.tool_executions or []):
                    break

                # If we have any tool calls that require external execution, break the loop
                if any(tc.external_execution_required for tc in model_response.tool_executions or []):
                    break

                # If we have any tool calls that require user input, break the loop
                if any(tc.requires_user_input for tc in model_response.tool_executions or []):
                    break

                # Check if run_response has requirements (e.g., from member agent HITL)
                # This handles cases where a tool (like delegate_task_to_member) propagates
                # HITL requirements from a member agent to the team's run_response
                if run_response is not None and run_response.requirements:
                    if any(not req.is_resolved() for req in run_response.requirements):
                        break

                # Continue loop to get next response
                continue

            # No tool calls: the model has answered. A steer sent while it did is taken in here.
            if _steered_before_stop(after_tool_results, model_response):
                # A response a steer changed is not cached.
                steered = True
                continue
            break

        log_debug(f"{self.get_provider()} Response End", center=True, symbol="-")

        # Save to cache if enabled. A response a steer changed is not cached: the cache is keyed on
        # the run's input, and the next run with that input has no steer to answer.
        if self.cache_response and not steered:
            self._save_model_response_to_cache(cache_key, model_response, is_streaming=False)

        return model_response

    async def aresponse(
        self,
        messages: List[Message],
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Union[Function, dict]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        tool_call_limit: Optional[int] = None,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        send_media_to_model: bool = True,
        compression_manager: Optional["CompressionManager"] = None,
        result_store: Optional["ResultStore"] = None,
        after_tool_results: Optional[Callable[["ModelResponse"], Awaitable[None]]] = None,
        interrupt: Optional[RunInterrupt] = None,
    ) -> ModelResponse:
        """
        Generate an asynchronous response from the model.

        ``interrupt``: when set, a steer sent with ``interrupt=True`` stops the model call or
        the tool batch in progress. ``after_tool_results`` is then also invoked after a stopped
        model call, so the run takes the steer in before the model is asked again.

        ``after_tool_results``: optional async callback invoked once per tool batch, after tool
        result messages are appended to ``messages`` and before the next model call (or break).
        Receives the current ``ModelResponse`` (with accumulated ``tool_executions``) as its
        single argument. Used by Agent-level checkpointing (``checkpoint="tool-batch"``) to persist
        mid-run state. Exceptions are caught and logged — a failed callback must not kill the run.
        """

        # Check cache if enabled
        if self.cache_response:
            cache_key = self._get_model_cache_key(messages, stream=False, response_format=response_format, tools=tools)
            cached_data = self._get_cached_model_response(cache_key)

            if cached_data and not await _asteers_wait(after_tool_results):
                log_info("Cache hit for model response")
                return self._model_response_from_cache(cached_data)

        log_debug(f"{self.get_provider()} Async Response Start", center=True, symbol="-")
        log_debug(f"Model: {self.id}", center=True, symbol="-")
        _log_messages(messages)
        model_response = ModelResponse()

        _tool_dicts = self._format_tools(tools) if tools is not None else []
        _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)} if tools is not None else {}

        _compress_tool_results = compression_manager is not None and compression_manager.compress_tool_results
        _compression_manager = compression_manager if _compress_tool_results else None

        function_call_count = 0
        # Whether the run took a steer in: what it answers then is not the answer to its input alone
        steered = False

        while True:
            # Compress existing tool results BEFORE making API call to avoid context overflow
            if _compression_manager is not None and await _compression_manager.ashould_compress(
                messages, tools, model=self, response_format=response_format
            ):
                await _compression_manager.acompress(
                    messages, run_metrics=run_response.metrics if run_response is not None else None
                )

            # Get response from model
            assistant_message = Message(role=self.assistant_message_role)
            # Initialize message metrics and start timer before model call
            self._ensure_message_metrics_initialized(assistant_message)
            # What the response holds before this call answers into it (see _drop_superseded_answer)
            _answered_before = (
                {name: getattr(model_response, name) for name in _ANSWER_FIELDS} if interrupt is not None else {}
            )
            try:
                _model_call = self._aprocess_model_response(
                    messages=messages,
                    assistant_message=assistant_message,
                    model_response=model_response,
                    response_format=response_format,
                    tools=_tool_dicts,
                    tool_choice=tool_choice or self._tool_choice,
                    run_response=run_response,
                    compress_tool_results=_compress_tool_results,
                )
                if interrupt is None:
                    await _model_call
                else:
                    await arun_interruptible(_model_call, interrupt)
            except RunInterrupted:
                # A steer stopped the model call. Its answer is dropped: the run takes the
                # steer in and asks the model again.
                await self._atake_interrupt(interrupt, after_tool_results, model_response, messages)  # type: ignore[arg-type]
                continue
            except ModelProviderError as e:
                # What the tool loop gathered before this call failed. A caller that shrinks the
                # request and calls again starts a new response, and needs it carried over.
                e.partial_response = model_response
                raise

            # Accumulate metrics for non-stream responses
            if run_response is not None and model_response.response_usage is not None:
                from agno.metrics import accumulate_model_metrics

                accumulate_model_metrics(model_response, self, self.model_type, run_response.metrics)

            # Add assistant message to messages
            messages.append(assistant_message)

            # Log response and metrics
            assistant_message.log(metrics=True)

            # Handle tool calls if present
            if assistant_message.tool_calls:
                # Prepare function calls
                function_calls_to_run = self._prepare_function_calls(
                    assistant_message=assistant_message,
                    messages=messages,
                    model_response=model_response,
                    functions=_functions,
                )
                function_call_results: List[Message] = []

                # Execute function calls
                if interrupt is None:
                    _function_call_responses = self.arun_function_calls(
                        function_calls=function_calls_to_run,
                        function_call_results=function_call_results,
                        current_function_call_count=function_call_count,
                        function_call_limit=tool_call_limit,
                        result_store=result_store,
                    )
                else:
                    _function_call_responses = self._arun_function_calls_until_interrupted(
                        interrupt,
                        function_calls_to_run,
                        function_call_results,
                        current_function_call_count=function_call_count,
                        function_call_limit=tool_call_limit,
                        result_store=result_store,
                    )
                # The content before this batch shows any result (see the stop_after_tool_call check below)
                _content_before_batch = model_response.content
                async for function_call_response in _function_call_responses:
                    if isinstance(function_call_response, ModelResponse):
                        # The session state is updated by the function call
                        if function_call_response.updated_session_state is not None:
                            model_response.updated_session_state = function_call_response.updated_session_state

                        # Media artifacts are generated by the function call
                        if function_call_response.images is not None:
                            if model_response.images is None:
                                model_response.images = []
                            model_response.images.extend(function_call_response.images)

                        if function_call_response.audios is not None:
                            if model_response.audios is None:
                                model_response.audios = []
                            model_response.audios.extend(function_call_response.audios)

                        if function_call_response.videos is not None:
                            if model_response.videos is None:
                                model_response.videos = []
                            model_response.videos.extend(function_call_response.videos)

                        if function_call_response.files is not None:
                            if model_response.files is None:
                                model_response.files = []
                            model_response.files.extend(function_call_response.files)

                        if (
                            function_call_response.event
                            in [
                                ModelResponseEvent.tool_call_completed.value,
                                ModelResponseEvent.tool_call_paused.value,
                            ]
                            and function_call_response.tool_executions is not None
                        ):
                            if model_response.tool_executions is None:
                                model_response.tool_executions = []
                            model_response.tool_executions.extend(function_call_response.tool_executions)

                            # If the tool is currently paused (HITL flow), add the requirement to the run response
                            if (
                                function_call_response.event == ModelResponseEvent.tool_call_paused.value
                                and run_response is not None
                            ):
                                current_tool_execution = function_call_response.tool_executions[-1]
                                if run_response.requirements is None:
                                    run_response.requirements = []
                                run_response.requirements.append(RunRequirement(tool_execution=current_tool_execution))

                        elif function_call_response.event not in [
                            ModelResponseEvent.tool_call_started.value,
                            ModelResponseEvent.tool_call_completed.value,
                        ]:
                            if function_call_response.content:
                                model_response.content += function_call_response.content  # type: ignore

                # Add a function call for each successful execution
                function_call_count += self._limit_charge_for(function_call_results, result_store)

                # Format and add results to messages
                self.format_function_call_results(
                    messages=messages,
                    function_call_results=function_call_results,
                    compress_tool_results=_compress_tool_results,
                    **model_response.extra or {},
                )

                if any(msg.images or msg.videos or msg.audio or msg.files for msg in function_call_results):
                    # Handle function call media
                    self._handle_function_call_media(
                        messages=messages,
                        function_call_results=function_call_results,
                        send_media_to_model=send_media_to_model,
                    )

                for function_call_result in function_call_results:
                    function_call_result.log(metrics=True, use_compressed_content=_compress_tool_results)

                # Check if we should stop after tool calls
                if any(m.stop_after_tool_call for m in function_call_results):
                    # A steer that asks the run to stop is answered before a finished tool ends the run:
                    # the person replaced the request the tool was finishing. It may have stopped this
                    # batch, or have waited for a batch that could not be stopped.
                    if (
                        interrupt is not None
                        and await interrupt.acheck()
                        and await self._atake_interrupt(interrupt, after_tool_results, model_response, messages)
                    ):
                        # The batch showed its results as the answer the run would end on. The run
                        # goes on, so they are tool results only and the answer to the steer is not
                        # appended to them.
                        model_response.content = _content_before_batch
                        continue
                    # A steer sent while the tool ran is answered before the tool ends the run. It was
                    # accepted, and would never be read otherwise. What the tool showed as the run's
                    # answer is dropped with the rest: the answer to the steer is the run's.
                    if await _asteered_before_stop(after_tool_results, model_response):
                        steered = True
                        continue
                    break

                # Per-turn checkpoint hook: post-gather barrier. Tool results have been
                # appended to messages; fire the hook before deciding whether to loop or break.
                # Failure to checkpoint must not kill a working run — log and continue.
                if after_tool_results is not None:
                    taken_in = _steers_taken_in(after_tool_results)
                    try:
                        await after_tool_results(model_response)
                    except Exception as e:
                        log_error(f"after_tool_results callback failed: {e}")
                    steered = steered or _steers_taken_in(after_tool_results) > taken_in
                if interrupt is not None:
                    # A steer that stopped this batch was taken in with its results, just above.
                    interrupt.reset()

                # If we have any tool calls that require confirmation, break the loop
                if any(tc.requires_confirmation for tc in model_response.tool_executions or []):
                    break

                # If we have any tool calls that require external execution, break the loop
                if any(tc.external_execution_required for tc in model_response.tool_executions or []):
                    break

                # If we have any tool calls that require user input, break the loop
                if any(tc.requires_user_input for tc in model_response.tool_executions or []):
                    break

                # Check if run_response has requirements (e.g., from member agent HITL)
                # This handles cases where a tool (like delegate_task_to_member) propagates
                # HITL requirements from a member agent to the team's run_response
                if run_response is not None and run_response.requirements:
                    if any(not req.is_resolved() for req in run_response.requirements):
                        break

                # Continue loop to get next response
                continue

            # A steer that asks the run to stop arrived as the model finished its answer: the
            # run takes it in and the model answers it, instead of ending without it.
            if interrupt is not None and await interrupt.acheck():
                if await self._atake_interrupt(interrupt, after_tool_results, model_response, messages):
                    self._drop_superseded_answer(model_response, _answered_before)
                    continue

            # No tool calls: the model has answered. A steer sent while it did is taken in here.
            if await _asteered_before_stop(after_tool_results, model_response):
                # A response a steer changed is not cached.
                steered = True
                continue
            break

        log_debug(f"{self.get_provider()} Async Response End", center=True, symbol="-")

        # Save to cache if enabled. A response a steer changed is not cached: the cache is keyed on
        # the run's input, and the next run with that input has no steer to answer.
        if self.cache_response and not steered and not (interrupt is not None and interrupt.interrupted):
            self._save_model_response_to_cache(cache_key, model_response, is_streaming=False)

        return model_response

    def _process_model_response(
        self,
        messages: List[Message],
        assistant_message: Message,
        model_response: ModelResponse,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        compress_tool_results: bool = False,
    ) -> None:
        """
        Process a single model response, populating the assistant message and the model response.
        """
        # Generate response with retry logic for ModelProviderError
        provider_response = self._invoke_with_retry(
            assistant_message=assistant_message,
            messages=messages,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice or self._tool_choice,
            run_response=run_response,
            compress_tool_results=compress_tool_results,
        )

        # Set TTFT after response arrives (guard ensures first-call-wins)
        if run_response and run_response.metrics:
            run_response.metrics.set_time_to_first_token()

        # Populate the assistant message
        self._populate_assistant_message(assistant_message=assistant_message, provider_response=provider_response)

        # Update model response with assistant message content and audio
        if assistant_message.content is not None:
            if model_response.content is None:
                model_response.content = assistant_message.get_content_string()
            else:
                model_response.content += assistant_message.get_content_string()
        if assistant_message.reasoning_content is not None:
            model_response.reasoning_content = assistant_message.reasoning_content
        if assistant_message.redacted_reasoning_content is not None:
            model_response.redacted_reasoning_content = assistant_message.redacted_reasoning_content
        if assistant_message.citations is not None:
            model_response.citations = assistant_message.citations
        if assistant_message.audio_output is not None:
            if isinstance(assistant_message.audio_output, Audio):
                model_response.audio = assistant_message.audio_output
        if assistant_message.image_output is not None:
            model_response.images = [assistant_message.image_output]
        if assistant_message.video_output is not None:
            model_response.videos = [assistant_message.video_output]
        if provider_response.extra is not None:
            if model_response.extra is None:
                model_response.extra = {}
            model_response.extra.update(provider_response.extra)
        if provider_response.provider_data is not None:
            model_response.provider_data = provider_response.provider_data
        # Set on every call, so a call without usage does not re-count the previous call's usage
        model_response.response_usage = provider_response.response_usage
        # Providers (e.g. GeminiInteractions on the agent path) can produce
        # already-executed ToolExecution records server-side; carry them
        # through so run_response.tools / AgentOS UI sees the audit.
        if provider_response.tool_executions:
            if model_response.tool_executions is None:
                model_response.tool_executions = []
            model_response.tool_executions.extend(provider_response.tool_executions)

    async def _aprocess_model_response(
        self,
        messages: List[Message],
        assistant_message: Message,
        model_response: ModelResponse,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        compress_tool_results: bool = False,
    ) -> None:
        """
        Process a single async model response, populating the assistant message and the model response.
        """
        # Generate response with retry logic for ModelProviderError
        provider_response = await self._ainvoke_with_retry(
            messages=messages,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice or self._tool_choice,
            assistant_message=assistant_message,
            run_response=run_response,
            compress_tool_results=compress_tool_results,
        )

        # Set TTFT after response arrives (guard ensures first-call-wins)
        if run_response and run_response.metrics:
            run_response.metrics.set_time_to_first_token()

        # Populate the assistant message
        self._populate_assistant_message(assistant_message=assistant_message, provider_response=provider_response)

        # Update model response with assistant message content and audio
        if assistant_message.content is not None:
            if model_response.content is None:
                model_response.content = assistant_message.get_content_string()
            else:
                model_response.content += assistant_message.get_content_string()
        if assistant_message.reasoning_content is not None:
            model_response.reasoning_content = assistant_message.reasoning_content
        if assistant_message.redacted_reasoning_content is not None:
            model_response.redacted_reasoning_content = assistant_message.redacted_reasoning_content
        if assistant_message.citations is not None:
            model_response.citations = assistant_message.citations
        if assistant_message.audio_output is not None:
            if isinstance(assistant_message.audio_output, Audio):
                model_response.audio = assistant_message.audio_output
        if assistant_message.image_output is not None:
            model_response.images = [assistant_message.image_output]
        if assistant_message.video_output is not None:
            model_response.videos = [assistant_message.video_output]
        if provider_response.extra is not None:
            if model_response.extra is None:
                model_response.extra = {}
            model_response.extra.update(provider_response.extra)
        if provider_response.provider_data is not None:
            model_response.provider_data = provider_response.provider_data
        # Set on every call, so a call without usage does not re-count the previous call's usage
        model_response.response_usage = provider_response.response_usage
        # Providers (e.g. GeminiInteractions on the agent path) can produce
        # already-executed ToolExecution records server-side; carry them
        # through so run_response.tools / AgentOS UI sees the audit.
        if provider_response.tool_executions:
            if model_response.tool_executions is None:
                model_response.tool_executions = []
            model_response.tool_executions.extend(provider_response.tool_executions)

    def _populate_assistant_message(
        self,
        assistant_message: Message,
        provider_response: ModelResponse,
    ) -> Message:
        """
        Populate an assistant message with the provider response data.

        Args:
            assistant_message: The assistant message to populate
            provider_response: Parsed response from the model provider

        Returns:
            Message: The populated assistant message
        """
        if provider_response.role is not None:
            assistant_message.role = provider_response.role

        # Add content to assistant message
        if provider_response.content is not None:
            assistant_message.content = provider_response.content
            # Set time_to_first_token when we receive content if not already set
            if assistant_message.metrics is not None and assistant_message.metrics.time_to_first_token is None:
                assistant_message.metrics.set_time_to_first_token()

        # Add tool calls to assistant message
        if provider_response.tool_calls is not None and len(provider_response.tool_calls) > 0:
            # Ensure every tool call has an id — some providers (e.g. Ollama) omit it
            for tc in provider_response.tool_calls:
                if not tc.get("id"):
                    tc["id"] = str(uuid4())
            assistant_message.tool_calls = provider_response.tool_calls

        # Add audio to assistant message
        if provider_response.audio is not None:
            assistant_message.audio_output = provider_response.audio

        # Add image to assistant message
        if provider_response.images is not None:
            if provider_response.images:
                assistant_message.image_output = provider_response.images[-1]  # Taking last (most recent) image

        # Add video to assistant message
        if provider_response.videos is not None:
            if provider_response.videos:
                assistant_message.video_output = provider_response.videos[-1]  # Taking last (most recent) video

        if provider_response.files is not None:
            if provider_response.files:
                assistant_message.file_output = provider_response.files[-1]  # Taking last (most recent) file

        if provider_response.audios is not None:
            if provider_response.audios:
                assistant_message.audio_output = provider_response.audios[-1]  # Taking last (most recent) audio

        # Add redacted thinking content to assistant message
        if provider_response.redacted_reasoning_content is not None:
            assistant_message.redacted_reasoning_content = provider_response.redacted_reasoning_content

        # Add reasoning content to assistant message
        if provider_response.reasoning_content is not None:
            assistant_message.reasoning_content = provider_response.reasoning_content

        # Add provider data to assistant message
        if provider_response.provider_data is not None:
            assistant_message.provider_data = provider_response.provider_data

        # Add citations to assistant message
        if provider_response.citations is not None:
            assistant_message.citations = provider_response.citations

        # Add usage metrics if provided
        if provider_response.response_usage is not None:
            self._ensure_message_metrics_initialized(assistant_message)
            # Update Metrics with usage data from response
            usage = provider_response.response_usage
            # Use in-place addition to preserve timer automatically
            assistant_message.metrics += usage
            # Set time_to_first_token if we have content and it's not already set
            if provider_response.content is not None and assistant_message.metrics.time_to_first_token is None:
                assistant_message.metrics.set_time_to_first_token()

        return assistant_message

    def process_response_stream(
        self,
        messages: List[Message],
        assistant_message: Message,
        stream_data: MessageData,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        compress_tool_results: bool = False,
    ) -> Iterator[ModelResponse]:
        """
        Process a streaming response from the model with retry logic for ModelProviderError.
        """

        for response_delta in self._invoke_stream_with_retry(
            messages=messages,
            assistant_message=assistant_message,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice or self._tool_choice,
            run_response=run_response,
            compress_tool_results=compress_tool_results,
        ):
            # Set TTFT when first chunk arrives (guard ensures first-call-wins)
            if run_response and run_response.metrics:
                run_response.metrics.set_time_to_first_token()
            for model_response_delta in self._populate_stream_data(
                stream_data=stream_data,
                model_response_delta=response_delta,
            ):
                yield model_response_delta

        # Populate assistant message from stream data after the stream ends
        self._populate_assistant_message_from_stream_data(assistant_message=assistant_message, stream_data=stream_data)

    def response_stream(
        self,
        messages: List[Message],
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Union[Function, dict]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        tool_call_limit: Optional[int] = None,
        stream_model_response: bool = True,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        send_media_to_model: bool = True,
        compression_manager: Optional["CompressionManager"] = None,
        result_store: Optional["ResultStore"] = None,
        after_tool_results: Optional[Callable[["ModelResponse"], None]] = None,
    ) -> Iterator[Union[ModelResponse, RunOutputEvent, TeamRunOutputEvent]]:
        """
        Generate a streaming response from the model.

        ``after_tool_results``: optional callback invoked once per tool batch, after tool result
        messages are appended to ``messages`` and before the next model call (or break). Receives
        the current ``ModelResponse`` (with accumulated ``tool_executions``) as its single
        argument. Used by Agent-level checkpointing (``checkpoint="tool-batch"``) to persist mid-run
        state. Exceptions are caught and logged — a failed callback must not kill the run.
        """
        # Check cache if enabled - capture key BEFORE streaming to avoid mismatch
        cache_key = None
        if self.cache_response:
            cache_key = self._get_model_cache_key(messages, stream=True, response_format=response_format, tools=tools)
            cached_data = self._get_cached_model_response(cache_key)

            if cached_data and not _steers_wait(after_tool_results):
                log_info("Cache hit for streaming model response")
                # Yield cached responses
                for response in self._streaming_responses_from_cache(cached_data["streaming_responses"]):
                    yield response
                return

            log_info("Cache miss for streaming model response")

        # Track streaming responses for caching
        streaming_responses: List[ModelResponse] = []

        log_debug(f"{self.get_provider()} Response Stream Start", center=True, symbol="-")
        log_debug(f"Model: {self.id}", center=True, symbol="-")
        _log_messages(messages)

        _tool_dicts = self._format_tools(tools) if tools is not None else []
        _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)} if tools is not None else {}

        _compress_tool_results = compression_manager is not None and compression_manager.compress_tool_results
        _compression_manager = compression_manager if _compress_tool_results else None

        function_call_count = 0
        # Whether the run took a steer in: what it answers then is not the answer to its input alone
        steered = False

        while True:
            # Compress existing tool results BEFORE invoke
            if _compression_manager is not None and _compression_manager.should_compress(
                messages, tools, model=self, response_format=response_format
            ):
                # Emit compression started event
                yield ModelResponse(event=ModelResponseEvent.compression_started.value)
                _compression_manager.compress(
                    messages, run_metrics=run_response.metrics if run_response is not None else None
                )
                # Emit compression completed event with stats
                yield ModelResponse(
                    event=ModelResponseEvent.compression_completed.value,
                    compression_stats=_compression_manager.stats.copy(),
                )

            assistant_message = Message(role=self.assistant_message_role)
            # Create assistant message and stream data
            stream_data = MessageData()
            model_response = ModelResponse()

            # Emit LLM request started event
            yield ModelResponse(event=ModelResponseEvent.model_request_started.value)

            if stream_model_response:
                # Initialize message metrics and start timer before model call
                stream_data.response_metrics = MessageMetrics()
                stream_data.response_metrics.start_timer()
                # Initialize assistant_message.metrics for provider invoke_stream calls
                self._ensure_message_metrics_initialized(assistant_message)
                # Generate response
                try:
                    for response in self.process_response_stream(
                        messages=messages,
                        assistant_message=assistant_message,
                        stream_data=stream_data,
                        response_format=response_format,
                        tools=_tool_dicts,
                        tool_choice=tool_choice or self._tool_choice,
                        run_response=run_response,
                        compress_tool_results=_compress_tool_results,
                    ):
                        if self.cache_response and isinstance(response, ModelResponse):
                            streaming_responses.append(response)
                        yield response
                finally:
                    # Accumulate metrics for this streamed iteration (also on cancel)
                    if run_response is not None and assistant_message.metrics is not None:
                        from agno.metrics import accumulate_model_metrics

                        _stream_model_response = ModelResponse()
                        _stream_model_response.response_usage = assistant_message.metrics
                        accumulate_model_metrics(_stream_model_response, self, self.model_type, run_response.metrics)

            else:
                # Initialize message metrics and start timer before model call
                self._ensure_message_metrics_initialized(assistant_message)
                self._process_model_response(
                    messages=messages,
                    assistant_message=assistant_message,
                    model_response=model_response,
                    response_format=response_format,
                    tools=_tool_dicts,
                    tool_choice=tool_choice or self._tool_choice,
                    run_response=run_response,
                    compress_tool_results=_compress_tool_results,
                )
                # Accumulate metrics for non-streamed response within stream
                if run_response is not None and model_response.response_usage is not None:
                    from agno.metrics import accumulate_model_metrics

                    accumulate_model_metrics(model_response, self, self.model_type, run_response.metrics)
                if self.cache_response:
                    streaming_responses.append(model_response)
                yield model_response

            # Add assistant message to messages
            messages.append(assistant_message)
            assistant_message.log(metrics=True)

            # Emit LLM request completed event with metrics
            llm_metrics = assistant_message.metrics
            yield ModelResponse(
                event=ModelResponseEvent.model_request_completed.value,
                input_tokens=llm_metrics.input_tokens if llm_metrics else None,
                output_tokens=llm_metrics.output_tokens if llm_metrics else None,
                total_tokens=llm_metrics.total_tokens if llm_metrics else None,
                time_to_first_token=llm_metrics.time_to_first_token if llm_metrics else None,
                reasoning_tokens=llm_metrics.reasoning_tokens if llm_metrics else None,
                cache_read_tokens=llm_metrics.cache_read_tokens if llm_metrics else None,
                cache_write_tokens=llm_metrics.cache_write_tokens if llm_metrics else None,
            )

            # Handle tool calls if present
            if assistant_message.tool_calls is not None:
                # Prepare function calls
                function_calls_to_run: List[FunctionCall] = self.get_function_calls_to_run(
                    assistant_message=assistant_message, messages=messages, functions=_functions
                )
                function_call_results: List[Message] = []

                # Execute function calls
                for function_call_response in self.run_function_calls(
                    function_calls=function_calls_to_run,
                    function_call_results=function_call_results,
                    current_function_call_count=function_call_count,
                    function_call_limit=tool_call_limit,
                    result_store=result_store,
                ):
                    if self.cache_response and isinstance(function_call_response, ModelResponse):
                        streaming_responses.append(function_call_response)
                    yield function_call_response

                # Add a function call for each successful execution
                function_call_count += self._limit_charge_for(function_call_results, result_store)

                # Format and add results to messages
                if stream_data and stream_data.extra is not None:
                    self.format_function_call_results(
                        messages=messages,
                        function_call_results=function_call_results,
                        compress_tool_results=_compress_tool_results,
                        **stream_data.extra,
                    )
                elif model_response and model_response.extra is not None:
                    self.format_function_call_results(
                        messages=messages,
                        function_call_results=function_call_results,
                        compress_tool_results=_compress_tool_results,
                        **model_response.extra,
                    )
                else:
                    self.format_function_call_results(
                        messages=messages,
                        function_call_results=function_call_results,
                        compress_tool_results=_compress_tool_results,
                    )

                # Handle function call media
                if any(msg.images or msg.videos or msg.audio or msg.files for msg in function_call_results):
                    self._handle_function_call_media(
                        messages=messages,
                        function_call_results=function_call_results,
                        send_media_to_model=send_media_to_model,
                    )

                for function_call_result in function_call_results:
                    function_call_result.log(metrics=True, use_compressed_content=_compress_tool_results)

                # Check if we should stop after tool calls
                if any(m.stop_after_tool_call for m in function_call_results):
                    # A steer sent while the tool ran is answered before the tool ends the run. It was
                    # accepted, and would never be read otherwise. What the tool showed as the run's
                    # answer is dropped with the rest: the answer to the steer is the run's.
                    if _steered_before_stop(after_tool_results, model_response):
                        steered = True
                        yield ModelResponse(event=ModelResponseEvent.steered_after_answer.value)
                        continue
                    break

                # Per-turn checkpoint hook: post-gather barrier. Tool results have been
                # appended to messages; fire the hook before deciding whether to loop or break.
                # Failure to checkpoint must not kill a working run — log and continue.
                if after_tool_results is not None:
                    taken_in = _steers_taken_in(after_tool_results)
                    try:
                        after_tool_results(model_response)
                    except Exception as e:
                        log_error(f"after_tool_results callback failed: {e}")
                    steered = steered or _steers_taken_in(after_tool_results) > taken_in

                # If we have any tool calls that require confirmation, break the loop
                if any(fc.function.requires_confirmation and fc.error is None for fc in function_calls_to_run):
                    break

                # If we have any tool calls that require external execution, break the loop
                if any(fc.function.external_execution for fc in function_calls_to_run):
                    break

                # If we have any tool calls that require user input, break the loop
                if any(fc.function.requires_user_input for fc in function_calls_to_run):
                    break

                # Check if run_response has requirements (e.g., from member agent HITL)
                # This handles cases where a tool (like delegate_task_to_member) propagates
                # HITL requirements from a member agent to the team's run_response
                if run_response is not None and run_response.requirements:
                    if any(not req.is_resolved() for req in run_response.requirements):
                        break

                # Continue loop to get next response
                continue

            # No tool calls: the model has answered. A steer sent while it did is taken in here.
            if _steered_before_stop(after_tool_results, model_response):
                # A response a steer changed is not cached.
                steered = True
                yield ModelResponse(event=ModelResponseEvent.steered_after_answer.value)
                continue
            break

        log_debug(f"{self.get_provider()} Response Stream End", center=True, symbol="-")

        # Save streaming responses to cache if enabled. A stream a steer changed is not cached: the cache
        # is keyed on the run's input, and the next run with that input has no steer to answer.
        if self.cache_response and cache_key and streaming_responses and not steered:
            self._save_streaming_responses_to_cache(cache_key, streaming_responses)

    async def aprocess_response_stream(
        self,
        messages: List[Message],
        assistant_message: Message,
        stream_data: MessageData,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        compress_tool_results: bool = False,
    ) -> AsyncIterator[ModelResponse]:
        """
        Process a streaming response from the model with retry logic for ModelProviderError.
        """
        async for response_delta in self._ainvoke_stream_with_retry(
            messages=messages,
            assistant_message=assistant_message,
            response_format=response_format,
            tools=tools,
            tool_choice=tool_choice or self._tool_choice,
            run_response=run_response,
            compress_tool_results=compress_tool_results,
        ):
            # Set TTFT when first chunk arrives (guard ensures first-call-wins)
            if run_response and run_response.metrics:
                run_response.metrics.set_time_to_first_token()
            for model_response_delta in self._populate_stream_data(
                stream_data=stream_data,
                model_response_delta=response_delta,
            ):
                yield model_response_delta

        # Populate assistant message from stream data after the stream ends
        self._populate_assistant_message_from_stream_data(assistant_message=assistant_message, stream_data=stream_data)

    async def aresponse_stream(
        self,
        messages: List[Message],
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Union[Function, dict]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        tool_call_limit: Optional[int] = None,
        stream_model_response: bool = True,
        run_response: Optional[Union[RunOutput, TeamRunOutput]] = None,
        send_media_to_model: bool = True,
        compression_manager: Optional["CompressionManager"] = None,
        result_store: Optional["ResultStore"] = None,
        after_tool_results: Optional[Callable[["ModelResponse"], Awaitable[None]]] = None,
        interrupt: Optional[RunInterrupt] = None,
    ) -> AsyncIterator[Union[ModelResponse, RunOutputEvent, TeamRunOutputEvent]]:
        """
        Generate an asynchronous streaming response from the model.

        ``interrupt``: when set, a steer sent with ``interrupt=True`` stops the model call or
        the tool batch in progress. The text streamed before the stop is kept as an assistant
        message, and ``after_tool_results`` is invoked so the run takes the steer in.

        ``after_tool_results``: optional async callback invoked once per tool batch, after tool
        result messages are appended to ``messages`` and before the next model call (or break).
        Receives the current ``ModelResponse`` (with accumulated ``tool_executions``) as its
        single argument. Used by Agent-level checkpointing (``checkpoint="tool-batch"``) to persist
        mid-run state. Exceptions are caught and logged — a failed callback must not kill the run.
        """
        # Check cache if enabled - capture key BEFORE streaming to avoid mismatch
        cache_key = None
        if self.cache_response:
            cache_key = self._get_model_cache_key(messages, stream=True, response_format=response_format, tools=tools)
            cached_data = self._get_cached_model_response(cache_key)

            if cached_data and not await _asteers_wait(after_tool_results):
                log_info("Cache hit for async streaming model response")
                # Yield cached responses
                for response in self._streaming_responses_from_cache(cached_data["streaming_responses"]):
                    yield response
                return

            log_info("Cache miss for async streaming model response")

        # Track streaming responses for caching
        streaming_responses: List[ModelResponse] = []

        log_debug(f"{self.get_provider()} Async Response Stream Start", center=True, symbol="-")
        log_debug(f"Model: {self.id}", center=True, symbol="-")
        _log_messages(messages)

        _tool_dicts = self._format_tools(tools) if tools is not None else []
        _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)} if tools is not None else {}

        _compress_tool_results = compression_manager is not None and compression_manager.compress_tool_results
        _compression_manager = compression_manager if _compress_tool_results else None

        function_call_count = 0
        # Whether the run took a steer in: what it answers then is not the answer to its input alone
        steered = False

        while True:
            # Compress existing tool results BEFORE making API call to avoid context overflow
            if _compression_manager is not None and await _compression_manager.ashould_compress(
                messages, tools, model=self, response_format=response_format
            ):
                # Emit compression started event
                yield ModelResponse(event=ModelResponseEvent.compression_started.value)
                await _compression_manager.acompress(
                    messages, run_metrics=run_response.metrics if run_response is not None else None
                )
                # Emit compression completed event with stats
                yield ModelResponse(
                    event=ModelResponseEvent.compression_completed.value,
                    compression_stats=_compression_manager.stats.copy(),
                )

            # Create assistant message and stream data
            assistant_message = Message(role=self.assistant_message_role)
            stream_data = MessageData()
            model_response = ModelResponse()

            # Emit LLM request started event
            yield ModelResponse(event=ModelResponseEvent.model_request_started.value)

            _model_call_interrupted = False
            if stream_model_response:
                # Initialize message metrics and start timer before model call
                stream_data.response_metrics = MessageMetrics()
                stream_data.response_metrics.start_timer()
                # Initialize assistant_message.metrics for provider ainvoke_stream calls
                self._ensure_message_metrics_initialized(assistant_message)
                # Generate response
                try:
                    _model_response_deltas = self.aprocess_response_stream(
                        messages=messages,
                        assistant_message=assistant_message,
                        stream_data=stream_data,
                        response_format=response_format,
                        tools=_tool_dicts,
                        tool_choice=tool_choice or self._tool_choice,
                        run_response=run_response,
                        compress_tool_results=_compress_tool_results,
                    )
                    if interrupt is not None:
                        _model_response_deltas = ainterruptible(_model_response_deltas, interrupt)
                    async for model_response_delta in _model_response_deltas:
                        if self.cache_response and isinstance(model_response_delta, ModelResponse):
                            streaming_responses.append(model_response_delta)
                        yield model_response_delta
                except RunInterrupted:
                    _model_call_interrupted = True
                finally:
                    # Accumulate metrics for this streamed iteration (also on cancel)
                    if run_response is not None and assistant_message.metrics is not None:
                        from agno.metrics import accumulate_model_metrics

                        _stream_model_response = ModelResponse()
                        _stream_model_response.response_usage = assistant_message.metrics
                        accumulate_model_metrics(_stream_model_response, self, self.model_type, run_response.metrics)

            else:
                # Initialize message metrics and start timer before model call
                self._ensure_message_metrics_initialized(assistant_message)
                _model_call = self._aprocess_model_response(
                    messages=messages,
                    assistant_message=assistant_message,
                    model_response=model_response,
                    response_format=response_format,
                    tools=_tool_dicts,
                    tool_choice=tool_choice or self._tool_choice,
                    run_response=run_response,
                    compress_tool_results=_compress_tool_results,
                )
                try:
                    if interrupt is None:
                        await _model_call
                    else:
                        await arun_interruptible(_model_call, interrupt)
                except RunInterrupted:
                    _model_call_interrupted = True
                if not _model_call_interrupted:
                    # Accumulate metrics for non-streamed response within stream
                    if run_response is not None and model_response.response_usage is not None:
                        from agno.metrics import accumulate_model_metrics

                        accumulate_model_metrics(model_response, self, self.model_type, run_response.metrics)
                    if self.cache_response:
                        streaming_responses.append(model_response)
                    yield model_response

            if _model_call_interrupted:
                # A steer stopped the model call. The text already streamed stays, as an assistant
                # message, so the model reads what the person read; a half-made tool call does not.
                yield ModelResponse(event=ModelResponseEvent.model_request_completed.value)
                _streamed = stream_data.response_content
                # The run's content is the answer, not the answer the steer replaced: say what this
                # call had streamed, so whoever adds the stream up can take it out again.
                yield ModelResponse(
                    event=ModelResponseEvent.model_request_interrupted.value,
                    content=_streamed if isinstance(_streamed, str) else None,
                    reasoning_content=stream_data.response_reasoning_content
                    if isinstance(stream_data.response_reasoning_content, str)
                    else None,
                )
                _partial = (
                    Message(role=self.assistant_message_role, content=_streamed.rstrip())
                    if isinstance(_streamed, str) and _streamed.strip()
                    else None
                )
                if _partial is not None:
                    messages.append(_partial)
                took_steer = await self._atake_interrupt(interrupt, after_tool_results, model_response, messages)  # type: ignore[arg-type]
                if _partial is not None and not took_steer:
                    # Nothing follows it, and a request cannot end on an unfinished answer.
                    messages.remove(_partial)
                continue

            # Add assistant message to messages
            messages.append(assistant_message)
            assistant_message.log(metrics=True)

            # Emit LLM request completed event with metrics
            llm_metrics = assistant_message.metrics
            yield ModelResponse(
                event=ModelResponseEvent.model_request_completed.value,
                input_tokens=llm_metrics.input_tokens if llm_metrics else None,
                output_tokens=llm_metrics.output_tokens if llm_metrics else None,
                total_tokens=llm_metrics.total_tokens if llm_metrics else None,
                time_to_first_token=llm_metrics.time_to_first_token if llm_metrics else None,
                reasoning_tokens=llm_metrics.reasoning_tokens if llm_metrics else None,
                cache_read_tokens=llm_metrics.cache_read_tokens if llm_metrics else None,
                cache_write_tokens=llm_metrics.cache_write_tokens if llm_metrics else None,
            )

            # Handle tool calls if present
            if assistant_message.tool_calls is not None:
                # Prepare function calls
                function_calls_to_run: List[FunctionCall] = self.get_function_calls_to_run(
                    assistant_message=assistant_message, messages=messages, functions=_functions
                )
                function_call_results: List[Message] = []

                # Execute function calls
                tool_call_paused = False
                if interrupt is None:
                    _function_call_responses = self.arun_function_calls(
                        function_calls=function_calls_to_run,
                        function_call_results=function_call_results,
                        current_function_call_count=function_call_count,
                        function_call_limit=tool_call_limit,
                        result_store=result_store,
                    )
                else:
                    _function_call_responses = self._arun_function_calls_until_interrupted(
                        interrupt,
                        function_calls_to_run,
                        function_call_results,
                        current_function_call_count=function_call_count,
                        function_call_limit=tool_call_limit,
                        result_store=result_store,
                    )
                # The results this batch shows as content (see the stop_after_tool_call check below)
                _shown_by_batch = ""
                async for function_call_response in _function_call_responses:
                    if self.cache_response and isinstance(function_call_response, ModelResponse):
                        streaming_responses.append(function_call_response)
                    if (
                        isinstance(function_call_response, ModelResponse)
                        and function_call_response.event == ModelResponseEvent.tool_call_paused.value
                    ):
                        tool_call_paused = True
                    if (
                        interrupt is not None
                        and isinstance(function_call_response, ModelResponse)
                        and function_call_response.event == ModelResponseEvent.assistant_response.value
                        and isinstance(function_call_response.content, str)
                    ):
                        _shown_by_batch += function_call_response.content
                    yield function_call_response

                # Add a function call for each successful execution
                function_call_count += self._limit_charge_for(function_call_results, result_store)

                # Format and add results to messages
                if stream_data and stream_data.extra is not None:
                    self.format_function_call_results(
                        messages=messages,
                        function_call_results=function_call_results,
                        compress_tool_results=_compress_tool_results,
                        **stream_data.extra,
                    )
                elif model_response and model_response.extra is not None:
                    self.format_function_call_results(
                        messages=messages,
                        function_call_results=function_call_results,
                        compress_tool_results=_compress_tool_results,
                        **model_response.extra or {},
                    )
                else:
                    self.format_function_call_results(
                        messages=messages,
                        function_call_results=function_call_results,
                        compress_tool_results=_compress_tool_results,
                    )

                # Handle function call media
                if any(msg.images or msg.videos or msg.audio or msg.files for msg in function_call_results):
                    self._handle_function_call_media(
                        messages=messages,
                        function_call_results=function_call_results,
                        send_media_to_model=send_media_to_model,
                    )

                for function_call_result in function_call_results:
                    function_call_result.log(metrics=True, use_compressed_content=_compress_tool_results)

                # Check if we should stop after tool calls
                if any(m.stop_after_tool_call for m in function_call_results):
                    # A steer that asks the run to stop is answered before a finished tool ends the run:
                    # the person replaced the request the tool was finishing. It may have stopped this
                    # batch, or have waited for a batch that could not be stopped.
                    if (
                        interrupt is not None
                        and await interrupt.acheck()
                        and await self._atake_interrupt(interrupt, after_tool_results, model_response, messages)
                    ):
                        # The batch showed its results as the answer the run would end on. The run
                        # goes on, so they are tool results only: say what was shown, so whoever adds
                        # the stream up takes it out and the answer to the steer is not appended to it.
                        if _shown_by_batch:
                            yield ModelResponse(
                                event=ModelResponseEvent.model_request_interrupted.value, content=_shown_by_batch
                            )
                        continue
                    # A steer sent while the tool ran is answered before the tool ends the run. It was
                    # accepted, and would never be read otherwise. What the tool showed as the run's
                    # answer is dropped with the rest: the answer to the steer is the run's.
                    if await _asteered_before_stop(after_tool_results, model_response):
                        steered = True
                        yield ModelResponse(event=ModelResponseEvent.steered_after_answer.value)
                        continue
                    break

                # Per-turn checkpoint hook: post-gather barrier. Tool results have been
                # appended to messages; fire the hook before deciding whether to loop or break.
                # Failure to checkpoint must not kill a working run — log and continue.
                if after_tool_results is not None:
                    taken_in = _steers_taken_in(after_tool_results)
                    try:
                        await after_tool_results(model_response)
                    except Exception as e:
                        log_error(f"after_tool_results callback failed: {e}")
                    steered = steered or _steers_taken_in(after_tool_results) > taken_in
                if interrupt is not None:
                    # A steer that stopped this batch was taken in with its results, just above.
                    interrupt.reset()

                # If we have any tool calls that require confirmation, break the loop
                if any(fc.function.requires_confirmation and fc.error is None for fc in function_calls_to_run):
                    break

                # If we have any tool calls that require external execution, break the loop
                if any(fc.function.external_execution for fc in function_calls_to_run):
                    break

                # If we have any tool calls that require user input, break the loop
                if any(fc.function.requires_user_input for fc in function_calls_to_run):
                    break

                # A tool paused mid-call to ask the user
                if tool_call_paused:
                    break

                # Check if run_response has requirements (e.g., from member agent HITL)
                # This handles cases where a tool (like delegate_task_to_member) propagates
                # HITL requirements from a member agent to the team's run_response
                if run_response is not None and run_response.requirements:
                    if any(not req.is_resolved() for req in run_response.requirements):
                        break

                # Continue loop to get next response
                continue

            # A steer that asks the run to stop arrived as the model finished its answer: the
            # run takes it in and the model answers it, instead of ending without it.
            if interrupt is not None and await interrupt.acheck():
                if await self._atake_interrupt(interrupt, after_tool_results, model_response, messages):
                    # The answer to the steer replaces the one this call gave. That one stays in the
                    # messages; say what it was, so whoever adds the stream up can take it out again.
                    _answered = stream_data.response_content if stream_model_response else model_response.content
                    _reasoned = (
                        stream_data.response_reasoning_content
                        if stream_model_response
                        else model_response.reasoning_content
                    )
                    yield ModelResponse(
                        event=ModelResponseEvent.model_request_interrupted.value,
                        content=_answered if isinstance(_answered, str) else None,
                        reasoning_content=_reasoned if isinstance(_reasoned, str) else None,
                    )
                    continue

            # No tool calls: the model has answered. A steer sent while it did is taken in here.
            if await _asteered_before_stop(after_tool_results, model_response):
                # A response a steer changed is not cached.
                steered = True
                yield ModelResponse(event=ModelResponseEvent.steered_after_answer.value)
                continue
            break

        log_debug(f"{self.get_provider()} Async Response Stream End", center=True, symbol="-")

        # Save streaming responses to cache if enabled. A stream a steer changed is not cached: the cache
        # is keyed on the run's input, and the next run with that input has no steer to answer.
        if (
            self.cache_response
            and cache_key
            and streaming_responses
            and not steered
            and not (interrupt is not None and interrupt.interrupted)
        ):
            self._save_streaming_responses_to_cache(cache_key, streaming_responses)

    def _populate_assistant_message_from_stream_data(
        self, assistant_message: Message, stream_data: MessageData
    ) -> None:
        """
        Populate an assistant message with the stream data.
        """
        if stream_data.response_role is not None:
            assistant_message.role = stream_data.response_role
        if stream_data.response_metrics is not None:
            # The stream has ended, so stop the timer to set the duration of the request
            stream_data.response_metrics.stop_timer()
            assistant_message.metrics = stream_data.response_metrics
        if stream_data.response_content:
            assistant_message.content = stream_data.response_content
        if stream_data.response_reasoning_content:
            assistant_message.reasoning_content = stream_data.response_reasoning_content
        if stream_data.response_redacted_reasoning_content:
            assistant_message.redacted_reasoning_content = stream_data.response_redacted_reasoning_content
        if stream_data.response_provider_data:
            assistant_message.provider_data = stream_data.response_provider_data
        if stream_data.response_citations:
            assistant_message.citations = stream_data.response_citations
        if stream_data.response_audio:
            assistant_message.audio_output = stream_data.response_audio
        if stream_data.response_image:
            assistant_message.image_output = stream_data.response_image
        if stream_data.response_video:
            assistant_message.video_output = stream_data.response_video
        if stream_data.response_file:
            assistant_message.file_output = stream_data.response_file
        if stream_data.response_tool_calls and len(stream_data.response_tool_calls) > 0:
            parsed_tool_calls = self.parse_tool_calls(stream_data.response_tool_calls)
            # Ensure every tool call has an id — some providers (e.g. Ollama) omit it
            for tc in parsed_tool_calls:
                if not tc.get("id"):
                    tc["id"] = str(uuid4())
            assistant_message.tool_calls = parsed_tool_calls

    def _populate_stream_data(
        self, stream_data: MessageData, model_response_delta: ModelResponse
    ) -> Iterator[ModelResponse]:
        """Update the stream data and assistant message with the model response."""

        should_yield = False
        if model_response_delta.role is not None:
            stream_data.response_role = model_response_delta.role  # type: ignore

        if model_response_delta.response_usage is not None:
            if stream_data.response_metrics is None:
                # Initialize if not already initialized (shouldn't happen, but safety check)
                stream_data.response_metrics = MessageMetrics()
                stream_data.response_metrics.start_timer()
            # Update Metrics with usage data from response
            usage = model_response_delta.response_usage
            # Use in-place addition to preserve timer automatically
            stream_data.response_metrics += usage

        # Update stream_data content
        if model_response_delta.content is not None:
            stream_data.response_content += model_response_delta.content
            # Set time_to_first_token on first content chunk if not already set
            if stream_data.response_metrics is not None and stream_data.response_metrics.time_to_first_token is None:
                stream_data.response_metrics.set_time_to_first_token()
            should_yield = True

        if model_response_delta.reasoning_content is not None:
            stream_data.response_reasoning_content += model_response_delta.reasoning_content
            should_yield = True

        if model_response_delta.redacted_reasoning_content is not None:
            stream_data.response_redacted_reasoning_content += model_response_delta.redacted_reasoning_content
            should_yield = True

        if model_response_delta.citations is not None:
            stream_data.response_citations = model_response_delta.citations
            should_yield = True

        if model_response_delta.provider_data:
            if stream_data.response_provider_data is None:
                stream_data.response_provider_data = {}
            # List-aware merge: extend lists (e.g. server_tool_blocks), replace scalars
            for key, value in model_response_delta.provider_data.items():
                existing = stream_data.response_provider_data.get(key)
                if isinstance(existing, list) and isinstance(value, list):
                    existing.extend(value)
                else:
                    stream_data.response_provider_data[key] = value

        # Update stream_data tool calls
        if model_response_delta.tool_calls is not None:
            if stream_data.response_tool_calls is None:
                stream_data.response_tool_calls = []
            stream_data.response_tool_calls.extend(model_response_delta.tool_calls)
            should_yield = True

        if model_response_delta.audio is not None and isinstance(model_response_delta.audio, Audio):
            if stream_data.response_audio is None:
                stream_data.response_audio = Audio(id=str(uuid4()), content="", transcript="")

            from typing import cast

            audio_response = cast(Audio, model_response_delta.audio)

            # Update the stream data with audio information
            if audio_response.id is not None:
                stream_data.response_audio.id = audio_response.id  # type: ignore
            if audio_response.content is not None:
                stream_data.response_audio.content += audio_response.content  # type: ignore
            if audio_response.transcript is not None:
                stream_data.response_audio.transcript += audio_response.transcript  # type: ignore
            if audio_response.expires_at is not None:
                stream_data.response_audio.expires_at = audio_response.expires_at
            if audio_response.mime_type is not None:
                stream_data.response_audio.mime_type = audio_response.mime_type
            stream_data.response_audio.sample_rate = audio_response.sample_rate
            stream_data.response_audio.channels = audio_response.channels

            should_yield = True

        if model_response_delta.images:
            if stream_data.response_image is None:
                stream_data.response_image = model_response_delta.images[-1]
            should_yield = True

        if model_response_delta.videos:
            if stream_data.response_video is None:
                stream_data.response_video = model_response_delta.videos[-1]
            should_yield = True

        if model_response_delta.extra is not None:
            if stream_data.extra is None:
                stream_data.extra = {}
            for key in model_response_delta.extra:
                if isinstance(model_response_delta.extra[key], list):
                    if not stream_data.extra.get(key):
                        stream_data.extra[key] = []
                    stream_data.extra[key].extend(model_response_delta.extra[key])
                else:
                    stream_data.extra[key] = model_response_delta.extra[key]

        if should_yield:
            yield model_response_delta

    def parse_tool_calls(self, tool_calls_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Parse the tool calls from the model provider into a list of tool calls.
        """
        return tool_calls_data

    def get_function_call_to_run_from_tool_execution(
        self,
        tool_execution: ToolExecution,
        functions: Optional[Dict[str, Function]] = None,
    ) -> FunctionCall:
        function_call = get_function_call_for_tool_execution(
            tool_execution=tool_execution,
            functions=functions,
        )
        if function_call is None:
            raise ValueError("Function call not found")
        return function_call

    def get_function_calls_to_run(
        self,
        assistant_message: Message,
        messages: List[Message],
        functions: Optional[Dict[str, Function]] = None,
    ) -> List[FunctionCall]:
        """
        Prepare function calls for the assistant message.
        """
        function_calls_to_run: List[FunctionCall] = []
        if assistant_message.tool_calls is not None:
            # Decide before dispatch: asynchronous calls in one batch may run concurrently.
            exclusive = None
            if functions and len(assistant_message.tool_calls) > 1:
                for call in assistant_message.tool_calls:
                    fn = functions.get(call.get("function", {}).get("name", ""))
                    if fn and fn.stop_after_tool_call and fn.skip_other_tool_calls:
                        exclusive = call
                        break
            for tool_call in assistant_message.tool_calls:
                _tool_call_id = tool_call.get("id")
                _tool_call_name = tool_call.get("function", {}).get("name")
                if exclusive is not None and tool_call is not exclusive:
                    messages.append(
                        Message(
                            role=self.tool_message_role,
                            tool_call_id=_tool_call_id,
                            tool_name=_tool_call_name,
                            content="Not executed because the same response ended the turn.",
                        )
                    )
                    continue
                _function_call = get_function_call_for_tool_call(tool_call, functions)
                if _function_call is None:
                    messages.append(
                        Message(
                            role=self.tool_message_role,
                            tool_call_id=_tool_call_id,
                            tool_name=_tool_call_name,
                            content="Error: The requested tool does not exist or is not available.",
                        )
                    )
                    continue
                if _function_call.error is not None:
                    messages.append(
                        Message(
                            role=self.tool_message_role,
                            tool_call_id=_tool_call_id,
                            tool_name=_tool_call_name,
                            content=_function_call.error,
                        )
                    )
                    continue
                function_calls_to_run.append(_function_call)
        return function_calls_to_run

    @staticmethod
    def _offload_candidate(
        result_store: "ResultStore",
        function_call: FunctionCall,
        success: bool,
        output: str,
    ) -> Optional[str]:
        """The output as text when it qualifies for offloading, else None.

        Never offloaded: failed calls (the model needs the error text
        verbatim), empty results, sub-threshold results, the read-back tools'
        own output, and any result that ends the run. A result that ends the
        run is the answer the caller receives, so a pointer in its place would
        replace the answer with a reference to it. Only the message content is
        ever replaced - media on the FunctionExecutionResult is untouched.
        """
        if not success or not output:
            return None
        if function_call.function.stop_after_tool_call:
            return None
        text = output
        if not result_store.should_offload(function_call.function.name, text):
            return None
        if function_call.function._run_context is None:
            return None
        return text

    def _substitute_tool_result(
        self,
        result_store: "ResultStore",
        function_call: FunctionCall,
        success: bool,
        output: str,
    ) -> str:
        """Replace an oversized successful tool result with its envelope."""
        text = self._offload_candidate(result_store, function_call, success, output)
        if text is None:
            return output
        run_context = function_call.function._run_context
        assert run_context is not None
        return result_store.offload_for_model(
            session_id=run_context.session_id,
            run_id=run_context.run_id,
            tool_call_id=function_call.call_id or function_call.function.name,
            tool_name=function_call.function.name,
            tool_args=function_call.arguments,
            output=text,
            user_id=run_context.user_id,
            shared=function_call.function._team is not None,
        )

    async def _asubstitute_tool_result(
        self,
        result_store: "ResultStore",
        function_call: FunctionCall,
        success: bool,
        output: str,
    ) -> str:
        """Async variant of ``_substitute_tool_result``."""
        text = self._offload_candidate(result_store, function_call, success, output)
        if text is None:
            return output
        run_context = function_call.function._run_context
        assert run_context is not None
        return await result_store.aoffload_for_model(
            session_id=run_context.session_id,
            run_id=run_context.run_id,
            tool_call_id=function_call.call_id or function_call.function.name,
            tool_name=function_call.function.name,
            tool_args=function_call.arguments,
            output=text,
            user_id=run_context.user_id,
            shared=function_call.function._team is not None,
        )

    def create_function_call_result(
        self,
        function_call: FunctionCall,
        success: bool,
        output: Optional[Union[List[Any], str]] = None,
        timer: Optional[Timer] = None,
        function_execution_result: Optional[FunctionExecutionResult] = None,
    ) -> Message:
        """Create a function call result message."""
        kwargs: Dict[str, Any] = {}
        # Tool messages don't get metrics - only assistant messages do

        # Include media artifacts from function execution result in the tool message
        images = None
        videos = None
        audios = None
        files = None

        if success and function_execution_result:
            # With unified classes, no conversion needed - use directly
            images = function_execution_result.images
            videos = function_execution_result.videos
            audios = function_execution_result.audios
            files = function_execution_result.files

        return Message(
            role=self.tool_message_role,
            content=output if success else function_call.error,
            tool_call_id=function_call.call_id,
            tool_name=function_call.function.name,
            tool_args=function_call.arguments,
            tool_call_error=not success,
            stop_after_tool_call=function_call.function.stop_after_tool_call,
            images=images,
            videos=videos,
            audio=audios,
            files=files,
            **kwargs,  # type: ignore
        )

    @staticmethod
    def _limit_charge_for(function_call_results: List[Message], result_store: Optional["ResultStore"]) -> int:
        """How many of this batch's results spend the tool call limit.

        With offloading on, the read-back tools are exempt: they exist only
        because a result was replaced with a pointer the model was told to
        follow, so the running total charges the same calls the per-batch
        check charges.
        """
        if result_store is None:
            return len(function_call_results)
        from agno.offload.types import NEVER_OFFLOADED_TOOLS

        return sum(1 for m in function_call_results if m.tool_name not in NEVER_OFFLOADED_TOOLS)

    def create_tool_call_interrupted_result(self, function_call: FunctionCall) -> Message:
        return Message(
            role=self.tool_message_role,
            content=(
                f"Tool call {function_call.function.name} was interrupted by a new message from the user "
                "before it returned a result. It may have run in part. Read that message before deciding "
                "whether to call it again."
            ),
            tool_call_id=function_call.call_id,
            tool_name=function_call.function.name,
            tool_args=function_call.arguments,
            tool_call_error=True,
        )

    @staticmethod
    def _drop_superseded_answer(model_response: ModelResponse, answered_before: Dict[str, Any]) -> None:
        """A steer arrived as a model call answered, and the model is asked again: that call's answer
        is not part of the response. What the response held before the call (earlier tool output)
        is put back; the call's assistant message stays in the messages."""
        for name, value in answered_before.items():
            setattr(model_response, name, value)

    async def _atake_interrupt(
        self,
        interrupt: RunInterrupt,
        after_tool_results: Optional[Callable[["ModelResponse"], Awaitable[None]]],
        model_response: ModelResponse,
        messages: List[Message],
    ) -> bool:
        """A steer stopped the run outside a tool batch: let the run take it in before the model is
        asked again. True when a message was added for the model to read."""
        held = len(messages)
        if after_tool_results is not None:
            try:
                await after_tool_results(model_response)
            except Exception as e:
                log_error(f"after_tool_results callback failed: {e}")
        interrupt.reset()
        return len(messages) > held

    def _interrupted_function_call(
        self, function_call: FunctionCall, function_call_results: List[Message]
    ) -> ModelResponse:
        """Give a call that a steer stopped its result, and report the call as ended."""
        result = self.create_tool_call_interrupted_result(function_call)
        function_call_results.append(result)
        return ModelResponse(
            content=f"{function_call.get_call_str()} was interrupted. ",
            tool_executions=[
                ToolExecution(
                    tool_call_id=result.tool_call_id,
                    tool_name=result.tool_name,
                    tool_args=result.tool_args,
                    toolkit=function_call.function.owning_toolkit,
                    tool_call_error=True,
                    interrupted=True,
                    result=str(result.content),
                    interrupted=True,
                )
            ],
            event=ModelResponseEvent.tool_call_completed.value,
        )

    async def _arun_function_calls_until_interrupted(
        self,
        interrupt: RunInterrupt,
        function_calls: List[FunctionCall],
        function_call_results: List[Message],
        **kwargs: Any,
    ) -> AsyncIterator[Union[ModelResponse, RunOutputEvent, TeamRunOutputEvent]]:
        """arun_function_calls for a run that a steer can stop.

        When the run is interrupted the calls still running are cancelled and each gets a
        result that says so. A call that finished keeps its result, and one that waits on a
        person keeps waiting. A batch with a tool that set ``interruptible=False`` runs to its end,
        also when the run is a member's and the steer was sent to its team.

        That holds for a batch that began before the steer. One the steer was sent ahead of (while
        the model wrote its calls, say) is stopped as any other, before a call of it starts: a tool
        that must not be stopped halfway is let finish, not begun for a request the person replaced.
        """
        runs_to_its_end = any(getattr(fc.function, "interruptible", True) is False for fc in function_calls)
        if runs_to_its_end and not await interrupt.acheck():
            with uninterrupted():
                async for event in self.arun_function_calls(
                    function_calls=function_calls, function_call_results=function_call_results, **kwargs
                ):
                    yield event
            return

        batch = ToolBatchInterrupt(interrupt)
        try:
            async for event in self.arun_function_calls(
                function_calls=function_calls, function_call_results=function_call_results, interrupt=batch, **kwargs
            ):
                yield event
        finally:
            await batch.aclose()

    def create_tool_call_limit_error_result(self, function_call: FunctionCall) -> Message:
        return Message(
            role=self.tool_message_role,
            content=f"Tool call limit reached. Tool call {function_call.function.name} not executed. Don't try to execute it again.",
            tool_call_id=function_call.call_id,
            tool_name=function_call.function.name,
            tool_args=function_call.arguments,
            tool_call_error=True,
        )

    def run_function_call(
        self,
        function_call: FunctionCall,
        function_call_results: List[Message],
        additional_input: Optional[List[Message]] = None,
        result_store: Optional["ResultStore"] = None,
    ) -> Iterator[Union[ModelResponse, RunOutputEvent, TeamRunOutputEvent]]:
        # Start function call
        clock_offset = time() - perf_counter()
        function_call_timer = Timer()
        function_call_timer.start()
        # Yield a tool_call_started event
        yield ModelResponse(
            content=function_call.get_call_str(),
            tool_executions=[
                ToolExecution(
                    tool_call_id=function_call.call_id,
                    tool_name=function_call.function.name,
                    tool_args=function_call.arguments,
                    toolkit=function_call.function.owning_toolkit,
                )
            ],
            event=ModelResponseEvent.tool_call_started.value,
        )

        # Run function calls sequentially
        function_execution_result: FunctionExecutionResult = FunctionExecutionResult(status="failure")
        stop_after_tool_call_from_exception = False
        try:
            function_execution_result = function_call.execute()
        except ToolInputRequired:
            # A mid-call pause is resumed by acontinue_run only, so a sync run cannot take one
            raise ValueError(
                f"Tool {function_call.function.name} paused mid-call to ask the user, which only an async run "
                "supports: use arun() and acontinue_run()"
            )
        except AgentRunException as a_exc:
            # Update additional messages from function call
            _handle_agent_exception(a_exc, additional_input)
            # If stop_execution is True, mark that we should stop after this tool call
            if a_exc.stop_execution:
                stop_after_tool_call_from_exception = True
            # Set function call success to False if an exception occurred
        except RunCancelledException:
            raise
        except Exception as e:
            log_error(f"Error executing function {function_call.function.name}: {str(e)}")
            raise e

        function_call_success = function_execution_result.status == "success"

        # Stop function call timer
        function_call_timer.stop()

        # Process function call output
        function_call_output: str = ""

        if isinstance(function_execution_result.result, (GeneratorType, collections.abc.Iterator)):
            try:
                for item in function_execution_result.result:
                    # This function yields agent/team/workflow run events
                    if isinstance(item, _ALL_RUN_OUTPUT_EVENT_TYPES):
                        # We only capture content events for output accumulation
                        if isinstance(item, RunContentEvent) or isinstance(item, TeamRunContentEvent):
                            if item.content is not None and isinstance(item.content, BaseModel):
                                function_call_output += item.content.model_dump_json()
                            else:
                                # Capture output
                                function_call_output += item.content or ""

                            if function_call.function.show_result and item.content is not None:
                                yield ModelResponse(content=item.content)

                        if isinstance(item, CustomEvent):
                            function_call_output += str(item)
                            item.tool_call_id = function_call.call_id

                        # For WorkflowCompletedEvent, extract content for final output
                        from agno.run.workflow import WorkflowCompletedEvent

                        if isinstance(item, WorkflowCompletedEvent):
                            if item.content is not None:
                                if isinstance(item.content, BaseModel):
                                    function_call_output += item.content.model_dump_json()
                                else:
                                    function_call_output += str(item.content)

                        # Yield the event itself to bubble it up. The isinstance guards
                        # above narrow item at runtime, but mypy cannot see through
                        # the cached union-member tuple.
                        yield item  # type: ignore[misc]

                    else:
                        function_call_output += str(item)
                        if function_call.function.show_result and item is not None:
                            yield ModelResponse(content=str(item))
            except RunCancelledException:
                raise
            except Exception as e:
                log_error(
                    f"Error while iterating function result generator for {function_call.function.name}: {str(e)}"
                )
                function_call.error = str(e)
                function_call_success = False

            # For generators, re-stop the timer after consumption
            # since the tool's work runs during iteration
            function_call_timer.stop()

            # For generators, re-capture updated_session_state after consumption
            # since session_state modifications were made during iteration
            if function_execution_result.updated_session_state is None:
                if (
                    function_call.function._run_context is not None
                    and function_call.function._run_context.session_state is not None
                ):
                    function_execution_result.updated_session_state = function_call.function._run_context.session_state
        else:
            from agno.tools.function import ToolResult

            if isinstance(function_execution_result.result, ToolResult):
                # Extract content and media from ToolResult
                tool_result = function_execution_result.result
                function_call_output = tool_result.content

                # Transfer media from ToolResult to FunctionExecutionResult
                if tool_result.images:
                    function_execution_result.images = tool_result.images
                if tool_result.videos:
                    function_execution_result.videos = tool_result.videos
                if tool_result.audios:
                    function_execution_result.audios = tool_result.audios
                if tool_result.files:
                    function_execution_result.files = tool_result.files
            else:
                function_call_output = str(function_execution_result.result)

            if function_call.function.show_result and function_call_output is not None:
                yield ModelResponse(content=function_call_output)

        tool_metrics = _tool_call_metrics(function_call_timer, clock_offset)

        # Replace an oversized successful result with its stored envelope
        # BEFORE the tool message (and the ToolExecution derived from it) is
        # built. With no result_store this is a no-op passthrough.
        if result_store is not None:
            function_call_output = self._substitute_tool_result(
                result_store, function_call, function_call_success, function_call_output
            )
        # Create and yield function call result
        function_call_result = self.create_function_call_result(
            function_call,
            success=function_call_success,
            output=function_call_output,
            timer=function_call_timer,
            function_execution_result=function_execution_result,
        )
        # Override stop_after_tool_call if set by exception
        if stop_after_tool_call_from_exception:
            function_call_result.stop_after_tool_call = True
        yield ModelResponse(
            content=f"{function_call.get_call_str()} completed in {function_call_timer.elapsed:.4f}s. ",
            tool_executions=[
                ToolExecution(
                    tool_call_id=function_call_result.tool_call_id,
                    tool_name=function_call_result.tool_name,
                    tool_args=function_call_result.tool_args,
                    toolkit=function_call.function.owning_toolkit,
                    tool_call_error=function_call_result.tool_call_error,
                    result=str(function_call_result.content),
                    stop_after_tool_call=function_call_result.stop_after_tool_call,
                    metrics=tool_metrics,
                )
            ],
            event=ModelResponseEvent.tool_call_completed.value,
            updated_session_state=function_execution_result.updated_session_state,
            # Add media artifacts from function execution
            images=function_execution_result.images,
            videos=function_execution_result.videos,
            audios=function_execution_result.audios,
            files=function_execution_result.files,
        )

        # Add function call to function call results
        function_call_results.append(function_call_result)

    async def _prepare_confirmation(self, fc: FunctionCall) -> Optional[Message]:
        """Bind this call to the arguments the person will see and the resumed run will execute."""
        prepare = fc.function.prepare_confirmation
        if prepare is None:
            return None
        try:
            result = await prepare(fc.arguments or {}, fc.function._run_context)
        except RunCancelledException:
            raise
        except Exception as exc:
            log_error(f"Could not prepare confirmation for {fc.function.name}: {exc}")
            result = "Could not prepare this action for confirmation. Please try again."
        if isinstance(result, dict):
            fc.arguments = result
            return None
        fc.error = result
        return Message(
            role=self.tool_message_role,
            tool_call_id=fc.call_id,
            tool_name=fc.function.name,
            tool_args=fc.arguments,
            tool_call_error=True,
            content=result,
        )

    def run_function_calls(
        self,
        function_calls: List[FunctionCall],
        function_call_results: List[Message],
        additional_input: Optional[List[Message]] = None,
        current_function_call_count: int = 0,
        function_call_limit: Optional[int] = None,
        result_store: Optional["ResultStore"] = None,
    ) -> Iterator[Union[ModelResponse, RunOutputEvent, TeamRunOutputEvent]]:
        from agno.offload.types import NEVER_OFFLOADED_TOOLS

        # Additional messages from function calls that will be added to the function call results
        if additional_input is None:
            additional_input = []

        for fc in function_calls:
            # The read-back tools exist only because offloading replaced a result
            # the model was told to go and read. Counting them against the limit
            # can refuse the very read the run needs to answer.
            counts_against_limit = result_store is None or fc.function.name not in NEVER_OFFLOADED_TOOLS
            if function_call_limit is not None and counts_against_limit:
                current_function_call_count += 1
                # We have reached the function call limit, so we add an error result to the function call results
                if current_function_call_count > function_call_limit:
                    log_debug(
                        f"Tool call limit ({function_call_limit}) reached. "
                        f"Skipping: {fc.function.name} (call #{current_function_call_count})"
                    )
                    function_call_results.append(self.create_tool_call_limit_error_result(fc))
                    continue

            paused_tool_executions = []

            # The function requires user confirmation (HITL)
            if fc.function.requires_confirmation:
                if fc.function.prepare_confirmation is not None:
                    from agno.agents.base import run_coroutine_sync

                    refusal = run_coroutine_sync(self._prepare_confirmation(fc))
                    if refusal is not None:
                        function_call_results.append(refusal)
                        continue
                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_confirmation=True,
                        approval_type=fc.function.approval_type,
                        external_execution_silent=fc.function.external_execution_silent,
                    )
                )

            # The function requires user input (HITL)
            if fc.function.requires_user_input:
                user_input_schema = fc.function.user_input_schema
                if fc.arguments and user_input_schema:
                    for name, value in fc.arguments.items():
                        for user_input_field in user_input_schema:
                            if user_input_field.name == name:
                                user_input_field.value = value

                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_user_input=True,
                        approval_type=fc.function.approval_type,
                        user_input_schema=user_input_schema,
                        external_execution_silent=fc.function.external_execution_silent,
                    )
                )

            # If the function is from the user control flow (HITL) tools, we handle it here
            if fc.function.name == "get_user_input" and fc.arguments and fc.arguments.get("user_input_fields"):
                user_input_schema = []
                for input_field in fc.arguments.get("user_input_fields", []):
                    field_type = input_field.get("field_type")
                    if isinstance(field_type, str):
                        type_mapping = {
                            "str": str,
                            "int": int,
                            "float": float,
                            "bool": bool,
                            "list": list,
                            "dict": dict,
                        }
                        python_type = type_mapping.get(field_type, str)
                    elif isinstance(field_type, type):
                        python_type = field_type
                    else:
                        python_type = str
                    user_input_schema.append(
                        UserInputField(
                            name=input_field.get("field_name"),
                            field_type=python_type,
                            description=input_field.get("field_description"),
                        )
                    )

                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_user_input=True,
                        user_input_schema=user_input_schema,
                    )
                )

            # If the function is from the user feedback tools, we handle it here
            if fc.function.name == "ask_user" and fc.arguments and fc.arguments.get("questions"):
                user_feedback_schema = []
                for q in fc.arguments.get("questions", []):
                    options = None
                    if q.get("options"):
                        options = [
                            UserFeedbackOption(label=opt.get("label", ""), description=opt.get("description"))
                            for opt in q["options"]
                        ]
                    user_feedback_schema.append(
                        UserFeedbackQuestion(
                            question=q.get("question", ""),
                            header=q.get("header"),
                            options=options,
                            multi_select=q.get("multi_select", False),
                        )
                    )

                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_user_input=True,
                        user_feedback_schema=user_feedback_schema,
                    )
                )

            # The function requires external execution (HITL)
            if fc.function.external_execution:
                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        external_execution_required=True,
                        approval_type=fc.function.approval_type,
                        external_execution_silent=fc.function.external_execution_silent,
                    )
                )

            if paused_tool_executions:
                yield ModelResponse(
                    tool_executions=paused_tool_executions,
                    event=ModelResponseEvent.tool_call_paused.value,
                )
                # We don't execute the function calls here
                continue

            yield from self.run_function_call(
                function_call=fc,
                function_call_results=function_call_results,
                additional_input=additional_input,
                result_store=result_store,
            )

        # Add any additional messages at the end
        if additional_input:
            function_call_results.extend(additional_input)

    async def arun_function_call(
        self,
        function_call: FunctionCall,
    ) -> Tuple[Union[bool, AgentRunException], Timer, FunctionCall, FunctionExecutionResult]:
        """Run a single function call and return its success status, timer, and the FunctionCall object."""
        from inspect import isasyncgenfunction, iscoroutine, iscoroutinefunction

        function_call_timer = Timer()
        function_call_timer.start()
        success: Union[bool, AgentRunException] = False
        result: FunctionExecutionResult = FunctionExecutionResult(status="failure")

        try:
            if (
                iscoroutinefunction(function_call.function.entrypoint)
                or isasyncgenfunction(function_call.function.entrypoint)
                or iscoroutine(function_call.function.entrypoint)
            ):
                result = await function_call.aexecute()
                success = result.status == "success"

            # If any of the hooks are async, we need to run the function call asynchronously
            elif function_call.function.tool_hooks is not None and any(
                iscoroutinefunction(f) for f in function_call.function.tool_hooks
            ):
                result = await function_call.aexecute()
                success = result.status == "success"
            else:
                result = await asyncio.to_thread(function_call.execute)
                success = result.status == "success"
        except AgentRunException as e:
            success = e
        except RunCancelledException:
            raise
        except Exception as e:
            log_error(f"Error executing function {function_call.function.name}: {str(e)}")
            success = False
            raise e

        function_call_timer.stop()
        return success, function_call_timer, function_call, result

    async def arun_function_calls(
        self,
        function_calls: List[FunctionCall],
        function_call_results: List[Message],
        additional_input: Optional[List[Message]] = None,
        current_function_call_count: int = 0,
        function_call_limit: Optional[int] = None,
        skip_pause_check: bool = False,
        result_store: Optional["ResultStore"] = None,
        interrupt: Optional[ToolBatchInterrupt] = None,
    ) -> AsyncIterator[Union[ModelResponse, RunOutputEvent, TeamRunOutputEvent]]:
        # Additional messages from function calls that will be added to the function call results
        if additional_input is None:
            additional_input = []

        from agno.offload.types import NEVER_OFFLOADED_TOOLS

        function_calls_to_run = []
        for fc in function_calls:
            # The read-back tools exist only because offloading replaced a result
            # the model was told to go and read. Counting them against the limit
            # can refuse the very read the run needs to answer.
            counts_against_limit = result_store is None or fc.function.name not in NEVER_OFFLOADED_TOOLS
            if function_call_limit is not None and counts_against_limit:
                current_function_call_count += 1
                # We have reached the function call limit, so we add an error result to the function call results
                if current_function_call_count > function_call_limit:
                    log_debug(
                        f"Tool call limit ({function_call_limit}) reached. "
                        f"Skipping: {fc.function.name} (call #{current_function_call_count})"
                    )
                    function_call_results.append(self.create_tool_call_limit_error_result(fc))
                    # Skip this function call
                    continue
            function_calls_to_run.append(fc)

        # Yield tool_call_started events for all function calls or pause them
        for fc in function_calls_to_run:
            paused_tool_executions = []
            # The function cannot be executed without user confirmation
            if fc.function.requires_confirmation and not skip_pause_check:
                if fc.function.prepare_confirmation is not None:
                    refusal = await self._prepare_confirmation(fc)
                    if refusal is not None:
                        function_call_results.append(refusal)
                        continue
                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_confirmation=True,
                        approval_type=fc.function.approval_type,
                        external_execution_silent=fc.function.external_execution_silent,
                    )
                )
            # If the function requires user input, we yield a message to the user
            if fc.function.requires_user_input and not skip_pause_check:
                user_input_schema = fc.function.user_input_schema
                if fc.arguments and user_input_schema:
                    for name, value in fc.arguments.items():
                        for user_input_field in user_input_schema:
                            if user_input_field.name == name:
                                user_input_field.value = value

                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_user_input=True,
                        approval_type=fc.function.approval_type,
                        user_input_schema=user_input_schema,
                        external_execution_silent=fc.function.external_execution_silent,
                    )
                )
            # If the function is from the user control flow tools, we handle it here
            if (
                fc.function.name == "get_user_input"
                and fc.arguments
                and fc.arguments.get("user_input_fields")
                and not skip_pause_check
            ):
                fc.function.requires_user_input = True
                user_input_schema = []
                for input_field in fc.arguments.get("user_input_fields", []):
                    field_type = input_field.get("field_type")
                    if isinstance(field_type, str):
                        type_mapping = {
                            "str": str,
                            "int": int,
                            "float": float,
                            "bool": bool,
                            "list": list,
                            "dict": dict,
                        }
                        python_type = type_mapping.get(field_type, str)
                    elif isinstance(field_type, type):
                        python_type = field_type
                    else:
                        python_type = str
                    user_input_schema.append(
                        UserInputField(
                            name=input_field.get("field_name"),
                            field_type=python_type,
                            description=input_field.get("field_description"),
                        )
                    )

                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_user_input=True,
                        user_input_schema=user_input_schema,
                    )
                )
            # If the function is from the user feedback tools, we handle it here
            if (
                fc.function.name == "ask_user"
                and fc.arguments
                and fc.arguments.get("questions")
                and not skip_pause_check
            ):
                fc.function.requires_user_input = True
                user_feedback_schema = []
                for q in fc.arguments.get("questions", []):
                    options = None
                    if q.get("options"):
                        options = [
                            UserFeedbackOption(label=opt.get("label", ""), description=opt.get("description"))
                            for opt in q["options"]
                        ]
                    user_feedback_schema.append(
                        UserFeedbackQuestion(
                            question=q.get("question", ""),
                            header=q.get("header"),
                            options=options,
                            multi_select=q.get("multi_select", False),
                        )
                    )

                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        requires_user_input=True,
                        user_feedback_schema=user_feedback_schema,
                    )
                )
            # If the function requires external execution, we yield a message to the user
            if fc.function.external_execution and not skip_pause_check:
                paused_tool_executions.append(
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                        external_execution_required=True,
                        approval_type=fc.function.approval_type,
                        external_execution_silent=fc.function.external_execution_silent,
                    )
                )

            if paused_tool_executions:
                yield ModelResponse(
                    tool_executions=paused_tool_executions,
                    event=ModelResponseEvent.tool_call_paused.value,
                )
                # We don't execute the function calls here
                continue

            yield ModelResponse(
                content=fc.get_call_str(),
                tool_executions=[
                    ToolExecution(
                        tool_call_id=fc.call_id,
                        tool_name=fc.function.name,
                        tool_args=fc.arguments,
                        toolkit=fc.function.owning_toolkit,
                    )
                ],
                event=ModelResponseEvent.tool_call_started.value,
            )

        # Create and run all function calls in parallel (skip ones that need confirmation)
        if skip_pause_check:
            function_calls_to_run = function_calls_to_run
        else:
            function_calls_to_run = [
                fc
                for fc in function_calls_to_run
                if not (
                    fc.function.requires_confirmation
                    or fc.function.external_execution
                    or fc.function.requires_user_input
                )
            ]

        # gather even for a single call: its cancel bookkeeping re-raises
        # caller cancellation even when a tool swallows the CancelledError
        # thrown into it, and its task wrapper isolates the tool's contextvars.
        # A bare await loses both; replicating them needs Task.cancelling(),
        # which requires Python 3.11.
        clock_offset = time() - perf_counter()
        if interrupt is None:
            results = await asyncio.gather(
                *(self.arun_function_call(fc) for fc in function_calls_to_run), return_exceptions=True
            )
        else:
            # A steer that interrupts the run cancels the calls still running. gather then
            # returns a CancelledError for each of those, and the result of every other call.
            call_tasks = [interrupt.start(self.arun_function_call(fc)) for fc in function_calls_to_run]
            interrupt.watch(call_tasks)
            results = await asyncio.gather(*call_tasks, return_exceptions=True)

        # Separate async generators from other results for concurrent processing
        async_generator_results: List[Any] = []
        non_async_generator_results: List[Any] = []

        for result in results:
            if isinstance(result, BaseException):
                non_async_generator_results.append(result)
                continue

            function_call_success, function_call_timer, function_call, function_execution_result = result

            # Check if this result contains an async generator
            if isinstance(function_call.result, (AsyncGeneratorType, AsyncIterator)):
                async_generator_results.append(result)
            else:
                non_async_generator_results.append(result)

        # Process async generators with real-time event streaming using asyncio.Queue
        async_generator_outputs: Dict[int, Tuple[Any, str, Optional[BaseException]]] = {}
        event_queue: asyncio.Queue = asyncio.Queue()
        active_generators_count: int = len(async_generator_results)

        # Create background tasks for each async generator
        async def process_async_generator(result, generator_id):
            function_call_success, function_call_timer, function_call, function_execution_result = result
            function_call_output = ""
            # For generators, resume the timer before consumption
            # since the generator is consumed only once every call of the batch returned
            elapsed_before_consumption = function_call_timer.elapsed
            function_call_timer.start_time = function_call_timer.start() - elapsed_before_consumption

            try:
                async for item in function_call.result:
                    # This function yields agent/team/workflow run events
                    if isinstance(item, _ALL_RUN_OUTPUT_EVENT_TYPES):
                        # We only capture content events
                        if isinstance(item, RunContentEvent) or isinstance(item, TeamRunContentEvent):
                            if item.content is not None and isinstance(item.content, BaseModel):
                                function_call_output += item.content.model_dump_json()
                            else:
                                # Capture output
                                function_call_output += item.content or ""

                            if function_call.function.show_result and item.content is not None:
                                await event_queue.put(ModelResponse(content=item.content))
                                continue

                        if isinstance(item, CustomEvent):
                            function_call_output += str(item)
                            item.tool_call_id = function_call.call_id

                            # For WorkflowCompletedEvent, extract content for final output
                            from agno.run.workflow import WorkflowCompletedEvent

                            if isinstance(item, WorkflowCompletedEvent):
                                if item.content is not None:
                                    if isinstance(item.content, BaseModel):
                                        function_call_output += item.content.model_dump_json()
                                    else:
                                        function_call_output += str(item.content)

                        # Put the event into the queue to be yielded
                        await event_queue.put(item)

                    # Yield custom events emitted by the tool
                    else:
                        function_call_output += str(item)
                        if function_call.function.show_result and item is not None:
                            await event_queue.put(ModelResponse(content=str(item)))

                # Store the final output for this generator
                async_generator_outputs[generator_id] = (result, function_call_output, None)

            except Exception as e:
                # Store the exception
                async_generator_outputs[generator_id] = (result, "", e)

            # For generators, re-stop the timer after consumption
            # since the tool's work runs during iteration
            function_call_timer.stop()

            # Signal that this generator is done
            await event_queue.put(("GENERATOR_DONE", generator_id))

        def _generator_stopped(task: "asyncio.Task[Any]", result: Any, generator_id: int) -> None:
            # A steer cancelled the task: it never reported its output or that it is done.
            if task.cancelled() and generator_id not in async_generator_outputs:
                async_generator_outputs[generator_id] = (result, "", RunInterrupted())
                event_queue.put_nowait(("GENERATOR_DONE", generator_id))

        # Start all async generator tasks
        generator_tasks = []
        for i, result in enumerate(async_generator_results):
            if interrupt is None:
                task = asyncio.create_task(process_async_generator(result, i))
            else:
                task = interrupt.start(process_async_generator(result, i))  # type: ignore[assignment]
                task.add_done_callback(functools.partial(_generator_stopped, result=result, generator_id=i))
            generator_tasks.append(task)
        if interrupt is not None:
            interrupt.watch(generator_tasks)

        # Stream events from the queue as they arrive
        completed_generators_count = 0
        while completed_generators_count < active_generators_count:
            try:
                event = await event_queue.get()

                # Check if this is a completion signal
                if isinstance(event, tuple) and event[0] == "GENERATOR_DONE":
                    completed_generators_count += 1
                    continue

                # Yield the actual event
                yield event

            except Exception as e:
                log_error(f"Error processing async generator event: {str(e)}")
                break

        # Now process all results (non-async generators and completed async generators)
        for i, original_result in enumerate(results):
            # If result is an exception, skip processing it
            if isinstance(original_result, BaseException):
                # Cancellation is intentional, not an error — re-raise without logging
                if isinstance(original_result, RunCancelledException):
                    raise original_result
                if interrupt is not None and interrupt.fired and isinstance(original_result, asyncio.CancelledError):
                    # A steer stopped this call before it returned.
                    yield self._interrupted_function_call(function_calls_to_run[i], function_call_results)
                    continue
                log_error(f"Error during function call: {original_result}")
                raise original_result

            # Unpack result
            function_call_success, function_call_timer, function_call, function_execution_result = original_result

            # Check if this was an async generator that was already processed
            async_function_call_output = None
            stopped_while_yielding = False
            if isinstance(function_call.result, (AsyncGeneratorType, collections.abc.AsyncIterator)):
                # Find the corresponding processed result
                async_gen_index = 0
                for j, result in enumerate(results[: i + 1]):
                    if not isinstance(result, BaseException):
                        _, _, fc, _ = result
                        if isinstance(fc.result, (AsyncGeneratorType, collections.abc.AsyncIterator)):
                            if j == i:  # This is our async generator
                                if async_gen_index in async_generator_outputs:
                                    _, async_function_call_output, error = async_generator_outputs[async_gen_index]
                                    if isinstance(error, RunInterrupted):
                                        stopped_while_yielding = True
                                    elif error:
                                        # Re-raise cancellation — it is not an error
                                        if isinstance(error, RunCancelledException):
                                            raise error
                                        # Handle async generator exceptions gracefully like sync generators
                                        log_error(
                                            f"Error while iterating async generator for {function_call.function.name}: {error}"
                                        )
                                        function_call.error = str(error)
                                        function_call_success = False
                                break
                            async_gen_index += 1

            if stopped_while_yielding:
                # A steer stopped this call while it was yielding.
                yield self._interrupted_function_call(function_call, function_call_results)
                continue

            # The tool paused mid-call to ask the user: the call stays open until the run is continued
            if isinstance(function_call_success, ToolInputRequired):
                yield ModelResponse(
                    tool_executions=[
                        ToolExecution(
                            tool_call_id=function_call.call_id,
                            tool_name=function_call.function.name,
                            tool_args=function_call.arguments,
                            toolkit=function_call.function.owning_toolkit,
                            requires_user_input=function_call_success.url_requests is None,
                            user_input_schema=function_call_success.user_input_schema,
                            requires_url_action=True if function_call_success.url_requests is not None else None,
                            url_requests=function_call_success.url_requests,
                            resume_state=function_call_success.resume_state,
                            pause_source=function_call_success.source,
                            pause_id=function_call_success.pause_id,
                        )
                    ],
                    event=ModelResponseEvent.tool_call_paused.value,
                )
                continue

            updated_session_state = function_execution_result.updated_session_state

            # Handle AgentRunException
            stop_after_tool_call_from_exception = False
            if isinstance(function_call_success, AgentRunException):
                a_exc = function_call_success
                # Update additional messages from function call
                _handle_agent_exception(a_exc, additional_input)
                # If stop_execution is True, mark that we should stop after this tool call
                if a_exc.stop_execution:
                    stop_after_tool_call_from_exception = True
                # Set function call success to False if an exception occurred
                function_call_success = False

            # Process function call output
            function_call_output: str = ""

            # Check if this was an async generator that was already processed
            if async_function_call_output is not None:
                function_call_output = async_function_call_output
                # Events from async generators were already yielded in real-time above
            elif isinstance(function_call.result, (GeneratorType, collections.abc.Iterator)):
                # For generators, resume the timer before consumption
                # since the generator is consumed only once every call of the batch returned
                elapsed_before_consumption = function_call_timer.elapsed
                function_call_timer.start_time = function_call_timer.start() - elapsed_before_consumption
                try:
                    for item in function_call.result:
                        # This function yields agent/team/workflow run events
                        if isinstance(item, _ALL_RUN_OUTPUT_EVENT_TYPES):
                            # We only capture content events
                            if isinstance(item, RunContentEvent) or isinstance(item, TeamRunContentEvent):
                                if item.content is not None and isinstance(item.content, BaseModel):
                                    function_call_output += item.content.model_dump_json()
                                else:
                                    # Capture output
                                    function_call_output += item.content or ""

                                if function_call.function.show_result and item.content is not None:
                                    yield ModelResponse(content=item.content)
                                    continue

                            elif isinstance(item, CustomEvent):
                                function_call_output += str(item)
                                item.tool_call_id = function_call.call_id

                            # Yield the event itself to bubble it up
                            yield item
                        else:
                            function_call_output += str(item)
                            if function_call.function.show_result and item is not None:
                                yield ModelResponse(content=str(item))
                except RunCancelledException:
                    raise
                except Exception as e:
                    log_error(
                        f"Error while iterating function result generator for {function_call.function.name}: {str(e)}"
                    )
                    function_call.error = str(e)
                    function_call_success = False

                # For generators, re-stop the timer after consumption
                # since the tool's work runs during iteration
                function_call_timer.stop()

            # For generators (sync or async), re-capture updated_session_state after consumption
            # since session_state modifications were made during iteration
            if async_function_call_output is not None or isinstance(
                function_call.result,
                (GeneratorType, collections.abc.Iterator, AsyncGeneratorType, collections.abc.AsyncIterator),
            ):
                if updated_session_state is None:
                    if (
                        function_call.function._run_context is not None
                        and function_call.function._run_context.session_state is not None
                    ):
                        updated_session_state = function_call.function._run_context.session_state

            if not (
                async_function_call_output is not None
                or isinstance(
                    function_call.result,
                    (GeneratorType, collections.abc.Iterator, AsyncGeneratorType, collections.abc.AsyncIterator),
                )
            ):
                from agno.tools.function import ToolResult

                if isinstance(function_execution_result.result, ToolResult):
                    tool_result = function_execution_result.result
                    function_call_output = tool_result.content

                    if tool_result.images:
                        function_execution_result.images = tool_result.images
                    if tool_result.videos:
                        function_execution_result.videos = tool_result.videos
                    if tool_result.audios:
                        function_execution_result.audios = tool_result.audios
                    if tool_result.files:
                        function_execution_result.files = tool_result.files
                else:
                    function_call_output = str(function_call.result)

                if function_call.function.show_result and function_call_output is not None:
                    yield ModelResponse(content=function_call_output)

            tool_metrics = _tool_call_metrics(function_call_timer, clock_offset)

            # Replace an oversized successful result with its stored envelope
            # BEFORE the tool message (and the ToolExecution derived from it)
            # is built. Async parity: the a-prefixed store methods do the I/O.
            if result_store is not None:
                function_call_output = await self._asubstitute_tool_result(
                    result_store, function_call, function_call_success, function_call_output
                )
            # Create and yield function call result
            function_call_result = self.create_function_call_result(
                function_call,
                success=function_call_success,
                output=function_call_output,
                timer=function_call_timer,
                function_execution_result=function_execution_result,
            )
            # Override stop_after_tool_call if set by exception
            if stop_after_tool_call_from_exception:
                function_call_result.stop_after_tool_call = True
            yield ModelResponse(
                content=f"{function_call.get_call_str()} completed in {function_call_timer.elapsed:.4f}s. ",
                tool_executions=[
                    ToolExecution(
                        tool_call_id=function_call_result.tool_call_id,
                        tool_name=function_call_result.tool_name,
                        tool_args=function_call_result.tool_args,
                        toolkit=function_call.function.owning_toolkit,
                        tool_call_error=function_call_result.tool_call_error,
                        result=str(function_call_result.content),
                        stop_after_tool_call=function_call_result.stop_after_tool_call,
                        metrics=tool_metrics,
                    )
                ],
                event=ModelResponseEvent.tool_call_completed.value,
                updated_session_state=updated_session_state,
                images=function_execution_result.images,
                videos=function_execution_result.videos,
                audios=function_execution_result.audios,
                files=function_execution_result.files,
            )

            # Add function call result to function call results
            function_call_results.append(function_call_result)

        # Add any additional messages at the end
        if additional_input:
            function_call_results.extend(additional_input)

    def _prepare_function_calls(
        self,
        assistant_message: Message,
        messages: List[Message],
        model_response: ModelResponse,
        functions: Optional[Dict[str, Function]] = None,
    ) -> List[FunctionCall]:
        """
        Prepare function calls from tool calls in the assistant message.
        """
        if model_response.content is None:
            model_response.content = ""
        if model_response.tool_calls is None:
            model_response.tool_calls = []

        function_calls_to_run: List[FunctionCall] = self.get_function_calls_to_run(
            assistant_message=assistant_message, messages=messages, functions=functions
        )
        return function_calls_to_run

    def format_function_call_results(
        self,
        messages: List[Message],
        function_call_results: List[Message],
        compress_tool_results: bool = False,
        **kwargs,
    ) -> None:
        """
        Format function call results.
        """
        if len(function_call_results) > 0:
            messages.extend(function_call_results)

    def _handle_function_call_media(
        self, messages: List[Message], function_call_results: List[Message], send_media_to_model: bool = True
    ) -> None:
        """
        Handle media artifacts from function calls by adding follow-up user messages for generated media if needed.
        """
        if not function_call_results:
            return

        # Collect all media artifacts from function calls
        all_images: List[Image] = []
        all_videos: List[Video] = []
        all_audio: List[Audio] = []
        all_files: List[File] = []

        for result_message in function_call_results:
            if result_message.images:
                all_images.extend(result_message.images)
                # Remove images from tool message to avoid errors on the LLMs
                result_message.images = None

            if result_message.videos:
                all_videos.extend(result_message.videos)
                result_message.videos = None

            if result_message.audio:
                all_audio.extend(result_message.audio)
                result_message.audio = None

            if result_message.files:
                all_files.extend(result_message.files)
                result_message.files = None

        # Only add media message if we should send media to model
        if send_media_to_model and (all_images or all_videos or all_audio or all_files):
            # If we have media artifacts, add a follow-up "user" message instead of a "tool"
            # message with the media artifacts which throws error for some models
            media_message = Message(
                role="user",
                content="The tool call above generated the attached media.",
                images=all_images if all_images else None,
                videos=all_videos if all_videos else None,
                audio=all_audio if all_audio else None,
                files=all_files if all_files else None,
            )
            messages.append(media_message)

    def get_system_message_for_model(self, tools: Optional[List[Any]] = None) -> Optional[str]:
        return self.system_prompt

    def get_instructions_for_model(self, tools: Optional[List[Any]] = None) -> Optional[List[str]]:
        return self.instructions

    def __deepcopy__(self, memo):
        """Create a deep copy of the Model instance.

        Args:
            memo (dict): Dictionary of objects already copied during the current copying pass.

        Returns:
            Model: A new Model instance with deeply copied attributes.
        """
        from copy import copy, deepcopy

        # Create a new instance without calling __init__
        cls = self.__class__
        new_model = cls.__new__(cls)
        memo[id(self)] = new_model

        # Deep copy all attributes except client objects
        for k, v in self.__dict__.items():
            if k in {"response_format", "_tools", "_functions"}:
                continue
            # Skip client objects
            if k in {"client", "async_client", "http_client", "mistral_client", "model_client"}:
                setattr(new_model, k, None)
                continue
            try:
                setattr(new_model, k, deepcopy(v, memo))
            except Exception:
                try:
                    setattr(new_model, k, copy(v))
                except Exception:
                    setattr(new_model, k, v)

        return new_model
