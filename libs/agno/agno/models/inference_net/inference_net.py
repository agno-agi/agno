from dataclasses import dataclass, field
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class InferenceNet(OpenAILike):
    """
    A class for interacting with models served by Inference.net.

    Inference.net exposes an OpenAI-compatible Chat Completions API at
    https://api.inference.net/v1. See https://inference.net/models/ for
    available model IDs and https://inference.net/docs/api/quickstart/ for
    API setup details.

    Attributes:
        id (str): The model id. Defaults to "deepseek-v4.1-flash-1017".
        name (str): The model name. Defaults to "InferenceNet".
        provider (str): The provider name. Defaults to "Inference.net".
        api_key (Optional[str]): The API key. Reads from INFERENCE_API_KEY when unset.
        base_url (str): The base URL. Defaults to "https://api.inference.net/v1".
    """

    id: str = "deepseek-v4.1-flash-1017"
    name: str = "InferenceNet"
    provider: str = "Inference.net"

    api_key: Optional[str] = field(default_factory=lambda: getenv("INFERENCE_API_KEY"))
    base_url: str = "https://api.inference.net/v1"

    def _get_client_params(self) -> Dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("INFERENCE_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="INFERENCE_API_KEY not set. Please set the INFERENCE_API_KEY environment variable.",
                    model_name=self.name,
                )

        return super()._get_client_params()
