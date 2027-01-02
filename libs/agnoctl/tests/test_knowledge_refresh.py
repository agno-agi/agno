"""The write CLI must identify one project, submit once and observe the same run."""

import json

import httpx
import pytest
from typer.testing import CliRunner

import agnoctl.http
from agnoctl.commands import knowledge
from agnoctl.main import app
from tests.conftest import FakeAgentOS

runner = CliRunner()


def test_ambient_urls_cannot_receive_a_write(monkeypatch, tmp_path):
    monkeypatch.delenv("AGENTOS_URL", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.production").write_text("AGENTOS_URL=https://prod.invalid")
    monkeypatch.setattr(
        agnoctl.http, "_transport_override", httpx.MockTransport(lambda request: pytest.fail("Network request"))
    )
    result = runner.invoke(app, ["knowledge", "refresh", "--json"])
    assert result.exit_code == 1 and "export AGENTOS_URL" in json.loads(result.stdout)["error"]


@pytest.mark.parametrize(
    "end",
    [
        "completed",
        "unchanged",
        "partial",
        "ERROR",
        "CANCELLED",
        "timeout",
        "interrupt",
        "denied",
        "choice",
        "mismatch",
        "inconsistent",
        "missing_counts",
        "reconnect",
        "unavailable",
    ],
)
def test_refresh(monkeypatch, tmp_path, end):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9000")
    monkeypatch.setenv("AGNO_ADMIN_TOKEN", "test-token")
    monkeypatch.setattr(knowledge, "POLL_SECONDS", 0)
    monkeypatch.setattr(knowledge, "WAIT_SECONDS", 0 if end == "timeout" else 3)
    fake = FakeAgentOS()
    calls = []

    def handle(req):
        if not req.url.path.startswith("/knowledge"):
            assert req.url.path in ("/health", "/info") and "authorization" not in req.headers
            return fake.handler(req)
        assert req.headers["authorization"] == "Bearer test-token"
        calls.append(req.method)
        data = {"run_id": "r", "knowledge_id": "x", "status": "PENDING"}
        if req.method == "POST":
            assert req.url.path == "/knowledge/refresh"
            assert json.loads(req.content) == {"force": True, "reindex": True}
            if end == "choice":
                assert not req.url.query
                return httpx.Response(400, json={"detail": "Choose a knowledge_id: Docs (x), Site (y)"})
            assert req.url.params["knowledge_id"] == "x"
            if end == "denied":
                return httpx.Response(403, json={"detail": "Permission required"})
            if end == "mismatch":
                return httpx.Response(202, json=dict(data, knowledge_id="y"))
            return httpx.Response(202, json=data)
        assert req.url.path == "/knowledge/refresh/r"
        if end == "interrupt":
            raise KeyboardInterrupt
        if len(calls) == 2:
            return httpx.Response(
                200,
                json=dict(data, status="RUNNING", progress={"stage": "publishing", "processed": 1, "discovered": 2}),
            )
        if end == "reconnect" and len(calls) == 3:
            raise httpx.ReadError("Disconnected")
        if end == "unavailable" or (end == "reconnect" and len(calls) == 4):
            return httpx.Response(503)
        if end == "missing_counts":
            return httpx.Response(200, json=dict(data, status="COMPLETED", report={"status": "completed"}))
        if end == "inconsistent":
            return httpx.Response(200, json=dict(data, status="COMPLETED", report={"status": "completed", "failed": 1}))
        report = {"status": "unchanged" if end == "reconnect" else end, "failed": 0, "uncertain": 0}
        return httpx.Response(200, json=dict(data, status=end if end.isupper() else "COMPLETED", report=report))

    monkeypatch.setattr(agnoctl.http, "_transport_override", httpx.MockTransport(handle))
    args = ["knowledge", "refresh", "--force", "--reindex", "--json"]
    if end != "choice":
        args.append("x")
    result = runner.invoke(app, args)
    assert result.exit_code == int(end not in ("completed", "unchanged", "reconnect")), result.exception
    body = json.loads(result.stdout)
    assert "cost" in result.stderr and calls.count("POST") == 1
    if end not in ("choice", "denied"):
        assert body["run_id"] == "r"
    if end == "choice":
        assert "Docs (x)" in body["error"]
    if end == "unavailable":
        assert calls.count("GET") == 5
    if end == "reconnect":
        assert body["report"]["status"] == "unchanged"
