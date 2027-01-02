import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple, Union

from typing_extensions import Literal

from agno.knowledge.embedder._usage import _openai_usage
from agno.knowledge.embedder.base import (
    Embedder,
    _embedding_error,
    aembed_texts_individually,
    first_embedding,
    pad_batch_embeddings,
    raise_embedding_error,
)
from agno.utils.log import log_debug, log_warning

try:
    from openai import AsyncOpenAI
    from openai import OpenAI as OpenAIClient
    from openai.types.create_embedding_response import CreateEmbeddingResponse
except ImportError:
    raise ImportError("`openai` not installed")


if TYPE_CHECKING:
    from agno.knowledge.embedder.azure_openai import AzureOpenAIEmbedder


async def _acreate_embedding(
    embedder: Union["OpenAIEmbedder", "AzureOpenAIEmbedder"], params: Dict[str, Any]
) -> CreateEmbeddingResponse:
    # A supplied gateway can carry its own credentials, URL and transport.
    sync_client, async_client = embedder._configured_clients()
    if sync_client is not None and async_client is None:
        return await asyncio.to_thread(sync_client.embeddings.create, **params)
    return await embedder.aclient.embeddings.create(**params)


@dataclass
class OpenAIEmbedder(Embedder):
    id: str = "text-embedding-3-small"
    dimensions: Optional[int] = None
    encoding_format: Literal["float", "base64"] = "float"
    user: Optional[str] = None
    api_key: Optional[str] = None
    organization: Optional[str] = None
    base_url: Optional[str] = None
    request_params: Optional[Dict[str, Any]] = None
    client_params: Optional[Dict[str, Any]] = None
    _client_fields = ("openai_client", "async_client")
    openai_client: Optional[OpenAIClient] = None
    async_client: Optional[AsyncOpenAI] = None

    @property
    def _pricing_provider(self) -> str:
        return "OpenAI" if type(self) is OpenAIEmbedder else type(self).__name__

    def __post_init__(self):
        if self.dimensions is None:
            self.dimensions = 3072 if self.id == "text-embedding-3-large" else 1536

    @property
    def client(self) -> OpenAIClient:
        if self.openai_client:
            return self.openai_client

        _client_params: Dict[str, Any] = {
            "api_key": self.api_key,
            "organization": self.organization,
            "base_url": self.base_url,
        }
        _client_params = {k: v for k, v in _client_params.items() if v is not None}
        if self.client_params:
            _client_params.update(self.client_params)
        self.openai_client = OpenAIClient(**_client_params)
        self._default_client = self.openai_client
        return self.openai_client

    @property
    def aclient(self) -> AsyncOpenAI:
        if self.async_client:
            return self.async_client
        params = {
            "api_key": self.api_key,
            "organization": self.organization,
            "base_url": self.base_url,
        }
        filtered_params: Dict[str, Any] = {k: v for k, v in params.items() if v is not None}
        if self.client_params:
            filtered_params.update(self.client_params)
        self.async_client = AsyncOpenAI(**filtered_params)
        self._default_async_client = self.async_client
        return self.async_client

    def response(self, text: str) -> CreateEmbeddingResponse:
        _request_params: Dict[str, Any] = {
            "input": text,
            "model": self.id,
            "encoding_format": self.encoding_format,
        }
        if self.user is not None:
            _request_params["user"] = self.user
        # Pass dimensions for text-embedding-3 models or when using custom base_url (third-party APIs)
        if self.id.startswith("text-embedding-3") or self.base_url is not None:
            _request_params["dimensions"] = self.dimensions
        if self.request_params:
            _request_params.update(self.request_params)
        return self.client.embeddings.create(**_request_params)

    def get_embedding(self, text: str) -> List[float]:
        try:
            response: CreateEmbeddingResponse = self.response(text=text)
            _openai_usage(response, self.id, self._pricing_provider, self)
            entry = first_embedding(response.data, "OpenAI")
            return entry.embedding if entry else []
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="OpenAI")

    def get_embedding_and_usage(self, text: str) -> Tuple[List[float], Optional[Dict]]:
        try:
            response: CreateEmbeddingResponse = self.response(text=text)

            usage = _openai_usage(response, self.id, self._pricing_provider, self)
            entry = first_embedding(response.data, "OpenAI")
            embedding = entry.embedding if entry else []
            return embedding, usage
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="OpenAI")

    async def async_get_embedding(self, text: str) -> List[float]:
        req: Dict[str, Any] = {
            "input": text,
            "model": self.id,
            "encoding_format": self.encoding_format,
        }
        if self.user is not None:
            req["user"] = self.user
        # Pass dimensions for text-embedding-3 models or when using custom base_url (third-party APIs)
        if self.id.startswith("text-embedding-3") or self.base_url is not None:
            req["dimensions"] = self.dimensions
        if self.request_params:
            req.update(self.request_params)

        try:
            response: CreateEmbeddingResponse = await _acreate_embedding(self, req)
            _openai_usage(response, self.id, self._pricing_provider, self)
            entry = first_embedding(response.data, "OpenAI")
            return entry.embedding if entry else []
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="OpenAI")

    async def async_get_embedding_and_usage(self, text: str):
        req: Dict[str, Any] = {
            "input": text,
            "model": self.id,
            "encoding_format": self.encoding_format,
        }
        if self.user is not None:
            req["user"] = self.user
        # Pass dimensions for text-embedding-3 models or when using custom base_url (third-party APIs)
        if self.id.startswith("text-embedding-3") or self.base_url is not None:
            req["dimensions"] = self.dimensions
        if self.request_params:
            req.update(self.request_params)

        try:
            response = await _acreate_embedding(self, req)
            usage = _openai_usage(response, self.id, self._pricing_provider, self)
            entry = first_embedding(response.data, "OpenAI")
            embedding = entry.embedding if entry else []
            return embedding, usage
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="OpenAI")

    async def async_get_embeddings_batch_and_usage(
        self, texts: List[str]
    ) -> Tuple[List[List[float]], List[Optional[Dict]]]:
        dimensions = self.dimensions if self.id.startswith("text-embedding-3") or self.base_url is not None else None
        return await _aembed_batches(self, texts, self._pricing_provider, dimensions)


async def _aembed_batches(
    embedder: Union[OpenAIEmbedder, "AzureOpenAIEmbedder"],
    texts: List[str],
    provider: str,
    dimensions: Optional[int],
) -> Tuple[List[List[float]], List[Optional[Dict]]]:
    """Keep one output slot per input. Only retry individual texts for input-specific failures."""
    all_embeddings: List[List[float]] = []
    all_usage: List[Optional[Dict]] = []
    log_debug(f"Getting {provider} embeddings for {len(texts)} texts in batches of {embedder.batch_size}")
    for i in range(0, len(texts), embedder.batch_size):
        batch = texts[i : i + embedder.batch_size]
        params: Dict[str, Any] = {"input": batch, "model": embedder.id, "encoding_format": embedder.encoding_format}
        if embedder.user is not None:
            params["user"] = embedder.user
        if dimensions is not None:
            params["dimensions"] = dimensions
        if embedder.request_params:
            params.update(embedder.request_params)
        try:
            response = await _acreate_embedding(embedder, params)
            vectors = pad_batch_embeddings([item.embedding for item in response.data], batch, provider)
            usage = _openai_usage(response, embedder.id, provider, embedder)
            # The provider reports one batch total. Keep one slot per text without multiplying it.
            usages = [usage] + [None] * (len(vectors) - 1)
        except Exception as exc:
            error = _embedding_error(exc, embedder.id, provider)
            if error.reason in ("authentication", "rate_limit"):
                raise error from exc
            log_warning(f"Batch embedding failed, trying individual chunks: {error.safe_message}")
            vectors, usages = await aembed_texts_individually(embedder, batch)
        all_embeddings.extend(vectors)
        all_usage.extend(usages)
    return all_embeddings, all_usage
