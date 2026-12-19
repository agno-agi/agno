import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.utils import get_model, get_model_from_dict
from agno.models.vuto import Vuto


def test_vuto_initialization_with_api_key():
    model = Vuto(id="vuto-2", api_key="test-api-key")
    assert model.id == "vuto-2"
    assert model.api_key == "test-api-key"
    assert model.base_url == "https://vuto.ai/v2"


def test_vuto_initialization_without_api_key():
    with patch.dict(os.environ, {}, clear=True):
        model = Vuto(id="vuto-2")
        client_params = None
        with pytest.raises(ModelAuthenticationError):
            client_params = model._get_client_params()
        assert client_params is None


def test_vuto_initialization_with_env_api_key():
    with patch.dict(os.environ, {"VUTO_API_KEY": "env-api-key"}):
        model = Vuto(id="vuto-2")
        assert model.api_key == "env-api-key"


def test_vuto_client_params():
    model = Vuto(id="vuto-2", api_key="test-api-key")
    client_params = model._get_client_params()
    assert client_params["api_key"] == "test-api-key"
    assert client_params["base_url"] == "https://vuto.ai/v2"


def test_vuto_default_values():
    model = Vuto(api_key="test-api-key")
    assert model.id == "vuto-2"
    assert model.name == "Vuto"
    assert model.provider == "Vuto"


def test_vuto_resolves_from_string_syntax():
    model = get_model("vuto:vuto-2")
    assert isinstance(model, Vuto)
    assert model.id == "vuto-2"


def test_vuto_round_trips_through_dict():
    model = Vuto(id="vuto-2", api_key="test-api-key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, Vuto)
    assert rebuilt.id == "vuto-2"
