from dataclasses import dataclass, field
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class SpicyAPI(OpenAILike):
    """
    Model provider for SpicyAPI's OpenAI-compatible Chat Completions endpoint.

    SpicyAPI exposes 200+ hosted models behind one pay-as-you-go API at
    https://api.spicyapi.ai/v1. Chat model IDs use the `publisher/model/chat`
    form from the live catalog (https://spicyapi.ai/models).

    Attributes:
        id (str): The model id. Defaults to "deepseek/v4.1-flash/chat".
        name (str): The model name. Defaults to "SpicyAPI".
        provider (str): The provider name. Defaults to "SpicyAPI".
        api_key (Optional[str]): The API key. Reads SPICY_API_KEY when omitted.
        base_url (str): The base URL. Defaults to "https://api.spicyapi.ai/v1".
    """

    id: str = "deepseek/v4.1-flash/chat"
    name: str = "SpicyAPI"
    provider: str = "SpicyAPI"

    api_key: Optional[str] = field(default_factory=lambda: getenv("SPICY_API_KEY"))
    base_url: str = "https://api.spicyapi.ai/v1"

    def _get_client_params(self) -> Dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("SPICY_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="SPICY_API_KEY not set. Please set the SPICY_API_KEY environment variable.",
                    model_name=self.name,
                )

        return super()._get_client_params()
