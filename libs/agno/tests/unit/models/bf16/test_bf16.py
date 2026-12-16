import os
import platform
from unittest.mock import patch

import pytest

from agno import __version__
from agno.exceptions import ModelAuthenticationError
from agno.models.bf16 import BF16
from agno.models.openai.like import OpenAILike
from agno.models.utils import get_model, get_model_from_dict


def test_bf16_initialization_with_api_key():
    model = BF16(id="deepseek/deepseek-v4.1-flash-uncensored", api_key="test-api-key")
    assert model.id == "deepseek/deepseek-v4.1-flash-uncensored"
    assert model.api_key == "test-api-key"
    assert model.base_url == "https://api.bf16.ai/v1"


def test_bf16_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = BF16(id="deepseek/deepseek-v4.1-flash-uncensored")
        client_params = None
        with pytest.raises(ModelAuthenticationError):
            client_params = model._get_client_params()
        assert client_params is None


def test_bf16_initialization_with_env_api_key():
    with patch.dict(os.environ, {"BF16_API_KEY": "env-api-key"}):
        model = BF16(id="deepseek/deepseek-v4.1-flash-uncensored")
        assert model.api_key == "env-api-key"


def test_bf16_client_params():
    model = BF16(id="deepseek/deepseek-v4.1-flash-uncensored", api_key="test-api-key")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "test-api-key"
    assert client_params["base_url"] == "https://api.bf16.ai/v1"


def test_bf16_default_values():
    model = BF16(api_key="test-api-key")
    assert model.id == "deepseek/deepseek-v4.1-flash-uncensored"
    assert model.name == "BF16"
    assert model.provider == "BF16"


def test_bf16_passes_reasoning_effort():
    model = BF16(api_key="test-api-key", reasoning_effort="high")
    request_params = model.get_request_params()
    assert request_params["reasoning_effort"] == "high"


def test_bf16_default_user_agent():
    model = BF16(api_key="test-api-key")
    headers = model._get_client_params()["default_headers"]
    assert headers["User-Agent"] == f"agno/{__version__} Python/{platform.python_version()}"


def test_bf16_user_agent_field_overrides_default():
    model = BF16(api_key="test-api-key", user_agent="my-app/1.0")
    headers = model._get_client_params()["default_headers"]
    assert headers["User-Agent"] == "my-app/1.0"


def test_bf16_agno_user_agent_env_var():
    with patch.dict(os.environ, {"AGNO_USER_AGENT": "env-app/2.0"}):
        model = BF16(api_key="test-api-key")
        headers = model._get_client_params()["default_headers"]
        assert headers["User-Agent"] == "env-app/2.0"


def test_bf16_default_headers_user_agent_wins():
    model = BF16(api_key="test-api-key", default_headers={"User-Agent": "caller/1.0"})
    headers = model._get_client_params()["default_headers"]
    assert headers["User-Agent"] == "caller/1.0"


def test_bf16_lowercase_user_agent_wins():
    model = BF16(api_key="test-api-key", default_headers={"user-agent": "caller/1.0"})
    headers = model._get_client_params()["default_headers"]
    user_agent_keys = [key for key in headers if key.lower() == "user-agent"]
    assert len(user_agent_keys) == 1
    assert headers[user_agent_keys[0]] == "caller/1.0"


def test_bf16_client_params_user_agent_wins():
    model = BF16(
        api_key="test-api-key",
        client_params={"default_headers": {"user-agent": "client/1.0"}},
    )
    headers = model._get_client_params()["default_headers"]
    user_agent_keys = [key for key in headers if key.lower() == "user-agent"]
    assert len(user_agent_keys) == 1
    assert headers[user_agent_keys[0]] == "client/1.0"


def test_bf16_default_headers_are_preserved():
    model = BF16(api_key="test-api-key", default_headers={"X-Custom": "yes"})
    headers = model._get_client_params()["default_headers"]
    assert headers["X-Custom"] == "yes"
    assert headers["User-Agent"].startswith("agno/")


def test_bf16_user_agent_reaches_the_openai_client():
    model = BF16(api_key="test-api-key")
    client = model.get_client()
    assert client.default_headers["User-Agent"].startswith("agno/")


def test_openai_like_does_not_get_the_bf16_user_agent():
    model = OpenAILike(id="test-model", api_key="test-key")
    headers = model._get_client_params().get("default_headers") or {}
    assert not any(key.lower() == "user-agent" for key in headers)


def test_get_model_parses_bf16_string():
    model = get_model("bf16:moonshotai/kimi-k3.1-pro-uncensored")
    assert isinstance(model, BF16)
    assert model.id == "moonshotai/kimi-k3.1-pro-uncensored"


def test_bf16_round_trips_through_dict():
    model = BF16(id="zai-org/glm-5.3-uncensored", api_key="test-api-key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, BF16)
    assert rebuilt.id == "zai-org/glm-5.3-uncensored"


def test_bf16_accepts_base_url_override():
    model = BF16(api_key="test-api-key", base_url="https://custom.bf16.example/v1")
    assert model.base_url == "https://custom.bf16.example/v1"
