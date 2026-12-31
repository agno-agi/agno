"""Exercise the local Super Agent lessons without model or Slack credentials."""

import json
import runpy
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/07_super_agent"


@pytest.fixture(autouse=True)
def local_project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "AGNO_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)


def test_discovery_uses_manifest_description(capsys):
    runpy.run_path(str(EXAMPLES / "00_quickstart/discovery.py"), run_name="__main__")
    before, listing = capsys.readouterr().out.split("Super Agent sees:")
    assert "Agent description: None" in before
    (agent,) = json.loads(listing)["agents"]
    assert agent["id"] == "daily-brief"
    assert "model releases" in agent["description"]


@pytest.mark.parametrize("has_key", [False, True])
def test_diagnostics_reports_presence_without_printing_key(has_key, monkeypatch, capsys):
    marker = "example-secret-should-never-be-printed"
    if has_key:
        monkeypatch.setenv("OPENAI_API_KEY", marker)
    runpy.run_path(str(EXAMPLES / "00_quickstart/diagnostics.py"), run_name="__main__")
    output = capsys.readouterr().out
    assert marker not in output
    report = json.loads(output.split("\n", 1)[1])
    checks = {item["name"]: item["status"] for item in report["checks"]}
    assert checks["database"] == "PASS"
    assert checks["env:OPENAI_API_KEY"] == ("PASS" if has_key else "FAIL")


@pytest.mark.parametrize("channel", [None, "   "])
def test_proactive_slack_requires_channel_before_creating_task(channel, tmp_path, monkeypatch):
    if channel is None:
        monkeypatch.delenv("AGENTOS_PROACTIVE_CHANNEL", raising=False)
    else:
        monkeypatch.setenv("AGENTOS_PROACTIVE_CHANNEL", channel)
    example = runpy.run_path(str(EXAMPLES / "03_operations/proactive_slack.py"))
    with pytest.raises(ValueError, match="AGENTOS_PROACTIVE_CHANNEL"):
        example["app"]()
    assert not list(tmp_path.rglob("*.db"))
