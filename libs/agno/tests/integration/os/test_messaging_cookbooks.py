"""Keep the messaging examples safe to import and fail closed before serving."""

import runpy
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os"


@pytest.mark.parametrize("script", ["basic.py", "media.py", "multiple_instances.py"])
def test_telegram_requires_verified_webhooks(script, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TELEGRAM_TOKEN", "local-token")
    monkeypatch.setenv("ASSISTANT_TELEGRAM_TOKEN", "local-assistant")
    monkeypatch.setenv("RESEARCH_TELEGRAM_TOKEN", "local-research")
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET_TOKEN", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)

    app = runpy.run_path(str(EXAMPLES / "18_telegram" / script))["app"]
    with pytest.raises(ValueError, match="TELEGRAM_WEBHOOK_SECRET_TOKEN"):
        app()

    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET_TOKEN", "local-secret")
    monkeypatch.setenv("APP_ENV", "development")
    with pytest.raises(ValueError, match="APP_ENV"):
        app()
    assert not list(tmp_path.rglob("*.db"))


@pytest.mark.parametrize(
    "script,first,second",
    [("multiple_bots.py", "RESEARCH", "ANALYST"), ("peer_agents.py", "COORDINATOR", "RESEARCHER")],
)
@pytest.mark.parametrize("duplicate", ["TOKEN", "SIGNING_SECRET"])
def test_slack_apps_require_separate_credentials(script, first, second, duplicate, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RESEARCHER_SLACK_USER_ID", "U12345678")
    for key in ("TOKEN", "SIGNING_SECRET"):
        monkeypatch.setenv(f"{first}_SLACK_{key}", f"first-{key}")
        monkeypatch.setenv(f"{second}_SLACK_{key}", f"first-{key}" if key == duplicate else f"second-{key}")

    app = runpy.run_path(str(EXAMPLES / "17_slack" / script))["app"]
    with pytest.raises(ValueError, match="separate bot token and signing secret"):
        app()


def test_slack_thread_decisions_import_leaves_storage_untouched(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SLACK_TOKEN", raising=False)
    monkeypatch.delenv("SLACK_SIGNING_SECRET", raising=False)
    example = runpy.run_path(str(EXAMPLES / "17_slack/thread_followups_decision_model.py"))
    assert callable(example["app"])
    assert not list(tmp_path.rglob("*.db"))
