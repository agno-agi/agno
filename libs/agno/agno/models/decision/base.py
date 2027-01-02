import asyncio
import json
from copy import deepcopy
from dataclasses import dataclass, fields
from os import getenv
from time import perf_counter, sleep
from typing import (
    Any,
    Awaitable,
    Callable,
    ClassVar,
    Dict,
    Literal,
    Mapping,
    Optional,
    Tuple,
    Type,
    TypeVar,
    Union,
    overload,
)

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from agno.exceptions import (
    DecisionOutputError,
    DecisionRefusedError,
    ModelAuthenticationError,
    ModelProviderError,
)
from agno.metrics import MessageMetrics
from agno.models.decision.schema import build_output, questions_from_schema
from agno.models.decision.types import (
    AnyAnswer,
    BinaryQuestion,
    Choice,
    DecisionResult,
    GivenAnswer,
    Question,
    RefusalAnswer,
    Score,
    State,
    choice_answer,
    score_answer,
)
from agno.utils.http import get_default_async_client, get_default_sync_client
from agno.utils.log import log_debug
from agno.utils.model_retry import backoff_delay, next_retry_delay

T = TypeVar("T")
SchemaT = TypeVar("SchemaT", bound=BaseModel)

_question_adapter: TypeAdapter = TypeAdapter(Question)

AnswerType = AnyAnswer


@dataclass
class DecisionModel:
    """A model that answers typed questions with probabilities instead of generating text.

    Speaks the System One wire format (`state` plus named `questions`) that Jev introduced and
    Perplexity, Cloudflare and SGLang share. Point `base_url` at any compatible server, or use a
    provider subclass. Providers with a different format override the request and response hooks.
    """

    id: str
    name: str = "DecisionModel"
    provider: Optional[str] = None

    api_key: Optional[str] = None
    base_url: Optional[str] = None
    path: str = "/v1/systemone"
    timeout: Optional[float] = 60.0
    default_headers: Optional[Dict[str, str]] = None
    http_client: Optional[Union[httpx.Client, httpx.AsyncClient]] = None
    client_params: Optional[Dict[str, Any]] = None
    # Extra fields sent with every request, for provider options this class does not model
    request_params: Optional[Dict[str, Any]] = None

    retries: int = 0
    delay_between_retries: int = 1
    exponential_backoff: bool = False

    client: Optional[Any] = None
    async_client: Optional[Any] = None

    # Environment variable the API key is read from; None means the key is optional
    api_key_env: ClassVar[Optional[str]] = None

    def __post_init__(self) -> None:
        if self.provider is None and self.name is not None:
            self.provider = f"{self.name} ({self.id})"

    def get_provider(self) -> str:
        return self.provider or self.name or self.__class__.__name__

    def to_dict(self) -> Dict[str, Any]:
        fields_to_include = {"name": self.name, "id": self.id, "provider": self.provider}
        return {k: v for k, v in fields_to_include.items() if v is not None}

    def __deepcopy__(self, memo: Dict[int, Any]) -> "DecisionModel":
        cls = self.__class__
        new_model = cls.__new__(cls)
        memo[id(self)] = new_model
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name in ("client", "async_client"):
                setattr(new_model, f.name, None)
            elif f.name == "http_client":
                setattr(new_model, f.name, value)
            else:
                setattr(new_model, f.name, deepcopy(value, memo))
        return new_model

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @overload
    def decide(
        self, state: State, questions: Type[SchemaT], *, allow_refusals: Literal[False] = False
    ) -> DecisionResult[SchemaT, GivenAnswer]: ...

    @overload
    def decide(
        self, state: State, questions: Type[SchemaT], *, allow_refusals: bool
    ) -> DecisionResult[SchemaT, AnyAnswer]: ...

    @overload
    def decide(
        self, state: State, questions: Mapping[str, Any], *, allow_refusals: Literal[False] = False
    ) -> DecisionResult[None, GivenAnswer]: ...

    @overload
    def decide(
        self, state: State, questions: Mapping[str, Any], *, allow_refusals: bool
    ) -> DecisionResult[None, AnyAnswer]: ...

    def decide(
        self, state: State, questions: Union[Mapping[str, Any], Type[BaseModel]], *, allow_refusals: bool = False
    ) -> DecisionResult[Any, Any]:
        """Answer every question about `state` in one request.

        `questions` is a mapping of names to questions, or a pydantic model class whose fields become the
        questions; the filled instance is then on `result.output`.

        A refused question raises DecisionRefusedError unless `allow_refusals` is set, in which case its answer
        is a RefusalAnswer. Some providers refuse whenever the input does not contain the answer, so pass
        `allow_refusals=True` when a question may not apply to every input.
        """
        schema, validated = self._resolve(state, questions)
        body = {**(self.request_params or {}), **self._build_request(state, validated)}
        log_debug(f"{self.get_provider()} deciding {len(validated)} question(s)")
        start = perf_counter()
        # Parsed inside the retried call, so a response that does not parse is retried like any other 502
        result = self._with_retry(lambda: self._finish(self._request(body), validated, start))
        return _complete(result, schema, allow_refusals)

    @overload
    async def adecide(
        self, state: State, questions: Type[SchemaT], *, allow_refusals: Literal[False] = False
    ) -> DecisionResult[SchemaT, GivenAnswer]: ...

    @overload
    async def adecide(
        self, state: State, questions: Type[SchemaT], *, allow_refusals: bool
    ) -> DecisionResult[SchemaT, AnyAnswer]: ...

    @overload
    async def adecide(
        self, state: State, questions: Mapping[str, Any], *, allow_refusals: Literal[False] = False
    ) -> DecisionResult[None, GivenAnswer]: ...

    @overload
    async def adecide(
        self, state: State, questions: Mapping[str, Any], *, allow_refusals: bool
    ) -> DecisionResult[None, AnyAnswer]: ...

    async def adecide(
        self, state: State, questions: Union[Mapping[str, Any], Type[BaseModel]], *, allow_refusals: bool = False
    ) -> DecisionResult[Any, Any]:
        """Answer every question about `state` in one request. See `decide`."""
        schema, validated = self._resolve(state, questions)
        body = {**(self.request_params or {}), **self._build_request(state, validated)}
        log_debug(f"{self.get_provider()} deciding {len(validated)} question(s)")
        start = perf_counter()

        async def attempt() -> DecisionResult[Any, Any]:
            return self._finish(await self._arequest(body), validated, start)

        return _complete(await self._awith_retry(attempt), schema, allow_refusals)

    # ------------------------------------------------------------------
    # Wire format hooks
    # ------------------------------------------------------------------

    def _build_request(
        self, state: State, questions: Dict[str, Union[BinaryQuestion, Choice, Score]]
    ) -> Dict[str, Any]:
        return {
            "model": self.id,
            "state": json_safe(state),
            "questions": {name: self._question_to_wire(q) for name, q in questions.items()},
        }

    def _question_to_wire(self, question: Union[BinaryQuestion, Choice, Score]) -> Dict[str, Any]:
        wire_type = "noul" if isinstance(question, BinaryQuestion) else question.type
        wire: Dict[str, Any] = {"type": wire_type, "instructions": question.instructions}
        if isinstance(question, BinaryQuestion):
            if question.yes is not None and question.no is not None:
                wire["criteria"] = {"true": question.yes, "false": question.no}
        elif isinstance(question, Choice):
            wire["criteria"] = dict(question.options or {})
        else:
            wire["criteria"] = [
                f"{label}: {description}" if description else label
                for label, description in (question.levels or {}).items()
            ]
        return wire

    def _parse_response(
        self, raw: Dict[str, Any], questions: Dict[str, Union[BinaryQuestion, Choice, Score]]
    ) -> DecisionResult:
        answers_raw = raw.get("answers") or {}
        if not isinstance(answers_raw, dict):
            raise self._provider_error(f"Response `answers` is not an object: {str(answers_raw)[:500]}")
        answers: Dict[str, AnswerType] = {}
        for name, question in questions.items():
            answer = answers_raw.get(name)
            if answer is None:
                raise self._provider_error(f"Response has no answer for question '{name}'")
            answers[name] = self._parse_answer(name, question, answer)
        return DecisionResult(
            answers=answers, model=raw.get("model") or self.id, metrics=self._usage_to_metrics(raw.get("usage"))
        )

    def _parse_answer(
        self, name: str, question: Union[BinaryQuestion, Choice, Score], answer: Dict[str, Any]
    ) -> AnswerType:
        try:
            if answer.get("type") == "refusal":
                return RefusalAnswer()
            if isinstance(question, BinaryQuestion):
                return question.answer(float(answer["noul"]), answer.get("confidence"))
            if isinstance(question, Choice):
                probabilities = {str(k): float(v) for k, v in answer["probabilities"].items()}
                return choice_answer(question, answer["choice"], probabilities, answer.get("confidence"))
            by_index = {int(k): float(v) for k, v in answer["probabilities"].items()}
            return score_answer(question, float(answer["score"]), by_index, answer.get("confidence"))
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            raise self._provider_error(
                f"Answer for question '{name}' does not match the question ({e}): {answer}"
            ) from e

    def _usage_to_metrics(self, usage: Optional[Dict[str, Any]]) -> MessageMetrics:
        metrics = MessageMetrics()
        if isinstance(usage, dict):
            metrics.cost = usage.get("cost")
            metrics.input_tokens = token_count(usage.get("input_tokens"))
            metrics.output_tokens = token_count(usage.get("output_tokens"))
            metrics.total_tokens = (
                token_count(usage.get("total_tokens")) or metrics.input_tokens + metrics.output_tokens
            )
        return metrics

    # ------------------------------------------------------------------
    # Transport hooks
    # ------------------------------------------------------------------

    def _request(self, body: Dict[str, Any]) -> Dict[str, Any]:
        try:
            response = self.get_client().post(self._url(), json=body, headers=self._headers(), timeout=self.timeout)
        except httpx.RequestError as e:
            raise self._provider_error(f"Request to {self.get_provider()} failed: {e}") from e
        return self._handle_response(response)

    async def _arequest(self, body: Dict[str, Any]) -> Dict[str, Any]:
        try:
            response = await self.get_async_client().post(
                self._url(), json=body, headers=self._headers(), timeout=self.timeout
            )
        except httpx.RequestError as e:
            raise self._provider_error(f"Request to {self.get_provider()} failed: {e}") from e
        return self._handle_response(response)

    def get_client(self) -> httpx.Client:
        if isinstance(self.http_client, httpx.Client):
            return self.http_client
        if self.http_client is not None:
            raise TypeError("`http_client` is an httpx.AsyncClient; decide() needs an httpx.Client")
        if not self.client_params:
            return get_default_sync_client()
        if self.client is None or self.client.is_closed:
            self.client = httpx.Client(**self.client_params)
        return self.client

    def get_async_client(self) -> httpx.AsyncClient:
        if isinstance(self.http_client, httpx.AsyncClient):
            return self.http_client
        if self.http_client is not None:
            raise TypeError("`http_client` is an httpx.Client; adecide() needs an httpx.AsyncClient")
        if not self.client_params:
            return get_default_async_client()
        if self.async_client is None or self.async_client.is_closed:
            self.async_client = httpx.AsyncClient(**self.client_params)
        return self.async_client

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _get_api_key(self) -> Optional[str]:
        if not self.api_key and self.api_key_env:
            self.api_key = getenv(self.api_key_env)
            if not self.api_key:
                raise ModelAuthenticationError(
                    message=f"{self.api_key_env} not set. Please set the {self.api_key_env} environment variable.",
                    model_name=self.name,
                )
        return self.api_key

    def _url(self) -> str:
        if not self.base_url:
            raise ValueError(f"{self.__class__.__name__} needs a `base_url`")
        return f"{self.base_url.rstrip('/')}/{self.path.lstrip('/')}"

    def _headers(self) -> Dict[str, str]:
        headers = dict(self.default_headers or {})
        api_key = self._get_api_key()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        if response.is_success:
            try:
                body = response.json()
            except ValueError as e:
                raise self._provider_error(f"Response is not JSON: {response.text[:500]}") from e
            if not isinstance(body, dict):
                raise self._provider_error(f"Response is not a JSON object: {response.text[:500]}")
            return body
        message = _error_message(response)
        if response.status_code in (401, 403):
            raise ModelAuthenticationError(message=message, status_code=response.status_code, model_name=self.name)
        raise self._provider_error(message, status_code=response.status_code)

    def _provider_error(self, message: str, status_code: int = 502) -> ModelProviderError:
        return ModelProviderError.classify(
            ModelProviderError(message=message, status_code=status_code, model_name=self.name, model_id=self.id)
        )

    def _resolve(
        self, state: State, questions: Union[Mapping[str, Any], Type[BaseModel]]
    ) -> Tuple[Optional[Type[BaseModel]], Dict[str, Union[BinaryQuestion, Choice, Score]]]:
        if isinstance(questions, type) and issubclass(questions, BaseModel):
            return questions, self._validate(state, questions_from_schema(questions))
        if not isinstance(questions, Mapping):
            given = questions.__name__ if isinstance(questions, type) else type(questions).__name__
            raise TypeError(
                f"questions must be a mapping of names to questions or a pydantic BaseModel class, got {given}"
            )
        return None, self._validate(state, questions)

    def _validate(self, state: State, questions: Mapping[str, Any]) -> Dict[str, Union[BinaryQuestion, Choice, Score]]:
        if not isinstance(state, (str, dict, list)):
            raise TypeError(f"state must be a str, dict or list of str, got {type(state).__name__}")
        if isinstance(state, list) and not all(isinstance(item, str) for item in state):
            raise TypeError("state must be a str, dict or list of str; the list has items that are not str")
        if not questions:
            raise ValueError("decide() needs at least one question")
        validated: Dict[str, Union[BinaryQuestion, Choice, Score]] = {}
        for name, question in questions.items():
            if not isinstance(name, str) or not name:
                raise ValueError("Question names must be non-empty strings")
            validated[name] = (
                question
                if isinstance(question, (BinaryQuestion, Choice, Score))
                else _question_adapter.validate_python(question)
            )
            _check_complete(name, validated[name])
        return validated

    def _finish(
        self, raw: Dict[str, Any], questions: Dict[str, Union[BinaryQuestion, Choice, Score]], start: float
    ) -> DecisionResult:
        result = self._parse_response(raw, questions)
        result.raw = raw
        if result.metrics is not None:
            from agno.models._tool_metrics import _active
            from agno.models.response import ModelResponse
            from agno.pricing import _price_model_usage

            result.metrics.duration = perf_counter() - start
            _price_model_usage(self, result.metrics, raw.get("service_tier"))
            collector = _active.get()
            if collector is not None:
                collector.requests[id(result.metrics)] = (ModelResponse(response_usage=result.metrics), self)
        return result

    def _next_retry_delay(self, error: ModelProviderError, attempt: int) -> float:
        return next_retry_delay(
            error,
            attempt,
            retries=self.retries,
            delay=backoff_delay(attempt, self.delay_between_retries, self.exponential_backoff),
        )

    def _with_retry(self, call: Callable[[], T]) -> T:
        for attempt in range(self.retries + 1):
            try:
                return call()
            except ModelProviderError as e:
                sleep(self._next_retry_delay(e, attempt))
        raise RuntimeError("Retry loop ended without a result")

    async def _awith_retry(self, call: Callable[[], Awaitable[T]]) -> T:
        for attempt in range(self.retries + 1):
            try:
                return await call()
            except ModelProviderError as e:
                await asyncio.sleep(self._next_retry_delay(e, attempt))
        raise RuntimeError("Retry loop ended without a result")


def _complete(
    result: DecisionResult[Any, Any], schema: Optional[Type[BaseModel]], allow_refusals: bool
) -> DecisionResult[Any, Any]:
    """Raise on refusals the caller did not allow, then fill the schema output."""
    refused = [name for name, answer in result.answers.items() if isinstance(answer, RefusalAnswer)]
    if refused and not allow_refusals:
        raise DecisionRefusedError(refused, result=result)
    if schema is not None:
        try:
            result.output = build_output(schema, result.answers)
        except DecisionRefusedError as e:
            e.result = result
            raise
        except ValidationError as e:
            raise DecisionOutputError(f"The answers do not satisfy {schema.__name__}: {e}", result=result) from e
    return result


def _check_complete(name: str, question: Union[BinaryQuestion, Choice, Score]) -> None:
    if not question.instructions:
        raise ValueError(f"Question '{name}' needs `instructions`")
    if isinstance(question, Choice) and question.options is None:
        raise ValueError(f"Choice question '{name}' needs `options`")
    if isinstance(question, Score) and question.levels is None:
        raise ValueError(f"Score question '{name}' needs `levels`")


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text or f"HTTP {response.status_code}"
    error = body
    if isinstance(body, dict):
        # OpenAI-style bodies nest the error under "error", TypeSafe under "detail"
        error = body.get("error") or body.get("detail") or body
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error)


def json_safe(state: State) -> State:
    """The state with values JSON cannot encode, such as datetimes, turned into strings."""
    if isinstance(state, str):
        return state
    return json.loads(json.dumps(state, default=str))


def token_count(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0
