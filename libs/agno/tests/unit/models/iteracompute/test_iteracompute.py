import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.iteracompute import IteraCompute
from agno.models.utils import get_model, get_model_from_dict


def test_iteracompute_initialization_with_api_key():
    model = IteraCompute(id="deepseek/deepseek-v4.1-flash", api_key="test-api-key")
    assert model.id == "deepseek/deepseek-v4.1-flash"
    assert model.api_key == "test-api-key"
    assert model.base_url == "https://api.iteracompute.com/v1"


def test_iteracompute_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = IteraCompute(id="deepseek/deepseek-v4.1-flash")
        client_params = None
        with pytest.raises(ModelAuthenticationError):
            client_params = model._get_client_params()
        assert client_params is None


def test_iteracompute_initialization_with_env_api_key():
    with patch.dict(os.environ, {"ITERACOMPUTE_API_KEY": "env-api-key"}):
        model = IteraCompute(id="deepseek/deepseek-v4.1-flash")
        assert model.api_key == "env-api-key"


def test_iteracompute_client_params():
    model = IteraCompute(id="deepseek/deepseek-v4.1-flash", api_key="test-api-key")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "test-api-key"
    assert client_params["base_url"] == "https://api.iteracompute.com/v1"


def test_iteracompute_default_values():
    model = IteraCompute(api_key="test-api-key")
    assert model.id == "deepseek/deepseek-v4.1-flash"
    assert model.name == "IteraCompute"
    assert model.provider == "IteraCompute"
    assert model.base_url == "https://api.iteracompute.com/v1"


def test_iteracompute_omits_default_max_tokens_and_forwards_explicit():
    default_model = IteraCompute(api_key="test-api-key")
    assert "max_tokens" not in default_model.get_request_params()

    bounded_model = IteraCompute(api_key="test-api-key", max_tokens=4096)
    assert bounded_model.get_request_params()["max_tokens"] == 4096


def test_get_model_parses_iteracompute_string():
    model = get_model("iteracompute:z-ai/glm-5.3")
    assert isinstance(model, IteraCompute)
    assert model.id == "z-ai/glm-5.3"


def test_iteracompute_round_trips_through_dict():
    model = IteraCompute(id="moonshotai/kimi-k3", api_key="test-api-key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, IteraCompute)
    assert rebuilt.id == "moonshotai/kimi-k3"


def test_iteracompute_custom_base_url():
    model = IteraCompute(api_key="test-api-key", base_url="https://custom.iteracompute.example/v1")
    assert model.base_url == "https://custom.iteracompute.example/v1"
