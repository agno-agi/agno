"""AgentOS metrics and checkpoint flows with scripted SDK turns."""

import json

import pytest
from fastapi.testclient import TestClient

from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.os import AgentOS

from . import test_claude as claude
from . import test_codex as codex

# Reuse the scripted transports from the adapter tests.
fake_sdk = claude.fake_sdk
scripted = claude.scripted
tmp_db = claude.tmp_db
codex_sdk = codex.fake_sdk


@pytest.fixture(autouse=True)
def local_settings(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for key in ("AGNO_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)


def completed(response):
    assert response.status_code == 200
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    return next(event for event in events if event.get("event") == "RunCompleted")


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_stream_and_json_metrics_reach_session_list(provider, fake_sdk, codex_sdk, tmp_db):
    if provider == "claude":
        claude._bill(fake_sdk)
        agent = ClaudeAgent(id="usage", db=tmp_db, permission_mode="dontAsk", tools=[])
    else:
        codex_sdk.notifications = [
            codex._token_usage_updated(codex._single_request()),
            codex._delta("m1", "ok"),
            codex._agent_message("m1", "ok"),
            codex._turn_completed(),
        ]
        agent = CodexAgent(id="usage", db=tmp_db, sandbox_mode="read-only", approval_mode="deny_all")
    with TestClient(AgentOS(agents=[agent], db=tmp_db, telemetry=False).get_app()) as client:
        url = "/agents/usage/runs"
        first = client.post(url, data={"message": "one", "session_id": "s", "stream": "false"})
        assert first.status_code == 200
        second = completed(client.post(url, data={"message": "two", "session_id": "s", "stream": "true"}))
        tokens = first.json()["metrics"]["total_tokens"] + second["metrics"]["total_tokens"]
        assert tokens > 0
        assert client.get("/sessions/s?type=agent").json()["metrics"]["total_tokens"] == tokens
        [row] = client.get("/sessions?type=agent").json()["data"]
        assert row["session_id"] == "s"
        assert row["total_tokens"] == tokens


def test_fork_at_checkpoint_and_stream_from_end_are_siblings(scripted, tmp_db):
    turns, _, _ = scripted
    turns.append(claude._tool_turn("start"))
    for number in (1, 2):
        tag = f"fork-{number}"
        turns.append(
            [
                claude.SystemMessage("init", {"session_id": tag}),
                claude._user(f"{tag}-prompt", "next"),
                claude._msg(claude.AssistantMessage([claude.TextBlock("answer")]), f"{tag}-answer"),
                claude.ResultMessage(tag, "answer"),
            ]
        )

    agent = ClaudeAgent(id="reports", db=tmp_db, permission_mode="dontAsk")
    with TestClient(AgentOS(agents=[agent], db=tmp_db, telemetry=False).get_app()) as client:
        runs = "/agents/reports/runs"
        original = client.post(runs, data={"session_id": "s", "stream": "false", "message": "start"}).json()
        url = f"{runs}/{original['run_id']}"
        checkpoints = client.get(f"{url}/checkpoints?session_id=s").json()["checkpoints"]
        step = checkpoints[0]["message_index"]
        fork = client.post(
            f"{url}/continue",
            data={"input": "next", "session_id": "s", "fork": "true", "continue_from": step, "stream": "false"},
        ).json()
        assert fork["forked_from_run_id"] == original["run_id"]
        assert fork["messages"][:step] == original["messages"][:step]
        assert [m["role"] for m in fork["messages"][step:]] == ["user", "assistant"]
        follow_up = completed(
            client.post(
                f"{url}/continue",
                data={"input": "next", "session_id": "s", "continue_from": "end", "stream": "true"},
            )
        )
        rows = client.get("/sessions/s/runs?type=agent").json()
        assert len(rows) == 3
        assert {r["run_id"] for r in rows if r.get("forked_from_run_id") == original["run_id"]} == {
            fork["run_id"],
            follow_up["run_id"],
        }
