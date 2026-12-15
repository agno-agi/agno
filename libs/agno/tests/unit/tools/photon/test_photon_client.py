"""PhotonClient: configuration, and the credential and API date on every SDK request."""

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

CONFIGURED = {"project_id": PROJECT, "auth": API_KEY}


@pytest.mark.parametrize(
    "environment,arguments,error",
    [
        ({"PHOTON_API_KEY": API_KEY, "PHOTON_API_VERSION": API_VERSION}, {}, "PHOTON_PROJECT_ID"),
        ({"PHOTON_PROJECT_ID": PROJECT, "PHOTON_API_VERSION": API_VERSION}, {}, "PHOTON_API_KEY"),
        ({}, {**CONFIGURED, "api_version": API_VERSION, "timeout_seconds": 0}, "timeout_seconds"),
        ({}, CONFIGURED, r'PhotonClient\(api_version="2026-07-01"\) or set PHOTON_API_VERSION=2026-07-01'),
        ({"PHOTON_PROJECT_ID": PROJECT, "PHOTON_API_KEY": API_KEY}, {}, "PHOTON_API_VERSION"),
        ({}, {**CONFIGURED, "api_version": "2026-7-1"}, "YYYY-MM-DD"),
        ({}, {**CONFIGURED, "api_version": "2026-02-30"}, "YYYY-MM-DD"),
        ({}, {**CONFIGURED, "api_version": "20260701"}, "YYYY-MM-DD"),
        ({"PHOTON_API_VERSION": "latest"}, CONFIGURED, "YYYY-MM-DD"),
        (
            {},
            {**CONFIGURED, "api_version": "2020-01-01"},
            "no entry point for Photon API date 2020-01-01; it has 2026-07-01",
        ),
    ],
    ids=[
        "no-project",
        "no-key",
        "zero-timeout",
        "no-api-date",
        "no-api-date-from-environment",
        "date-without-zero-padding",
        "date-not-on-the-calendar",
        "date-without-dashes",
        "environment-date-not-a-date",
        "date-photonhq-api-has-no-entry-point-for",
    ],
)
def test_invalid_configuration_fails_at_construction(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str], arguments: dict[str, object], error: str
) -> None:
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=error):
        PhotonClient(**arguments)  # type: ignore[arg-type]


def test_environment_configures_project_credential_date_url_and_sender(
    monkeypatch: pytest.MonkeyPatch, photon: MockRouter
) -> None:
    monkeypatch.setenv("PHOTON_PROJECT_ID", PROJECT)
    monkeypatch.setenv("PHOTON_API_KEY", "pho_sk_env")
    monkeypatch.setenv("PHOTON_API_VERSION", API_VERSION)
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
    assert request.headers["photon-version"] == API_VERSION
    assert json.loads(request.content)["senderId"] == "pho_usr_fixed"


def test_api_date_argument_wins_over_the_environment_and_is_read_only(
    monkeypatch: pytest.MonkeyPatch, make_client: ClientFactory
) -> None:
    monkeypatch.setenv("PHOTON_API_VERSION", "2020-01-01")

    client = make_client(api_version=API_VERSION)

    assert client.api_version == API_VERSION
    with pytest.raises(AttributeError):
        client.api_version = "2020-01-01"  # type: ignore[misc]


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
