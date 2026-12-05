from __future__ import annotations

import platform
from dataclasses import dataclass, field
from os import getenv
from typing import Any

from agno import __version__ as _AGNO_VERSION
from agno.exceptions import ModelAuthenticationError
from agno.models.openai.like import OpenAILike


def _default_user_agent() -> str:
    return f"agno/{_AGNO_VERSION} Python/{platform.python_version()}"


@dataclass
class BF16(OpenAILike):
    """
    A class for interacting with bf16.ai models.

    bf16.ai serves 1M-context open-weight models (DeepSeek V4.1 Flash, GLM-5.3,
    GLM-5.3 Flash Vision, Kimi K3.1 Pro Vision) behind an OpenAI-compatible
    Chat Completions API at https://api.bf16.ai/v1 with implicit prompt caching,
    tool calling, structured JSON outputs, and Zero Data Retention. Reasoning is
    returned in `reasoning_content` and controlled with `reasoning_effort`.
    See https://bf16.ai/docs and https://api.bf16.ai/v1/models for the live
    model catalog.

    Attributes:
        id (str): The model id. Defaults to "deepseek/deepseek-v4.1-flash-uncensored".
        name (str): The model name. Defaults to "BF16".
        provider (str): The provider name. Defaults to "BF16".
        api_key (str | None): The API key. Defaults to the `BF16_API_KEY` env var.
        base_url (str): The base URL. Defaults to "https://api.bf16.ai/v1".
        user_agent (str | None): The User-Agent sent to bf16.ai. Defaults to
            `agno/<version> Python/<python-version>`, or `AGNO_USER_AGENT` when set.
    """

    id: str = "deepseek/deepseek-v4.1-flash-uncensored"
    name: str = "BF16"
    provider: str = "BF16"

    api_key: str | None = field(default_factory=lambda: getenv("BF16_API_KEY"))
    base_url: str = "https://api.bf16.ai/v1"
    user_agent: str | None = field(default_factory=lambda: getenv("AGNO_USER_AGENT") or _default_user_agent())

    def _get_client_params(self) -> dict[str, Any]:
        if not self.api_key:
            self.api_key = getenv("BF16_API_KEY")
            if not self.api_key:
                raise ModelAuthenticationError(
                    message="BF16_API_KEY not set. Please set the BF16_API_KEY environment variable.",
                    model_name=self.name,
                )

        client_params = super()._get_client_params()

        headers = dict(client_params.get("default_headers") or {})
        caller_user_agent = None
        for key in list(headers):
            if key.lower() == "user-agent":
                caller_user_agent = headers.pop(key)
                break
        headers["User-Agent"] = caller_user_agent or self.user_agent or _default_user_agent()
        client_params["default_headers"] = headers

        return client_params
