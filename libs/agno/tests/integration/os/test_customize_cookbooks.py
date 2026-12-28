"""Verify the browser and authentication boundaries in the AgentOS CORS example."""

import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

EXAMPLE = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/06_customize/cors_and_security_key.py"


@pytest.fixture
def create_app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)
    return runpy.run_path(str(EXAMPLE))["app"]


def test_requires_security_key(create_app):
    with pytest.raises(ValueError, match="OS_SECURITY_KEY"):
        create_app()


@pytest.mark.parametrize("environment,docs_status", [("dev", 200), ("prod", 404)])
def test_authenticated_discovery_and_preflight(create_app, monkeypatch, environment, docs_status):
    monkeypatch.setenv("OS_SECURITY_KEY", "local-test-key")
    monkeypatch.setenv("RUNTIME_ENV", environment)
    headers = {"Authorization": "Bearer local-test-key"}
    with TestClient(create_app()) as client:
        assert client.get("/config").status_code == 401
        assert client.get("/config", headers={"Authorization": "Bearer wrong"}).status_code == 401
        response = client.get("/config", headers=headers)
        assert response.status_code == 200
        assert response.json()["agents"][0]["id"] == "secured-agent"
        for route in ("/docs", "/openapi.json"):
            assert client.get(route, headers=headers).status_code == docs_status

        preflight = {
            "Origin": "https://console.example.com",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        }
        response = client.options("/config", headers=preflight)
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == preflight["Origin"]
        preflight["Origin"] = "https://other.example.com"
        response = client.options("/config", headers=preflight)
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers
