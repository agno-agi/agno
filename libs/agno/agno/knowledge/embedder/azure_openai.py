from dataclasses import dataclass
from os import getenv
from typing import Any, Dict, List, Optional, Tuple

from typing_extensions import Literal

from agno.knowledge.embedder._usage import _openai_usage
from agno.knowledge.embedder.base import (
    Embedder,
    first_embedding,
    raise_embedding_error,
)
from agno.knowledge.embedder.openai import _acreate_embedding, _aembed_batches

try:
    from openai import AsyncAzureOpenAI as AsyncAzureOpenAIClient
    from openai import AzureOpenAI as AzureOpenAIClient
    from openai.types.create_embedding_response import CreateEmbeddingResponse
except ImportError:
    raise ImportError("`openai` not installed")


@dataclass
class AzureOpenAIEmbedder(Embedder):
    id: str = "text-embedding-3-small"  # This has to match the model that you deployed at the provided URL
    dimensions: Optional[int] = None
    encoding_format: Literal["float", "base64"] = "float"
    user: Optional[str] = None
    api_key: Optional[str] = getenv("AZURE_EMBEDDER_OPENAI_API_KEY")
    api_version: str = getenv("AZURE_EMBEDDER_OPENAI_API_VERSION", "2024-10-21")
    azure_endpoint: Optional[str] = getenv("AZURE_EMBEDDER_OPENAI_ENDPOINT")
    azure_deployment: Optional[str] = getenv("AZURE_EMBEDDER_DEPLOYMENT")
    base_url: Optional[str] = None
    azure_ad_token: Optional[str] = None
    azure_ad_token_provider: Optional[Any] = None
    organization: Optional[str] = None
    request_params: Optional[Dict[str, Any]] = None
    client_params: Optional[Dict[str, Any]] = None
    _client_fields = ("openai_client", "async_client")
    openai_client: Optional[AzureOpenAIClient] = None
    async_client: Optional[AsyncAzureOpenAIClient] = None

    def __post_init__(self):
        if self.dimensions is None and self.id.startswith("text-embedding-3"):
            self.dimensions = 1536

    @property
    def client(self) -> AzureOpenAIClient:
        if self.openai_client:
            return self.openai_client

        _client_params: Dict[str, Any] = {}
        if self.api_key:
            _client_params["api_key"] = self.api_key
        if self.api_version:
            _client_params["api_version"] = self.api_version
        if self.organization:
            _client_params["organization"] = self.organization
        if self.azure_endpoint:
            _client_params["azure_endpoint"] = self.azure_endpoint
        if self.azure_deployment:
            _client_params["azure_deployment"] = self.azure_deployment
        if self.base_url:
            _client_params["base_url"] = self.base_url
        if self.azure_ad_token:
            _client_params["azure_ad_token"] = self.azure_ad_token
        if self.azure_ad_token_provider:
            _client_params["azure_ad_token_provider"] = self.azure_ad_token_provider

        if self.client_params:
            _client_params.update(self.client_params)

        return AzureOpenAIClient(**_client_params)

    @property
    def aclient(self) -> AsyncAzureOpenAIClient:
        if self.async_client:
            return self.async_client

        _client_params: Dict[str, Any] = {}
        if self.api_key:
            _client_params["api_key"] = self.api_key
        if self.api_version:
            _client_params["api_version"] = self.api_version
        if self.organization:
            _client_params["organization"] = self.organization
        if self.azure_endpoint:
            _client_params["azure_endpoint"] = self.azure_endpoint
        if self.azure_deployment:
            _client_params["azure_deployment"] = self.azure_deployment
        if self.base_url:
            _client_params["base_url"] = self.base_url
        if self.azure_ad_token:
            _client_params["azure_ad_token"] = self.azure_ad_token
        if self.azure_ad_token_provider:
            _client_params["azure_ad_token_provider"] = self.azure_ad_token_provider

        if self.client_params:
            _client_params.update(self.client_params)

        self.async_client = AsyncAzureOpenAIClient(**_client_params)
        self._default_async_client = self.async_client
        return self.async_client

    def _response(self, text: str) -> CreateEmbeddingResponse:
        _request_params: Dict[str, Any] = {
            "input": [text],
            "model": self.id,
            "encoding_format": self.encoding_format,
        }
        if self.user is not None:
            _request_params["user"] = self.user
        if self.dimensions is not None:
            _request_params["dimensions"] = self.dimensions
        if self.request_params:
            _request_params.update(self.request_params)

        return self.client.embeddings.create(**_request_params)

    def get_embedding(self, text: str) -> List[float]:
        try:
            response: CreateEmbeddingResponse = self._response(text=text)
            _openai_usage(response, self.id, "AzureOpenAI")
            entry = first_embedding(response.data, "AzureOpenAI")
            return entry.embedding if entry else []
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="AzureOpenAI")

    def get_embedding_and_usage(self, text: str) -> Tuple[List[float], Optional[Dict]]:
        try:
            response: CreateEmbeddingResponse = self._response(text=text)

            usage = _openai_usage(response, self.id, "AzureOpenAI")
            entry = first_embedding(response.data, "AzureOpenAI")
            embedding = entry.embedding if entry else []
            return embedding, usage
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="AzureOpenAI")

    async def _aresponse(self, text: str) -> CreateEmbeddingResponse:
        """Async version of _response method."""
        _request_params: Dict[str, Any] = {
            "input": [text],
            "model": self.id,
            "encoding_format": self.encoding_format,
        }
        if self.user is not None:
            _request_params["user"] = self.user
        if self.dimensions is not None:
            _request_params["dimensions"] = self.dimensions
        if self.request_params:
            _request_params.update(self.request_params)

        return await _acreate_embedding(self, _request_params)

    async def async_get_embedding(self, text: str) -> List[float]:
        """Async version of get_embedding using the native Azure OpenAI async client."""
        try:
            response: CreateEmbeddingResponse = await self._aresponse(text=text)
            _openai_usage(response, self.id, "AzureOpenAI")
            entry = first_embedding(response.data, "AzureOpenAI")
            return entry.embedding if entry else []
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="AzureOpenAI")

    async def async_get_embedding_and_usage(self, text: str) -> Tuple[List[float], Optional[Dict]]:
        """Async version of get_embedding_and_usage using the native Azure OpenAI async client."""
        try:
            response: CreateEmbeddingResponse = await self._aresponse(text=text)

            usage = _openai_usage(response, self.id, "AzureOpenAI")
            entry = first_embedding(response.data, "AzureOpenAI")
            embedding = entry.embedding if entry else []
            return embedding, usage
        except Exception as e:
            raise_embedding_error(e, model_id=self.id, provider="AzureOpenAI")

    async def async_get_embeddings_batch_and_usage(
        self, texts: List[str]
    ) -> Tuple[List[List[float]], List[Optional[Dict]]]:
        return await _aembed_batches(self, texts, "AzureOpenAI", self.dimensions)
