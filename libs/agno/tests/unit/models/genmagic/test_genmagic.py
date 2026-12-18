"""Unit tests for the GenMagic model class."""

import os
from unittest.mock import patch

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.genmagic import GenMagic
from agno.models.openai.like import OpenAILike
from agno.models.utils import get_model, get_model_from_dict


def test_genmagic_defaults():
    model = GenMagic(api_key="gm_test_key")
    assert isinstance(model, OpenAILike)
    assert model.id == "google/gemma-4-31b-it:free"
    assert model.name == "GenMagic"
    assert model.provider == "GenMagic"
    assert model.base_url == "https://genmagic.co/api/v1"


def test_genmagic_api_key_from_env():
    with patch.dict(os.environ, {"GENMAGIC_API_KEY": "gm_env_key"}):
        model = GenMagic(id="anthropic/claude-sonnet-5.5")
        assert model.api_key == "gm_env_key"


def test_genmagic_missing_api_key_raises():
    with patch.dict(os.environ, {}, clear=True):
        model = GenMagic(id="google/gemma-4-31b-it:free")
        with pytest.raises(ModelAuthenticationError):
            model._get_client_params()


def test_genmagic_client_params():
    params = GenMagic(id="openai/gpt-6.3-astra", api_key="gm_test_key")._get_client_params()
    assert params["api_key"] == "gm_test_key"
    assert params["base_url"] == "https://genmagic.co/api/v1"


def test_get_model_parses_genmagic_string():
    model = get_model("genmagic:google/gemma-4-31b-it:free")
    assert isinstance(model, GenMagic)
    assert model.id == "google/gemma-4-31b-it:free"


def test_genmagic_round_trips_through_dict():
    model = GenMagic(id="google/gemma-4-31b-it:free", api_key="gm_test_key")
    rebuilt = get_model_from_dict(model.to_dict())
    assert isinstance(rebuilt, GenMagic)
    assert rebuilt.id == "google/gemma-4-31b-it:free"
