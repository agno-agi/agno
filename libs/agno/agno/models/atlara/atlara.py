from dataclasses import dataclass, field
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class Atlara(OpenAILike):
    """
    A class for using models served by Atlara.

    Atlara serves open and frontier models through an OpenAI-compatible Chat
    Completions API at https://api.atlara.ai/v1, with streaming and tool calling.
    Use any model id from https://api.atlara.ai/v1/model-catalogue, or "auto" to
    let Atlara pick a model for each request.

    Attributes:
        id (str): The model id. Defaults to "DeepSeek-V4.1-Flash".
        name (str): The model name. Defaults to "Atlara".
        provider (str): The provider name. Defaults to "Atlara".
        api_key (Optional[str]): The API key.
        base_url (str): The base URL. Defaults to "https://api.atlara.ai/v1".
    """

    id: str = "DeepSeek-V4.1-Flash"
    name: str = "Atlara"
    provider: str = "Atlara"

    api_key: Optional[str] = field(default_factory=lambda: getenv("ATLARA_API_KEY"))
    base_url: str = "https://api.atlara.ai/v1"

    def _get_client_params(self) -> Dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("ATLARA_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="ATLARA_API_KEY not set. Please set the ATLARA_API_KEY environment variable.",
                    model_name=self.name,
                )

        return super()._get_client_params()
