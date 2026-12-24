import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple, Union

from typing_extensions import Literal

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


def _configured_clients(
    embedder: Union["OpenAIEmbedder", "AzureOpenAIEmbedder"],
) -> Tuple[Optional[OpenAIClient], Optional[AsyncOpenAI]]:
    """Return only caller-supplied clients, ignoring clients cached by earlier requests."""
    sync_client, async_client = embedder.openai_client, embedder.async_client
    return (
        sync_client if sync_client is not getattr(embedder, "_default_client", None) else None,
        async_client if async_client is not getattr(embedder, "_default_async_client", None) else None,
    )


async def _acreate_embedding(
    embedder: Union["OpenAIEmbedder", "AzureOpenAIEmbedder"], params: Dict[str, Any]
) -> CreateEmbeddingResponse:
    # A supplied gateway can carry its own credentials, URL and transport.
    sync_client, async_client = _configured_clients(embedder)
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
    openai_client: Optional[OpenAIClient] = None
    async_client: Optional[AsyncOpenAI] = None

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
            entry = first_embedding(response.data, "OpenAI")
            return entry.embedding if entry else []
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="OpenAI")

    def get_embedding_and_usage(self, text: str) -> Tuple[List[float], Optional[Dict]]:
        try:
            response: CreateEmbeddingResponse = self.response(text=text)

            entry = first_embedding(response.data, "OpenAI")
            embedding = entry.embedding if entry else []
            usage = response.usage
            if usage:
                return embedding, usage.model_dump()
            return embedding, None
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
            entry = first_embedding(response.data, "OpenAI")
            embedding = entry.embedding if entry else []
            usage = response.usage
            return embedding, usage.model_dump() if usage else None
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="OpenAI")

    async def async_get_embeddings_batch_and_usage(
        self, texts: List[str]
    ) -> Tuple[List[List[float]], List[Optional[Dict]]]:
        """
        Get embeddings and usage for multiple texts in batches (async version).

        Args:
            texts: List of text strings to embed

        Returns:
            Tuple of (List of embedding vectors, List of usage dictionaries)
        """
        all_embeddings = []
        all_usage = []
        log_debug(f"Getting embeddings and usage for {len(texts)} texts in batches of {self.batch_size} (async)")

        for i in range(0, len(texts), self.batch_size):
            batch_texts = texts[i : i + self.batch_size]

            req: Dict[str, Any] = {
                "input": batch_texts,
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
                batch_embeddings = pad_batch_embeddings(
                    [data.embedding for data in response.data], batch_texts, "OpenAI"
                )
                all_embeddings.extend(batch_embeddings)

                # For each embedding in the batch, add the same usage information
                usage_dict = response.usage.model_dump() if response.usage else None
                all_usage.extend([usage_dict] * len(batch_embeddings))
            except Exception as e:
                # A provider-wide failure cannot be fixed by sending each chunk separately.
                error = _embedding_error(e, self.id, "OpenAI")
                if error.reason in ("authentication", "rate_limit"):
                    raise error from e
                log_warning(f"Batch embedding failed, trying individual chunks: {error.safe_message}")
                batch_embeddings, batch_usage = await aembed_texts_individually(self, batch_texts)
                all_embeddings.extend(batch_embeddings)
                all_usage.extend(batch_usage)

        return all_embeddings, all_usage
