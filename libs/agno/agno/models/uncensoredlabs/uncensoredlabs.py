from dataclasses import dataclass, field
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class UncensoredLabs(OpenAILike):
    """
    A class for interacting with UncensoredLabs, a privacy-first OpenAI-compatible API
    for standard and abliterated frontier open-weight models.

    Attributes:
        id (str): The id of the UncensoredLabs model to use. Default is "deepseek-v4.1-flash-fast".
        name (str): The name of this chat model instance. Default is "UncensoredLabs".
        provider (str): The provider of the model. Default is "UncensoredLabs".
        api_key (Optional[str]): The API key to authorize requests to UncensoredLabs.
            Defaults to the UNCENSOREDLABS_API_KEY environment variable.
        base_url (str): The base URL to which requests are sent.
            Defaults to "https://uncensoredlabs.dev/v1".
    """

    id: str = "deepseek-v4.1-flash-fast"
    name: str = "UncensoredLabs"
    provider: str = "UncensoredLabs"
    api_key: Optional[str] = field(default_factory=lambda: getenv("UNCENSOREDLABS_API_KEY"))
    base_url: str = "https://uncensoredlabs.dev/v1"

    def _get_client_params(self) -> Dict[str, Any]:
        """
        Returns client parameters for API requests, checking for UNCENSOREDLABS_API_KEY.

        Returns:
            Dict[str, Any]: A dictionary of client parameters for API requests.
        """
        if not self.api_key:
            self.api_key = getenv("UNCENSOREDLABS_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="UNCENSOREDLABS_API_KEY not set. Please set the UNCENSOREDLABS_API_KEY environment variable.",
                    model_name=self.name,
                )
        return super()._get_client_params()
