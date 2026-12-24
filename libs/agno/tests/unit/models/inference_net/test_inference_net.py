import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.inference_net import InferenceNet
from agno.models.utils import get_model, get_model_from_dict


def test_inference_net_initialization_with_api_key():
    model = InferenceNet(id="deepseek-v4.1-flash-1017", api_key="test-api-key")
    assert model.id == "deepseek-v4.1-flash-1017"
    assert model.api_key == "test-api-key"
    assert model.base_url == "https://api.inference.net/v1"


def test_inference_net_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = InferenceNet(id="deepseek-v4.1-flash-1017")
        with pytest.raises(ModelAuthenticationError):
            model._get_client_params()


def test_inference_net_initialization_with_env_api_key():
    with patch.dict(os.environ, {"INFERENCE_API_KEY": "env-api-key"}):
        model = InferenceNet(id="deepseek-v4.1-flash-1017")
        assert model.api_key == "env-api-key"


def test_inference_net_client_params():
    model = InferenceNet(id="glm-5.3", api_key="test-api-key")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "test-api-key"
    assert client_params["base_url"] == "https://api.inference.net/v1"


def test_inference_net_default_values():
    model = InferenceNet(api_key="test-api-key")
    assert model.id == "deepseek-v4.1-flash-1017"
    assert model.name == "InferenceNet"
    assert model.provider == "Inference.net"


def test_inference_net_passes_reasoning_effort():
    model = InferenceNet(id="deepseek-v4.1-flash-1017", api_key="test-api-key", reasoning_effort="high")
    request_params = model.get_request_params()
    assert request_params["reasoning_effort"] == "high"


def test_get_model_parses_inference_net_string():
    model = get_model("inference-net:moonshotai/kimi-k3.1-pro")
    assert isinstance(model, InferenceNet)
    assert model.id == "moonshotai/kimi-k3.1-pro"


def test_inference_net_round_trips_through_dict():
    model = InferenceNet(id="inference-net/schematron-v2-turbo", api_key="test-api-key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, InferenceNet)
    assert rebuilt.id == "inference-net/schematron-v2-turbo"


def test_inference_net_accepts_base_url_override():
    model = InferenceNet(api_key="test-api-key", base_url="https://custom.inference.net/v1")
    assert model.base_url == "https://custom.inference.net/v1"
