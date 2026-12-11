import warnings
from dataclasses import dataclass
from os import getenv
from typing import Any, AsyncIterator, Dict, Iterator, List, Optional, Type, Union

from pydantic import BaseModel

from agno.exceptions import ModelProviderError
from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse
from agno.run.agent import RunOutput
from agno.utils.log import log_debug, log_error
from agno.utils.models.mistral import format_messages

try:
    from mistralai.client import Mistral as MistralClient
    from mistralai.client.errors import HTTPValidationError, SDKError
    from mistralai.client.models import (
        AssistantMessage,
        ChatCompletionResponse,
        CompletionEvent,
        DeltaMessage,
        SystemMessage,
        ToolMessage,
        UserMessage,
    )
    from mistralai.client.types.basemodel import Unset
    from mistralai.extra import response_format_from_pydantic_model
    from mistralai.extra.struct_chat import ParsedChatCompletionResponse
except ImportError:
    raise ImportError("`mistralai` not installed. Please install using `pip install mistralai`")

MistralMessage = Union[UserMessage, AssistantMessage, SystemMessage, ToolMessage]


@dataclass
class MistralChat(Model):
    """
    MistralChat is a model that uses the Mistral API to generate responses to messages.

    For more information, see the Mistral API documentation: https://docs.mistral.ai/capabilities/completion/
    """

    id: str = "mistral-large-latest"
    name: str = "MistralChat"
    provider: str = "Mistral"

    supports_native_structured_outputs: bool = True

    # -*- Request parameters
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    top_p: Optional[float] = None
    random_seed: Optional[int] = None
    frequency_penalty: Optional[float] = None
    presence_penalty: Optional[float] = None
    stop: Optional[Union[str, List[str]]] = None
    safe_mode: bool = False
    safe_prompt: bool = False
    request_params: Optional[Dict[str, Any]] = None
    # -*- Client parameters
    api_key: Optional[str] = None
    endpoint: Optional[str] = None
    max_retries: Optional[int] = None
    timeout: Optional[int] = None
    client_params: Optional[Dict[str, Any]] = None
    # -*- Provide the Mistral Client manually
    mistral_client: Optional[MistralClient] = None

    def __post_init__(self):
        super().__post_init__()
        if self.max_retries is not None:
            warnings.warn(
                "MistralChat.max_retries is deprecated and ignored: the mistralai SDK bounds retries by elapsed time, "
                "not attempt count. Use retries=... or client_params={'retry_config': mistralai.client.utils.retries.RetryConfig(...)} instead.",
                DeprecationWarning,
                stacklevel=3,
            )
        if self.safe_mode:
            warnings.warn(
                "MistralChat.safe_mode is deprecated; use safe_prompt=True instead.",
                DeprecationWarning,
                stacklevel=3,
            )

    def get_client(self) -> MistralClient:
        """
        Get the Mistral client.

        Returns:
            MistralClient: The Mistral client instance.
        """
        if self.mistral_client:
            return self.mistral_client

        _client_params = self._get_client_params()
        self.mistral_client = MistralClient(**_client_params)
        return self.mistral_client

    def _get_client_params(self) -> Dict[str, Any]:
        """
        Get the client parameters for initializing Mistral clients.

        Returns:
            Dict[str, Any]: The client parameters.
        """
        client_params: Dict[str, Any] = {}

        self.api_key = self.api_key or getenv("MISTRAL_API_KEY")
        if not self.api_key:
            log_error("MISTRAL_API_KEY not set. Please set the MISTRAL_API_KEY environment variable.")

        client_params.update(
            {
                "api_key": self.api_key,
                "server_url": self.endpoint,
                "timeout_ms": int(self.timeout * 1000) if self.timeout is not None else None,
            }
        )

        if self.client_params is not None:
            client_params.update(self.client_params)

        # Remove None values
        return {k: v for k, v in client_params.items() if v is not None}

    def get_request_params(
        self,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Get the API kwargs for the Mistral model.

        Returns:
            Dict[str, Any]: The API kwargs.
        """
        _request_params: Dict[str, Any] = {}
        if self.temperature is not None:
            _request_params["temperature"] = self.temperature
        if self.max_tokens is not None:
            _request_params["max_tokens"] = self.max_tokens
        if self.top_p is not None:
            _request_params["top_p"] = self.top_p
        if self.random_seed is not None:
            _request_params["random_seed"] = self.random_seed
        if self.frequency_penalty is not None:
            _request_params["frequency_penalty"] = self.frequency_penalty
        if self.presence_penalty is not None:
            _request_params["presence_penalty"] = self.presence_penalty
        if self.stop is not None:
            _request_params["stop"] = self.stop
        if self.safe_prompt or self.safe_mode:
            _request_params["safe_prompt"] = True
        if isinstance(response_format, type) and issubclass(response_format, BaseModel):
            _request_params["response_format"] = response_format_from_pydantic_model(response_format)
        elif isinstance(response_format, dict):
            _request_params["response_format"] = response_format
        if tools:
            _request_params["tools"] = tools
            if tool_choice is None:
                _request_params["tool_choice"] = "auto"
            else:
                _request_params["tool_choice"] = tool_choice
        if self.request_params:
            _request_params.update(self.request_params)

        if _request_params:
            log_debug(f"Calling {self.provider} with request parameters: {_request_params}", log_level=2)
        return _request_params

    def to_dict(self) -> Dict[str, Any]:
        """
        Convert the model to a dictionary.

        Returns:
            Dict[str, Any]: The dictionary representation of the model.
        """
        _dict = super().to_dict()
        _dict.update(
            {
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
                "top_p": self.top_p,
                "random_seed": self.random_seed,
                "frequency_penalty": self.frequency_penalty,
                "presence_penalty": self.presence_penalty,
                "stop": self.stop,
                "safe_mode": self.safe_mode,
                "safe_prompt": self.safe_prompt,
            }
        )
        cleaned_dict = {k: v for k, v in _dict.items() if v is not None}
        return cleaned_dict

    def invoke(
        self,
        messages: List[Message],
        assistant_message: Message,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[RunOutput] = None,
        compress_tool_results: bool = False,
    ) -> ModelResponse:
        """
        Send a chat completion request to the Mistral model.
        """
        mistral_messages = format_messages(messages, compress_tool_results)
        try:
            response: Union[ChatCompletionResponse, ParsedChatCompletionResponse]
            assistant_message.metrics.start_timer()
            response = self.get_client().chat.complete(
                model=self.id,
                messages=mistral_messages,
                **self.get_request_params(response_format=response_format, tools=tools, tool_choice=tool_choice),
            )

            assistant_message.metrics.stop_timer()

            model_response = self._parse_provider_response(response, response_format=response_format)

            return model_response

        except HTTPValidationError as e:
            log_error(f"HTTPValidationError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e
        except SDKError as e:
            log_error(f"SDKError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e

    def invoke_stream(
        self,
        messages: List[Message],
        assistant_message: Message,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[RunOutput] = None,
        compress_tool_results: bool = False,
    ) -> Iterator[ModelResponse]:
        """
        Stream the response from the Mistral model.
        """
        mistral_messages = format_messages(messages, compress_tool_results)

        assistant_message.metrics.start_timer()

        try:
            for chunk in self.get_client().chat.stream(
                model=self.id,
                messages=mistral_messages,
                **self.get_request_params(response_format=response_format, tools=tools, tool_choice=tool_choice),
            ):
                yield self._parse_provider_response_delta(chunk)

            assistant_message.metrics.stop_timer()

        except HTTPValidationError as e:
            log_error(f"HTTPValidationError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e
        except SDKError as e:
            log_error(f"SDKError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e

    async def ainvoke(
        self,
        messages: List[Message],
        assistant_message: Message,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[RunOutput] = None,
        compress_tool_results: bool = False,
    ) -> ModelResponse:
        """
        Send an asynchronous chat completion request to the Mistral API.
        """
        mistral_messages = format_messages(messages, compress_tool_results)
        try:
            response: Union[ChatCompletionResponse, ParsedChatCompletionResponse]
            assistant_message.metrics.start_timer()
            response = await self.get_client().chat.complete_async(
                model=self.id,
                messages=mistral_messages,
                **self.get_request_params(response_format=response_format, tools=tools, tool_choice=tool_choice),
            )

            assistant_message.metrics.stop_timer()

            model_response = self._parse_provider_response(response, response_format=response_format)

            return model_response
        except HTTPValidationError as e:
            log_error(f"HTTPValidationError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e
        except SDKError as e:
            log_error(f"SDKError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e

    async def ainvoke_stream(
        self,
        messages: List[Message],
        assistant_message: Message,
        response_format: Optional[Union[Dict, Type[BaseModel]]] = None,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
        run_response: Optional[RunOutput] = None,
        compress_tool_results: bool = False,
    ) -> AsyncIterator[ModelResponse]:
        """
        Stream an asynchronous response from the Mistral API.
        """
        mistral_messages = format_messages(messages, compress_tool_results)
        try:
            assistant_message.metrics.start_timer()

            async for chunk in await self.get_client().chat.stream_async(
                model=self.id,
                messages=mistral_messages,
                **self.get_request_params(response_format=response_format, tools=tools, tool_choice=tool_choice),
            ):
                yield self._parse_provider_response_delta(chunk)

            assistant_message.metrics.stop_timer()

        except HTTPValidationError as e:
            log_error(f"HTTPValidationError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e
        except SDKError as e:
            log_error(f"SDKError from Mistral: {str(e)}")
            raise ModelProviderError(message=str(e), model_name=self.name, model_id=self.id) from e

    def _parse_provider_response(self, response: ChatCompletionResponse, **kwargs) -> ModelResponse:
        """
        Parse the response from the Mistral model.

        Args:
            response (ChatCompletionResponse): The response from the model.
        """
        model_response = ModelResponse()
        if response.choices is not None and len(response.choices) > 0:
            response_message: AssistantMessage = response.choices[0].message  # type: ignore

            # -*- Set content
            model_response.content = response_message.content  # type: ignore

            # -*- Set role
            model_response.role = response_message.role

            # -*- Set tool calls
            if isinstance(response_message.tool_calls, list) and len(response_message.tool_calls) > 0:
                model_response.tool_calls = []
                for tool_call in response_message.tool_calls:
                    model_response.tool_calls.append(
                        {
                            "id": tool_call.id,
                            "type": "function",
                            "function": tool_call.function.model_dump(),
                        }
                    )

        if response.usage is not None:
            model_response.response_usage = self._get_metrics(response.usage)

        return model_response

    def _parse_provider_response_delta(self, response_delta: CompletionEvent) -> ModelResponse:
        """
        Parse the response delta from the Mistral model.
        """
        model_response = ModelResponse()

        delta_message: DeltaMessage = response_delta.data.choices[0].delta
        if delta_message.role is not None and not isinstance(delta_message.role, Unset):
            model_response.role = delta_message.role  # type: ignore

        if (
            delta_message.content is not None
            and not isinstance(delta_message.content, Unset)
            and isinstance(delta_message.content, str)
        ):
            model_response.content = delta_message.content

        if delta_message.tool_calls is not None:
            model_response.tool_calls = []
            for tool_call in delta_message.tool_calls:
                model_response.tool_calls.append(
                    {
                        "id": tool_call.id,  # type: ignore
                        "type": "function",
                        "index": tool_call.index,
                        "function": {
                            "name": tool_call.function.name,  # type: ignore
                            "arguments": tool_call.function.arguments,  # type: ignore
                        },
                    }
                )

        if response_delta.data.usage is not None:
            model_response.response_usage = self._get_metrics(response_delta.data.usage)

        return model_response

    def parse_tool_calls(self, tool_calls_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Assemble streamed tool-call deltas into complete tool calls.

        Mistral streams one tool call across several deltas: the first carries the id and
        function name, and later deltas carry argument fragments while repeating the stream
        index and sending the id as the string "null". Fragments are grouped by that index so
        a single call is executed once with its complete arguments. Parallel calls sent without
        an index all arrive under index 0, so a new id under an existing index starts its own
        call instead of being merged into the previous one.
        """
        if not tool_calls_data:
            return []

        tool_calls: List[Dict[str, Any]] = []
        tool_calls_by_index: Dict[Any, Dict[str, Any]] = {}

        for fragment in tool_calls_data:
            index = fragment.get("index")
            # A fragment without an index is a standalone call, matching the Mistral SDK
            # accumulator, which appends a new entry in that case instead of merging.
            key = index if isinstance(index, int) else object()

            fragment_id = fragment.get("id")
            has_new_id = bool(fragment_id) and fragment_id != "null"

            tool_call = tool_calls_by_index.get(key)
            if tool_call is not None and has_new_id:
                existing_id = tool_call.get("id")
                if existing_id and existing_id != "null" and existing_id != fragment_id:
                    # The Mistral SDK defaults a missing stream index to 0, so parallel
                    # calls sent without an index share a key. A different valid id starts
                    # a new call instead of overwriting the previous one, and following
                    # fragments with the id "null" attach to that new call.
                    tool_call = None

            if tool_call is None:
                tool_call = {"id": None, "type": "function", "function": {"name": "", "arguments": ""}}
                tool_calls_by_index[key] = tool_call
                tool_calls.append(tool_call)

            if has_new_id:
                tool_call["id"] = fragment_id

            fragment_type = fragment.get("type")
            if fragment_type:
                tool_call["type"] = fragment_type

            function = fragment.get("function")
            if isinstance(function, dict):
                name = function.get("name")
                if name:
                    tool_call["function"]["name"] = name

                arguments = function.get("arguments")
                if isinstance(arguments, str) and arguments:
                    tool_call["function"]["arguments"] += arguments  # type: ignore[operator]

        return tool_calls

    def _get_metrics(self, response_usage: Any) -> MessageMetrics:
        """
        Parse the given Mistral usage into an Agno MessageMetrics object.

        Args:
            response_usage: Usage data from Mistral

        Returns:
            MessageMetrics: Parsed metrics data
        """
        metrics = MessageMetrics()

        metrics.input_tokens = response_usage.prompt_tokens or 0
        metrics.output_tokens = response_usage.completion_tokens or 0
        metrics.total_tokens = metrics.input_tokens + metrics.output_tokens

        # mistralai 3.x returns the token details as a dict
        if hasattr(response_usage, "prompt_tokens_details") and response_usage.prompt_tokens_details:
            prompt_details = response_usage.prompt_tokens_details
            if isinstance(prompt_details, dict):
                metrics.cache_read_tokens = prompt_details.get("cached_tokens", 0) or 0
            else:
                metrics.cache_read_tokens = getattr(prompt_details, "cached_tokens", 0) or 0
        if hasattr(response_usage, "completion_tokens_details") and response_usage.completion_tokens_details:
            completion_details = response_usage.completion_tokens_details
            if isinstance(completion_details, dict):
                metrics.reasoning_tokens = completion_details.get("reasoning_tokens", 0) or 0
            else:
                metrics.reasoning_tokens = getattr(completion_details, "reasoning_tokens", 0) or 0

        return metrics
