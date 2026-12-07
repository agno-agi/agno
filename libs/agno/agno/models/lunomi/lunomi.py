from dataclasses import dataclass, field
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class Lunomi(OpenAILike):
    """
    A class for interacting with Lunomi models.

    Lunomi exposes an OpenAI-compatible Chat Completions API at
    https://api.lunomi.io/v1 with 1M-context uncensored models, automatic
    per-account prefix caching, and Zero Data Retention. Reasoning is returned
    in `reasoning_content` and controlled with `reasoning_effort`.
    See https://lunomi.io/docs for available model IDs and parameters.

    Attributes:
        id (str): The model id. Defaults to "deepseek-v4.1-flash-uncensored".
        name (str): The model name. Defaults to "Lunomi".
        provider (str): The provider name. Defaults to "Lunomi".
        api_key (Optional[str]): The API key.
        base_url (str): The base URL. Defaults to "https://api.lunomi.io/v1".
    """

    id: str = "deepseek-v4.1-flash-uncensored"
    name: str = "Lunomi"
    provider: str = "Lunomi"

    api_key: Optional[str] = field(default_factory=lambda: getenv("LUNOMI_API_KEY"))
    base_url: str = "https://api.lunomi.io/v1"

    def _get_client_params(self) -> Dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("LUNOMI_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="LUNOMI_API_KEY not set. Please set the LUNOMI_API_KEY environment variable.",
                    model_name=self.name,
                )

        return super()._get_client_params()
