import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.atlara import Atlara
from agno.models.utils import get_model, get_model_from_dict


def test_atlara_initialization_with_api_key():
    model = Atlara(id="DeepSeek-V4.1-Flash", api_key="test-api-key")
    assert model.id == "DeepSeek-V4.1-Flash"
    assert model.api_key == "test-api-key"
    assert model.base_url == "https://api.atlara.ai/v1"


def test_atlara_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = Atlara(id="DeepSeek-V4.1-Flash")
        client_params = None
        with pytest.raises(ModelAuthenticationError):
            client_params = model._get_client_params()
        assert client_params is None


def test_atlara_initialization_with_env_api_key():
    with patch.dict(os.environ, {"ATLARA_API_KEY": "env-api-key"}):
        model = Atlara(id="DeepSeek-V4.1-Flash")
        assert model.api_key == "env-api-key"


def test_atlara_client_params():
    model = Atlara(id="DeepSeek-V4.1-Flash", api_key="test-api-key")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "test-api-key"
    assert client_params["base_url"] == "https://api.atlara.ai/v1"


def test_atlara_default_values():
    model = Atlara(api_key="test-api-key")
    assert model.id == "DeepSeek-V4.1-Flash"
    assert model.name == "Atlara"
    assert model.provider == "Atlara"


def test_atlara_resolves_from_string_syntax():
    model = get_model("atlara:deepseek/deepseek-v4-pro")
    assert isinstance(model, Atlara)
    assert model.id == "deepseek/deepseek-v4-pro"


def test_atlara_round_trips_through_dict():
    model = Atlara(id="GLM-5.3", api_key="test-api-key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, Atlara)
    assert rebuilt.id == "GLM-5.3"
