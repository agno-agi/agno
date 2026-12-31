"""Unit tests for the BetterToken model class.

BetterToken is an OpenAI-compatible AI API gateway, so the class is a thin OpenAILike
subclass. These tests pin the defaults and missing-key behavior without network access.
"""

import pytest

from agno.exceptions import ModelAuthenticationError
from agno.models.bettertoken import BetterToken
from agno.models.openai.like import OpenAILike


def test_defaults():
    """Defaults match the BetterToken OpenAI-compatible endpoint."""
    model = BetterToken(api_key="test-key")
    assert isinstance(model, OpenAILike)
    assert model.id == "gpt-5.6-luna"
    assert model.name == "BetterToken"
    assert model.provider == "BetterToken"
    assert model.base_url == "https://bettertoken.ai/v1"


def test_api_key_from_env(monkeypatch):
    """The API key is read from BETTERTOKEN_API_KEY when not passed explicitly."""
    monkeypatch.setenv("BETTERTOKEN_API_KEY", "env-key")
    assert BetterToken().api_key == "env-key"


def test_client_params_include_base_url():
    """Client params carry the configured key and base URL through to the SDK."""
    params = BetterToken(api_key="test-key")._get_client_params()
    assert params["api_key"] == "test-key"
    assert params["base_url"] == "https://bettertoken.ai/v1"


def test_missing_api_key_raises(monkeypatch):
    """A missing API key raises ModelAuthenticationError rather than a client error."""
    monkeypatch.delenv("BETTERTOKEN_API_KEY", raising=False)
    with pytest.raises(ModelAuthenticationError):
        BetterToken(api_key=None)._get_client_params()
