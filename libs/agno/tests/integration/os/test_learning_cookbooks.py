"""Check the AgentOS learning client with disposable local data."""

import runpy
from pathlib import Path

from fastapi.testclient import TestClient

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/11_learnings"


def test_manual_profile_preserves_other_users(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "AGNO_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    server = runpy.run_path(str(EXAMPLES / "learnings_with_agentos.py"))
    demo = runpy.run_path(str(EXAMPLES / "rest_api_learnings.py"))
    with TestClient(server["app"]()) as client:
        demo["edit_profile"](client, "existing")
        capsys.readouterr()
        demo["show_learnings"](client, manual=True)
        output = capsys.readouterr().out
        assert "Mira Chen" in output and "numbered steps" in output
        records = client.get("/learnings").json()["data"]
        assert [record["user_id"] for record in records] == ["existing"]
