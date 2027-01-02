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


def test_status_in_compose(monkeypatch, tmp_path):
    import subprocess

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AGENTOS_URL", raising=False)
    (tmp_path / "compose.yaml").touch()
    fake = FakeAgentOS()
    items = []

    def docker(args, **kwargs):
        services = {"api": {"ports": [{"target": 8000}], "environment": {"AGENTOS_URL": "http://localhost:8000"}}}
        output = "0.0.0.0:51987" if "port" in args else json.dumps({"services": services})
        return subprocess.CompletedProcess(args, 0, stdout=output)

    def handle(req):
        assert req.url.port == 51987 and req.method == "GET"
        if req.url.path in ("/health", "/info"):
            return fake.handler(req)
        assert req.url.path == "/knowledge/status"
        key = req.url.params.get("knowledge_id")
        return httpx.Response(200, json=[item for item in items if key is None or item["knowledge_id"] == key])

    monkeypatch.setattr(subprocess, "run", docker)
    monkeypatch.setattr("shutil.which", lambda name: name)
    monkeypatch.setattr(agnoctl.http, "_transport_override", httpx.MockTransport(handle))
    assert json.loads(runner.invoke(app, ["knowledge", "status", "--json"]).stdout)["collections"] == []
    empty = dict(knowledge_id="x", name="Docs", page_count=0, source="", active=[], actions=[])
    success = dict(run_id="previous", updated_at=20, created_at=10, status="COMPLETED")
    attempt = dict(
        run_id="partial",
        created_at=30,
        status="ERROR",
        report=dict(
            status="partial", failed=2, uncertain=1, errors=["incomplete_discovery"], failed_paths=["/help.md"]
        ),
    )
    active = dict(run_id="running", status="RUNNING", progress=dict(stage="publishing", processed=50, discovered=4122))
    items.extend(
        [
            empty,
            dict(
                empty,
                knowledge_id="y",
                name="Site",
                page_count=4120,
                last_success=success,
                last_attempt=attempt,
                active=[active],
                actions=["refresh", "cancel"],
            ),
        ]
    )
    result = runner.invoke(app, ["knowledge", "status"])
    assert result.exit_code == 0, result.output
    for detail in (
        "Docs (x)",
        "Local development source",
        "0 pages",
        "Site (y)",
        "4,120 pages",
        "00:00:20 UTC",
        "partial",
        "2 failed",
        "1 uncertain",
        "incomplete discovery",
        "/help.md",
        "50/4122",
        "refresh, cancel",
    ):
        assert detail in result.stdout
    assert json.loads(runner.invoke(app, ["knowledge", "status", "x", "--json"]).stdout)["collections"] == [empty]
    items[1].update(page_count=None, error="Published count unavailable.")
    partial = runner.invoke(app, ["knowledge", "status", "--json"])
    assert partial.exit_code == 1 and json.loads(partial.stdout)["collections"] == items
    human = runner.invoke(app, ["knowledge", "status"])
    assert human.exit_code == 1 and "0 pages" in human.stdout and "Unavailable" in human.stdout


@pytest.mark.parametrize("case", ["ok", "incomplete", "blocked", "old_server", "denied", "wrong_collection"])
def test_dry_run_never_submits_or_polls(monkeypatch, case):
    monkeypatch.setenv("AGENTOS_URL", "https://remote.example.org")
    monkeypatch.setenv("AGNO_ADMIN_TOKEN", "token")
    fake = FakeAgentOS()
    calls = []

    def handle(req):
        if req.url.path in ("/health", "/info"):
            assert "authorization" not in req.headers
            return fake.handler(req)
        assert req.method == "POST" and req.url.path == "/knowledge/refresh/preview"
        assert req.headers["authorization"] == "Bearer token"
        assert req.url.params["knowledge_id"] == "x" and json.loads(req.content) == {"force": False, "reindex": True}
        calls.append(req.url.path)
        if case in ("old_server", "denied"):
            return httpx.Response(404 if case == "old_server" else 403, json={"detail": "Unavailable"})
        return httpx.Response(
            200,
            json=dict(
                name="Docs",
                knowledge_id="y" if case == "wrong_collection" else "x",
                source="https://docs.example.org",
                published=10,
                discovered=3 if case == "blocked" else 10,
                new=1,
                potentially_removed=None if case == "incomplete" else 1,
                needs_inspection=9,
                shrink_blocked=case == "blocked",
                complete=case != "incomplete",
                force=False,
                reindex=True,
                issue_count=int(case == "incomplete"),
            ),
        )

    monkeypatch.setattr(agnoctl.http, "_transport_override", httpx.MockTransport(handle))
    args = ["knowledge", "refresh", "x", "--dry-run", "--reindex"]
    result = runner.invoke(app, [*args, "--json"])
    assert result.exit_code == int(case != "ok") and len(calls) == 1, result.output
    data = json.loads(result.stdout)
    assert ("error" in data) == (case != "ok")
    if case in ("ok", "incomplete", "blocked"):
        assert data["dry_run"] and data["reindex"] and data["needs_inspection"] == 9 and "run_id" not in data
        human = runner.invoke(app, args)
        assert "Needs inspection" in human.stdout and "unchanged" not in human.stdout.lower()


def test_invalid_dry_run_flags_skip_discovery(monkeypatch):
    monkeypatch.setattr(knowledge, "operation_target", lambda *a, **kw: pytest.fail("Contacted AgentOS"))
    result = runner.invoke(app, ["knowledge", "refresh", "--dry-run", "--verify", "--json"])
    assert result.exit_code == 1 and "--verify" in json.loads(result.stdout)["error"]


@pytest.mark.parametrize("counts", [[None, None], [None, 5], [0], [5]])
def test_verify_resolved_collection(monkeypatch, counts):
    monkeypatch.setattr(knowledge, "POLL_SECONDS", 0)
    calls = []
    remaining = iter(counts)
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:8000")
    fake = FakeAgentOS()
    receipt = dict(run_id="abc", knowledge_id="docs", status="PENDING")

    def handle(req):
        if req.url.path in ("/health", "/info"):
            return fake.handler(req)
        calls.append(req.method)
        if req.method == "POST":
            assert req.url.path == "/knowledge/refresh" and req.url.params["require_read"] == "true"
            return httpx.Response(202, json=receipt)
        if req.url.path == "/knowledge/refresh/abc":
            return httpx.Response(
                200, json=dict(receipt, status="COMPLETED", report=dict(status="unchanged", failed=0, uncertain=0))
            )
        assert req.url.path == "/knowledge/status" and req.url.params["knowledge_id"] == "docs"
        count = next(remaining)
        return httpx.Response(
            200, json=[dict(knowledge_id="docs", page_count=count, error="Unavailable" if count is None else None)]
        )

    monkeypatch.setattr(agnoctl.http, "_transport_override", httpx.MockTransport(handle))
    result = runner.invoke(app, ["knowledge", "refresh", "--verify", "--json"])
    assert calls == ["POST", "GET"] + ["GET"] * len(counts)
    assert result.exit_code == int(not counts[-1])
    assert json.loads(result.stdout)["page_count"] == counts[-1]
