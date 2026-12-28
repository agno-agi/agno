import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.spicyapi import SpicyAPI
from agno.models.utils import get_model, get_model_from_dict


def test_spicyapi_initialization_with_api_key():
    model = SpicyAPI(id="deepseek/v4.1-flash/chat", api_key="sk-spicy-test")
    assert model.id == "deepseek/v4.1-flash/chat"
    assert model.api_key == "sk-spicy-test"
    assert model.base_url == "https://api.spicyapi.ai/v1"


def test_spicyapi_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = SpicyAPI(id="deepseek/v4.1-flash/chat")
        client_params = None
        with pytest.raises(ModelAuthenticationError):
            client_params = model._get_client_params()
        assert client_params is None


def test_spicyapi_initialization_with_env_api_key():
    with patch.dict(os.environ, {"SPICY_API_KEY": "sk-spicy-env"}):
        model = SpicyAPI(id="deepseek/v4.1-flash/chat")
        assert model.api_key == "sk-spicy-env"


def test_spicyapi_client_params():
    model = SpicyAPI(id="deepseek/v4.1-flash/chat", api_key="sk-spicy-test")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "sk-spicy-test"
    assert client_params["base_url"] == "https://api.spicyapi.ai/v1"


def test_spicyapi_default_values():
    model = SpicyAPI(api_key="sk-spicy-test")
    assert model.id == "deepseek/v4.1-flash/chat"
    assert model.name == "SpicyAPI"
    assert model.provider == "SpicyAPI"


def test_spicyapi_passes_reasoning_effort():
    model = SpicyAPI(api_key="sk-spicy-test", reasoning_effort="high")
    request_params = model.get_request_params()
    assert request_params["reasoning_effort"] == "high"


def test_spicyapi_resolves_from_string_syntax():
    model = get_model("spicyapi:openai/gpt-5.4/chat")
    assert isinstance(model, SpicyAPI)
    assert model.id == "openai/gpt-5.4/chat"


def test_spicyapi_round_trips_through_dict():
    model = SpicyAPI(id="deepseek/v4.1-flash/chat", api_key="sk-spicy-test")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, SpicyAPI)
    assert rebuilt.id == "deepseek/v4.1-flash/chat"
