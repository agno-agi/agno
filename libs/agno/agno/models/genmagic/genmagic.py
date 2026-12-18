from __future__ import annotations

from dataclasses import dataclass, field
from os import getenv
from typing import Any

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class GenMagic(OpenAILike):
    """
    A class for using models hosted on GenMagic, an OpenAI-compatible multimodal gateway.

    Attributes:
        id (str): The model id. Defaults to "google/gemma-4-31b-it:free".
        name (str): The model name. Defaults to "GenMagic".
        provider (str): The provider name. Defaults to "GenMagic".
        api_key (str | None): The API key. Reads GENMAGIC_API_KEY from the environment if not passed.
        base_url (str): The base URL. Defaults to "https://genmagic.co/api/v1".
    """

    id: str = "google/gemma-4-31b-it:free"
    name: str = "GenMagic"
    provider: str = "GenMagic"

    api_key: str | None = field(default_factory=lambda: getenv("GENMAGIC_API_KEY"))
    base_url: str = "https://genmagic.co/api/v1"

    def _get_client_params(self) -> dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("GENMAGIC_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="GENMAGIC_API_KEY not set. Please set the GENMAGIC_API_KEY environment variable.",
                    model_name=self.name,
                )

        return super()._get_client_params()
