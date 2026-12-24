"""Check the cookbook's local workflow and the default route scope mappings."""

import runpy
from pathlib import Path

from fastapi.testclient import TestClient

from agno.models.openai import OpenAIResponses
from agno.os import create_dev_token


def test_scope_enforcement(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/07_security/workflow_scopes.py"
    secret = "scope-test-secret-at-least-256-bits-long"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JWT_VERIFICATION_KEY", secret)
    monkeypatch.delenv("AGNO_API_KEY", raising=False)

    def unexpected_call(*args, **kwargs):
        raise AssertionError("The local workflow and denied requests must not call a model")

    monkeypatch.setattr(OpenAIResponses, "invoke", unexpected_call)
    monkeypatch.setattr(OpenAIResponses, "ainvoke", unexpected_call)
    app = runpy.run_path(str(example))["app"]()

    def auth(subject, scopes, audience="release-os"):
        token = create_dev_token(subject, secret=secret, scopes=scopes, audience=audience)
        return {"Authorization": f"Bearer {token}"}

    reader = auth("reader", ["agents:read", "teams:read", "workflows:read"])
    runner = auth("workflow-runner", ["workflows:read", "workflows:run"])
    admin = auth("admin", ["agent_os:admin"])
    wrong_audience = auth("reader", ["agents:read"], audience="another-agent-os")
    data = {"message": "Exports now include the timezone.", "stream": "false"}

    with TestClient(app) as client:
        assert client.get("/agents").status_code == 401
        assert client.get("/agents", headers=wrong_audience).status_code == 401
        for family, name in [("agents", "editor"), ("teams", "reviewers"), ("workflows", "release-note")]:
            assert client.get(f"/{family}", headers=reader).status_code == 200
            assert client.post(f"/{family}/{name}/runs", data=data, headers=reader).status_code == 403

        result = client.post("/workflows/release-note/runs", data=data, headers=runner)
        assert result.status_code == 200
        assert result.json()["content"] == "Release note: Exports now include the timezone."
        write = client.post("/components", json={"name": "blocked", "component_type": "agent"}, headers=reader)
        assert write.status_code == 403
        assert client.get("/config", headers=admin).status_code == 200
