from dataclasses import dataclass, field
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class Vuto(OpenAILike):
    """
    A class for interacting with the Vuto 2 API, an OpenAI-compatible endpoint
    with 524k context, prompt caching, vision, and tool calling.

    Attributes:
        id (str): The id of the Vuto model to use. Default is "vuto-2".
        name (str): The name of this chat model instance. Default is "Vuto".
        provider (str): The provider of the model. Default is "Vuto".
        api_key (str): The api key to authorize requests to Vuto.
        base_url (str): The base url to which requests are sent. Defaults to "https://vuto.ai/v2".
    """

    id: str = "vuto-2"
    name: str = "Vuto"
    provider: str = "Vuto"
    api_key: Optional[str] = field(default_factory=lambda: getenv("VUTO_API_KEY"))
    base_url: str = "https://vuto.ai/v2"

    def _get_client_params(self) -> Dict[str, Any]:
        """
        Returns client parameters for API requests, checking for VUTO_API_KEY.

        Returns:
            Dict[str, Any]: A dictionary of client parameters for API requests.
        """
        if not self.api_key:
            self.api_key = getenv("VUTO_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="VUTO_API_KEY not set. Please set the VUTO_API_KEY environment variable.",
                    model_name=self.name,
                )
        return super()._get_client_params()
