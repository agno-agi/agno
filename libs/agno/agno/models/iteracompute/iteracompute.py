from dataclasses import dataclass, field
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class IteraCompute(OpenAILike):
    """
    A class for interacting with IteraCompute models.

    IteraCompute provides an OpenAI-compatible AI gateway across frontier
    models. See https://iteracompute.com/docs.html for documentation and
    https://iteracompute.com/models/ for available model IDs.

    Attributes:
        id (str): The model id. Defaults to "deepseek/deepseek-v4.1-flash".
        name (str): The model name. Defaults to "IteraCompute".
        provider (str): The provider name. Defaults to "IteraCompute".
        api_key (Optional[str]): The API key.
        base_url (str): The base URL. Defaults to "https://api.iteracompute.com/v1".
    """

    id: str = "deepseek/deepseek-v4.1-flash"
    name: str = "IteraCompute"
    provider: str = "IteraCompute"

    api_key: Optional[str] = field(default_factory=lambda: getenv("ITERACOMPUTE_API_KEY"))
    base_url: str = "https://api.iteracompute.com/v1"

    def _get_client_params(self) -> Dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("ITERACOMPUTE_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="ITERACOMPUTE_API_KEY not set. Please set the ITERACOMPUTE_API_KEY environment variable.",
                    model_name=self.name,
                )

        return super()._get_client_params()
