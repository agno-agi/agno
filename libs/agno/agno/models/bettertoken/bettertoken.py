from __future__ import annotations

from dataclasses import dataclass, field
from os import getenv
from typing import Any

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class BetterToken(OpenAILike):
    """
    A class for interacting with models through BetterToken, a paid OpenAI-compatible AI API gateway.

    Attributes:
        id (str): The model id. Defaults to "gpt-5.6-luna".
        name (str): The model name. Defaults to "BetterToken".
        provider (str): The provider name. Defaults to "BetterToken".
        api_key (str | None): The API key.
        base_url (str): The base URL. Defaults to "https://bettertoken.ai/v1".
    """

    id: str = "gpt-5.6-luna"
    name: str = "BetterToken"
    provider: str = "BetterToken"

    api_key: str | None = field(default_factory=lambda: getenv("BETTERTOKEN_API_KEY"))
    base_url: str = "https://bettertoken.ai/v1"

    def _get_client_params(self) -> dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("BETTERTOKEN_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="BETTERTOKEN_API_KEY not set. Please set the BETTERTOKEN_API_KEY environment variable.",
                    model_name=self.name,
                )

        return super()._get_client_params()
