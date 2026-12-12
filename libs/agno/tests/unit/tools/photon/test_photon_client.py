"""PhotonClient: configuration, and the credential and API version on every SDK request."""

import json

import pytest

pytest.importorskip("photon_api", reason="photonhq-api not installed")


from agno.tools.photon import PhotonClient, PhotonTools, TokenProvider
from tests.unit.tools.photon.http_mock import MockRouter
from tests.unit.tools.photon.support import (
    API_KEY,
    API_VERSION,
    HUMAN,
    PROJECT,
    ClientFactory,
    api_url,
    message_json,
    user_json,
)


@pytest.mark.parametrize(
    "environment,arguments,error",
    [
        ({"PHOTON_API_KEY": API_KEY}, {}, "PHOTON_PROJECT_ID"),
        ({"PHOTON_PROJECT_ID": PROJECT}, {}, "PHOTON_API_KEY"),
        ({}, {"project_id": PROJECT, "auth": API_KEY, "timeout_seconds": 0}, "timeout_seconds"),
    ],
)
def test_invalid_configuration_fails_at_construction(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str], arguments: dict[str, object], error: str
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=error):
        PhotonClient(**arguments)  # type: ignore[arg-type]


def test_environment_configures_project_credential_url_and_sender(
    monkeypatch: pytest.MonkeyPatch, photon: MockRouter
) -> None:
    monkeypatch.setenv("PHOTON_PROJECT_ID", PROJECT)
    monkeypatch.setenv("PHOTON_API_KEY", "pho_sk_env")
    monkeypatch.setenv("PHOTON_API_URL", "https://env.photon.test/")
    monkeypatch.setenv("PHOTON_AGENT_USER_ID", "pho_usr_fixed")
    send = photon.post(api_url("/messages", "https://env.photon.test")).respond(202, json=message_json())

    tools = PhotonTools()
    try:
        assert "error" not in json.loads(tools.send_message("pho_spc_1", text="hi"))
    finally:
        tools.client.close()

    request = send.calls.last.request
    assert request.headers["authorization"] == "Bearer pho_sk_env"
    assert json.loads(request.content)["senderId"] == "pho_usr_fixed"


def _provider(kind: str) -> TokenProvider | str:
    """A key, or a token provider that returns a new token on every call."""
    if kind == "key":
        return API_KEY
    calls = 0

    def sync_provider() -> str:
        nonlocal calls
        calls += 1
        return f"token-{calls}"

    async def async_provider() -> str:
        return sync_provider()

    return async_provider if kind == "async provider" else sync_provider


@pytest.mark.parametrize(
    "driver,auth,bearers",
    [
        ("sync", "provider", ["token-1", "token-2"]),
        ("async", "key", [API_KEY, API_KEY]),
        ("async", "provider", ["token-1", "token-2"]),
        ("async", "async provider", ["token-1", "token-2"]),
    ],
)
async def test_each_request_asks_auth_for_its_bearer(
    make_client: ClientFactory, photon: MockRouter, driver: str, auth: str, bearers: list[str]
) -> None:
    route = photon.get(api_url(f"/users/{HUMAN}")).respond(json=user_json(HUMAN))
    tools = PhotonTools(make_client(auth=_provider(auth)), include_tools=["get_user"])

    for _ in bearers:
        result = tools.get_user(HUMAN) if driver == "sync" else await tools.aget_user(HUMAN)
        assert "error" not in json.loads(result)

    assert [call.request.headers["authorization"] for call in route.calls] == [f"Bearer {b}" for b in bearers]
    assert {call.request.headers["photon-version"] for call in route.calls} == {API_VERSION}


def test_async_token_provider_in_sync_tools_is_an_error_result(make_client: ClientFactory, photon: MockRouter) -> None:
    route = photon.get(api_url(f"/users/{HUMAN}")).respond(json=user_json(HUMAN))
    tools = PhotonTools(make_client(auth=_provider("async provider")), include_tools=["get_user"])

    error = json.loads(tools.get_user(HUMAN))["error"]

    assert error["code"] == "CLIENT_ERROR" and "async" in error["message"]
    assert not route.called
