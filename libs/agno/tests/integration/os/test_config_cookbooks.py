"""Keep both AgentOS configuration examples aligned with the public /config response."""

import runpy
import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/08_os_config"


@pytest.mark.parametrize(
    "script,agent_id,db_id",
    [
        ("config_basics.py", "operations-agent", "os-config-db"),
        ("yaml_config.py", "yaml-operations-agent", "yaml-os-config-db"),
    ],
)
def test_render_config(script, agent_id, db_id, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "AGNO_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)
    example = runpy.run_path(str(EXAMPLES / script))
    with TestClient(example["app"]) as client:
        response = client.get("/config")
        assert response.status_code == 200
        config = response.json()
        assert [agent["id"] for agent in config["agents"]] == [agent_id]
        assert config["manifest"][agent_id]["labels"] == ["operations", "production"]
        assert len(config["manifest"][agent_id]["quick_prompts"]) == 3
        assert not config["interfaces"]
        for section in ("session", "memory"):
            assert [db["db_id"] for db in config[section]["dbs"]] == [db_id]

        example["show_rendered_config"](client)
        output = capsys.readouterr().out
        assert "Model OpenAI gpt-6.1-terra" in output
        assert "Operations conversations" in output
        assert "Operations preferences" in output
        assert "Summarize the current operational priorities." in output


def test_configuration_report_limits_administrative_details(tmp_path, monkeypatch):
    from agno.os import create_dev_token

    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "AGNO_API_KEY", "OS_SECURITY_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)
    secret = secrets.token_hex(32)
    monkeypatch.setenv("JWT_VERIFICATION_KEY", secret)
    example = runpy.run_path(str(EXAMPLES / "configuration_report.py"))

    def headers(user):
        token = create_dev_token(user, secret=secret, audience=example["OS_ID"])
        return {"Authorization": f"Bearer {token}"}

    with TestClient(example["app"]()) as client:
        assert client.get("/config").status_code == 401
        admin = client.get("/config", headers=headers("alice")).json()
        member = client.get("/config", headers=headers("bob")).json()
        assert admin["authorization"]["managed_roles"]
        assert "managed_roles" not in member["authorization"]
        for section in ("audit", "user_directory"):
            assert section in admin and section not in member
        assert client.get("/authz/audit", headers=headers("alice")).status_code == 200
        assert client.get("/authz/audit", headers=headers("bob")).status_code == 403
