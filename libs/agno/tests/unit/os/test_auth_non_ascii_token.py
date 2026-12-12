"""A bearer token with non-ASCII characters must be rejected as unauthorized, not crash."""

import asyncio
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from agno.os import auth
from agno.os.settings import AgnoAPISettings

NON_ASCII_TOKEN = "töken-☃"


class _Headers:
    def __init__(self, value: str):
        self._value = value

    def getlist(self, name: str):
        return [self._value] if name == "authorization" else []


def _request(token: str, internal_token=None, scheduler_token=None, scheduler_account=None):
    return SimpleNamespace(
        headers=_Headers(f"Bearer {token}"),
        state=SimpleNamespace(_agno_scheduler_account=scheduler_account),
        app=SimpleNamespace(
            state=SimpleNamespace(internal_service_token=internal_token, scheduler_token=scheduler_token)
        ),
    )


def test_internal_token_non_ascii_is_rejected():
    request = _request(NON_ASCII_TOKEN, internal_token="expected-token")
    assert auth.verify_internal_service_request(request) is False


def test_internal_token_non_ascii_match_is_accepted():
    request = _request(NON_ASCII_TOKEN, internal_token=NON_ASCII_TOKEN)
    assert auth.verify_internal_service_request(request) is True


def test_scheduler_token_non_ascii_is_rejected():
    request = _request(NON_ASCII_TOKEN, scheduler_token="expected-token", scheduler_account=object())
    assert auth.verify_internal_service_request(request) is False


def test_public_workflow_non_ascii_security_key_token_returns_401():
    request = _request(NON_ASCII_TOKEN)
    settings = AgnoAPISettings(os_security_key="expected-key")
    with patch.object(auth, "get_effective_auth_mode", return_value="security_key"):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(auth.require_verified_public_workflow(request, settings, "wf"))
    assert exc.value.status_code == 401
