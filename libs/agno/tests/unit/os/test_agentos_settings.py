"""AgentOS settings compatibility and HTTP documentation routes."""

from inspect import Parameter, signature

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from agno.agent import Agent
from agno.os import AgentOS, AgentOSSettings, Authorization, create_dev_token
from agno.os.app import AgnoAPISettings as AppSettings
from agno.os.settings import AgentOSSettings as ModuleSettings
from agno.os.settings import AgnoAPISettings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (
        "API_DOCS_ENABLED",
        "DOCS_ENABLED",
        "OS_SECURITY_KEY",
        "JWT_VERIFICATION_KEY",
        "JWT_JWKS_FILE",
        "AUTHORIZATION_ENABLED",
    ):
        monkeypatch.delenv(name, raising=False)


def _os(**kwargs):
    return AgentOS(agents=[Agent(id="example", telemetry=False)], telemetry=False, **kwargs)


def test_settings_imports():
    assert AgnoAPISettings is AppSettings is ModuleSettings is AgentOSSettings


def test_existing_positional_arguments_keep_their_positions():
    parameters = list(signature(AgentOS).parameters)
    assert parameters[20:23] == ["settings", "lifespan", "mcp"]
    assert signature(AgentOS).parameters["api_docs_enabled"].kind is Parameter.KEYWORD_ONLY
    assert signature(AgentOS).parameters["docs_enabled"].kind is Parameter.KEYWORD_ONLY


@pytest.mark.parametrize(
    "settings_value, options, enabled",
    [
        (None, {}, True),
        (None, {"api_docs_enabled": False}, False),
        (True, {"docs_enabled": False}, False),
        (True, {"api_docs_enabled": False, "docs_enabled": True}, False),
        (False, {"api_docs_enabled": True, "docs_enabled": False}, True),
        (False, {}, False),
        (False, {"api_docs_enabled": True}, True),
        (True, {"api_docs_enabled": False}, False),
    ],
)
def test_docs_routes(settings_value, options, enabled):
    settings = AgnoAPISettings(api_docs_enabled=settings_value) if settings_value is not None else None
    client = TestClient(_os(settings=settings, **options).get_app())
    assert ("docs" in client.get("/").json()) is enabled
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == (200 if enabled else 404), path
    assert client.get("/health").status_code == 200
    assert client.get("/agents").status_code == 200


def test_legacy_settings_input():
    settings = AgnoAPISettings(docs_enabled=False)
    assert settings.api_docs_enabled is False
    assert "docs_enabled" not in settings.model_dump()


@pytest.mark.parametrize("name", ["API_DOCS_ENABLED", "DOCS_ENABLED"])
def test_prefixed_docs_setting_disables_routes(monkeypatch, name):
    pytest.importorskip("pydantic_settings", minversion="2.13.0", reason="Prefix support for validation aliases")
    monkeypatch.setenv("API_DOCS_ENABLED", "true")
    monkeypatch.delenv("APP_API_DOCS_ENABLED", raising=False)
    monkeypatch.setenv(f"APP_{name}", "false")
    settings = AgentOSSettings(_env_prefix="APP_")
    client = TestClient(_os(settings=settings).get_app())
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
    assert client.get("/health").status_code == 200


def test_copy_with_legacy_docs_setting():
    settings = AgentOSSettings()
    update = {"docs_enabled": False}
    copied = settings.model_copy(update=update)
    assert copied.api_docs_enabled is False
    assert settings.api_docs_enabled is True
    assert update == {"docs_enabled": False}
    assert settings.model_copy(update={"api_docs_enabled": False, "docs_enabled": True}).api_docs_enabled is False


def test_preferred_environment_variable_wins(monkeypatch):
    monkeypatch.setenv("DOCS_ENABLED", "true")
    monkeypatch.setenv("API_DOCS_ENABLED", "false")
    assert AgentOSSettings().api_docs_enabled is False
    assert AgentOSSettings(docs_enabled=True).api_docs_enabled is True


@pytest.mark.parametrize("env_var", ["API_DOCS_ENABLED", "DOCS_ENABLED"])
def test_environment_defaults_and_direct_override(monkeypatch, env_var):
    monkeypatch.setenv(env_var, "false")
    assert AgentOSSettings(api_docs_enabled=True).api_docs_enabled is True
    monkeypatch.setenv("OS_SECURITY_KEY", "test-key")
    assert _os().settings.api_docs_enabled is False
    client = TestClient(_os(api_docs_enabled=True).get_app())
    assert client.get("/docs").status_code == 200
    assert client.get("/config").status_code == 401
    assert client.get("/config", headers={"Authorization": "Bearer test-key"}).status_code == 200


def test_docs_override_preserves_shared_settings_and_auth(monkeypatch):
    monkeypatch.setenv("METRICS_CALCULATION_INTERVAL_SECONDS", "123")
    settings = AgentOSSettings(os_security_key="test-key", cors_origin_list=["https://example.com"])
    original = settings.model_dump()
    server = _os(settings=settings, api_docs_enabled=False)
    client = TestClient(server.get_app())
    assert server.settings.model_dump() == {**original, "api_docs_enabled": False}
    assert server.settings.metrics_calculation_interval_seconds == 123
    assert settings.model_dump() == original
    assert client.get("/openapi.json").status_code == 401
    assert client.get("/openapi.json", headers={"Authorization": "Bearer test-key"}).status_code == 404
    assert client.get("/config").status_code == 401
    assert client.get("/config", headers={"Authorization": "Bearer test-key"}).status_code == 200


@pytest.mark.parametrize(
    "options, late_docs_value, expected_status",
    [({}, False, 404), ({"api_docs_enabled": False}, True, 404), ({"api_docs_enabled": True}, False, 200)],
)
def test_settings_updated_before_get_app(options, late_docs_value, expected_status):
    settings = AgnoAPISettings()
    server = _os(settings=settings, **options)
    settings.os_security_key = "test-key"
    settings.api_docs_enabled = late_docs_value

    client = TestClient(server.get_app())
    assert client.get("/config").status_code == 401
    headers = {"Authorization": "Bearer test-key"}
    assert client.get("/config", headers=headers).status_code == 200
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path, headers=headers).status_code == expected_status


def test_frozen_settings_support_docs_and_authorization_overrides():
    class FrozenSettings(AgentOSSettings, frozen=True):
        pass

    secret = "local-test-signing-key-for-agentos-docs"
    auth = Authorization(verification_keys=[secret], algorithm="HS256")
    settings = FrozenSettings()
    server = _os(settings=settings, api_docs_enabled=False, authorization=auth)
    client = TestClient(server.get_app())
    token = create_dev_token("operator", secret=secret, scopes=["agent_os:admin"])
    assert client.get("/docs", headers={"Authorization": f"Bearer {token}"}).status_code == 404
    assert server.settings.authorization_enabled is True
    assert settings.api_docs_enabled is True
    assert settings.authorization_enabled is False


def test_authorization_does_not_mutate_caller_settings(monkeypatch):
    monkeypatch.setenv("JWT_VERIFICATION_KEY", "test-signing-key")
    settings = AgnoAPISettings()
    server = _os(settings=settings, authorization=True)
    server.get_app()
    assert server.settings.authorization_enabled is True
    assert settings.authorization_enabled is False


def test_omitting_api_docs_enabled_preserves_existing_fastapi_routes(monkeypatch):
    monkeypatch.setenv("API_DOCS_ENABLED", "false")
    client = TestClient(_os(base_app=FastAPI(docs_url="/swagger")).get_app())
    for path in ("/swagger", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 200


@pytest.mark.parametrize("use_jwt", [False, True])
def test_base_app_docs_stay_public_without_direct_override(monkeypatch, use_jwt):
    if use_jwt:
        monkeypatch.setenv("API_DOCS_ENABLED", "false")
        auth = Authorization(verification_keys=["local-test-signing-key-for-agentos-docs"], algorithm="HS256")
        server = _os(base_app=FastAPI(), authorization=auth)
    else:
        settings = AgentOSSettings(api_docs_enabled=False, os_security_key="test-key")
        server = _os(base_app=FastAPI(), settings=settings)

    client = TestClient(server.get_app())
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 200
    assert client.get("/config").status_code == 401


@pytest.mark.parametrize("option", ["api_docs_enabled", "docs_enabled"])
def test_disabled_docs_on_existing_fastapi_app(option):
    base_app = FastAPI(docs_url="/swagger")

    @base_app.get("/docs")
    async def user_docs():
        return "User guide"

    client = TestClient(_os(base_app=base_app, **{option: False}).get_app())
    for path in ("/swagger", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 404
    assert client.get("/docs").json() == "User guide"
    assert client.get("/agents").status_code == 200


def _base_app_with_own_docs_handlers():
    base_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @base_app.get("/docs")
    @base_app.get("/redoc")
    @base_app.get("/openapi.json")
    @base_app.get("/docs/oauth2-redirect")
    async def own_handler():
        return "Own handler"

    return base_app


def test_disabled_docs_paths_require_the_same_key_as_other_routes():
    settings = AgentOSSettings(os_security_key="test-key")
    server = _os(base_app=_base_app_with_own_docs_handlers(), settings=settings, api_docs_enabled=False)
    client = TestClient(server.get_app())
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer test-key"}).json() == "Own handler"


@pytest.mark.parametrize("use_jwt", [False, True])
@pytest.mark.parametrize("enabled", [True, False])
def test_own_docs_handlers_stay_public_without_direct_override(use_jwt, enabled):
    settings = AgentOSSettings(api_docs_enabled=enabled, os_security_key=None if use_jwt else "test-key")
    auth = Authorization(verification_keys=["local-test-signing-key-for-agentos-docs"], algorithm="HS256")
    server = _os(
        base_app=_base_app_with_own_docs_handlers(), settings=settings, authorization=auth if use_jwt else None
    )
    client = TestClient(server.get_app())
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert client.get(path).json() == "Own handler"
    assert client.get("/config").status_code == 401


def test_disabled_docs_respect_explicit_auth_exclusions():
    base_app = FastAPI()

    @base_app.get("/docs")
    @base_app.get("/redoc")
    async def guide():
        return "Guide"

    secret = "local-test-signing-key-for-agentos-docs"
    auth = Authorization(verification_keys=[secret], algorithm="HS256", excluded_route_paths=["/docs"])
    client = TestClient(_os(base_app=base_app, api_docs_enabled=False, authorization=auth).get_app())
    assert client.get("/docs").json() == "Guide"
    assert client.get("/redoc").status_code == 401
    token = create_dev_token("operator", secret=secret, scopes=["agent_os:admin"])
    assert client.get("/redoc", headers={"Authorization": f"Bearer {token}"}).json() == "Guide"
