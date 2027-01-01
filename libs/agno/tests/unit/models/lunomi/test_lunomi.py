import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.lunomi import Lunomi
from agno.models.utils import get_model, get_model_from_dict


def test_lunomi_initialization_with_api_key():
    model = Lunomi(id="deepseek-v4.1-flash-uncensored", api_key="test-api-key")
    assert model.id == "deepseek-v4.1-flash-uncensored"
    assert model.api_key == "test-api-key"
    assert model.base_url == "https://api.lunomi.io/v1"


def test_lunomi_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = Lunomi(id="deepseek-v4.1-flash-uncensored")
        client_params = None
        with pytest.raises(ModelAuthenticationError):
            client_params = model._get_client_params()
        assert client_params is None


def test_lunomi_initialization_with_env_api_key():
    with patch.dict(os.environ, {"LUNOMI_API_KEY": "env-api-key"}):
        model = Lunomi(id="deepseek-v4.1-flash-uncensored")
        assert model.api_key == "env-api-key"


def test_lunomi_client_params():
    model = Lunomi(id="deepseek-v4.1-flash-uncensored", api_key="test-api-key")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "test-api-key"
    assert client_params["base_url"] == "https://api.lunomi.io/v1"


def test_lunomi_default_values():
    model = Lunomi(api_key="test-api-key")
    assert model.id == "deepseek-v4.1-flash-uncensored"
    assert model.name == "Lunomi"
    assert model.provider == "Lunomi"


def test_lunomi_passes_reasoning_effort():
    model = Lunomi(api_key="test-api-key", reasoning_effort="high")
    request_params = model.get_request_params()
    assert request_params["reasoning_effort"] == "high"


def test_get_model_parses_lunomi_string():
    model = get_model("lunomi:qwen4-35b-a3b-uncensored")
    assert isinstance(model, Lunomi)
    assert model.id == "qwen4-35b-a3b-uncensored"


def test_lunomi_round_trips_through_dict():
    model = Lunomi(id="deepseek-v4.1-flash-uncensored", api_key="test-api-key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, Lunomi)
    assert rebuilt.id == "deepseek-v4.1-flash-uncensored"


def test_lunomi_accepts_base_url_override():
    model = Lunomi(api_key="test-api-key", base_url="https://proxy.example.com/v1")
    assert model.base_url == "https://proxy.example.com/v1"
