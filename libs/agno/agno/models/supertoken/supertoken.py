from dataclasses import dataclass
from os import getenv
from typing import Any, Dict, Optional

from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


@dataclass
class SuperToken(OpenAILike):
    """
    A class for using models hosted on SUPERTOKEN.

    SUPERTOKEN (https://supertoken.id) sells prepaid AI API credits behind one
    OpenAI-compatible key: one-time payment, no subscription and no
    auto-billing. It is not a crypto/NFT product.

    Attributes:
        id (str): The model id. Defaults to "st/GLM-5.3-Flash".
        name (str): The model name. Defaults to "SuperToken".
        provider (str): The provider name. Defaults to "SuperToken".
        api_key (Optional[str]): The API key. Falls back to the
            SUPERTOKEN_API_KEY environment variable.
        base_url (str): The base URL. Defaults to "https://api.supertoken.id/v1".
    """

    id: str = "st/GLM-5.3-Flash"
    name: str = "SuperToken"
    provider: str = "SuperToken"
    api_key: Optional[str] = None
    base_url: str = "https://api.supertoken.id/v1"

    def _get_client_params(self) -> Dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("SUPERTOKEN_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="SUPERTOKEN_API_KEY not set. Please set the SUPERTOKEN_API_KEY environment variable.",
                    model_name=self.name,
                )
        return super()._get_client_params()
