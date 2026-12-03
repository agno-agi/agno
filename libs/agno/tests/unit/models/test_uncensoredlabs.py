import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.uncensoredlabs import UncensoredLabs
from agno.models.utils import get_model, get_model_from_dict


def test_uncensoredlabs_initialization_with_api_key():
    model = UncensoredLabs(id="deepseek-v4.1-flash-fast", api_key="test-api-key")
    assert model.id == "deepseek-v4.1-flash-fast"
    assert model.api_key == "test-api-key"
    assert model.base_url == "https://uncensoredlabs.dev/v1"


def test_uncensoredlabs_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = UncensoredLabs(id="deepseek-v4.1-flash-fast")
        client_params = None
        with pytest.raises(ModelAuthenticationError):
            client_params = model._get_client_params()
        assert client_params is None


def test_uncensoredlabs_initialization_with_env_api_key():
    with patch.dict(os.environ, {"UNCENSOREDLABS_API_KEY": "env-api-key"}):
        model = UncensoredLabs(id="deepseek-v4.1-flash-fast")
        assert model.api_key == "env-api-key"


def test_uncensoredlabs_client_params():
    model = UncensoredLabs(id="deepseek-v4.1-flash-fast", api_key="test-api-key")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "test-api-key"
    assert client_params["base_url"] == "https://uncensoredlabs.dev/v1"


def test_uncensoredlabs_default_values():
    model = UncensoredLabs(api_key="test-api-key")
    assert model.id == "deepseek-v4.1-flash-fast"
    assert model.name == "UncensoredLabs"
    assert model.provider == "UncensoredLabs"


def test_uncensoredlabs_resolves_from_string_syntax():
    model = get_model("uncensoredlabs:deepseek-v4.1-flash-1017-abliterated")
    assert isinstance(model, UncensoredLabs)
    assert model.id == "deepseek-v4.1-flash-1017-abliterated"


def test_uncensoredlabs_round_trips_through_dict():
    model = UncensoredLabs(id="deepseek-v4.1-flash-fast", api_key="test-api-key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, UncensoredLabs)
    assert rebuilt.id == "deepseek-v4.1-flash-fast"
