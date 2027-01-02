import json
import shlex
import subprocess
from pathlib import PureWindowsPath

import httpx
import pytest
from typer.testing import CliRunner

import agnoctl.http
from agnoctl.commands import check
from agnoctl.main import app
from tests.conftest import FakeAgentOS

runner = CliRunner()


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("AGENTOS_URL", "AGNO_ADMIN_TOKEN", "OS_SECURITY_KEY"):
        monkeypatch.delenv(name, raising=False)


def invoke(*args, ok=True):
    result = runner.invoke(app, [*args, "--json"])
    assert result.exit_code == (0 if ok else 1), (result.output, result.exception)
    return json.loads(result.output)


def install(monkeypatch, fake, mutate=None):
    calls = []

    def handle(request):
        if request.method == "DELETE":
            assert request.headers["mcp-session-id"] == "fake-session-1"
            calls.append("DELETE")
            return httpx.Response(204)
        calls.append(json.loads(request.content)["method"] if request.content else request.url.path)
        response = fake.handler(request)
        return mutate(request, response, calls) if mutate else response

    monkeypatch.setattr(agnoctl.http, "_transport_override", httpx.MockTransport(handle))
    return calls


@pytest.mark.parametrize("port", [8000, 8100, 51987])
def test_up_project_only(monkeypatch, tmp_path, port):
    target = 9008 if port == 51987 else 8000
    project = tmp_path / "other.yml"
    project.touch()
    monkeypatch.setenv("AGENTOS_URL", "https://remote.invalid")
    monkeypatch.setenv("AGNO_ADMIN_TOKEN", "other-deployment")

    def docker(args, **kwargs):
        assert args[3] == str(project) and kwargs["cwd"] == str(tmp_path)
        if "port" in args:
            assert args[-2:] == ["web", str(target)]
            output = f"0.0.0.0:{port}"
        else:
            output = json.dumps(
                {
                    "services": {
                        "web": {
                            "environment": {"AGENTOS_URL": f"http://localhost:{target}", "TOKEN": "secret"},
                            "ports": [{"target": 123}, {"target": target}],
                        }
                    }
                }
            )
        return subprocess.CompletedProcess(args, 0, stdout=output)

    monkeypatch.setattr(subprocess, "run", docker)
    monkeypatch.setattr("shutil.which", lambda name: name)

    def no_credentials(req, res, calls):
        assert "authorization" not in req.headers
        return res

    calls = install(monkeypatch, FakeAgentOS(auth_mode="none"), no_credentials)
    data = invoke("up", "--file", str(project), "--pull")
    assert data["target"] == f"http://127.0.0.1:{port}"
    assert data["command"][-2:] == ["--pull", "always"] and "secret" not in str(data)
    assert calls == ["/health", "/info", "initialize", "notifications/initialized", "tools/list", "DELETE"]


@pytest.mark.parametrize("stopped", [True, False])
def test_never_fall_back(monkeypatch, tmp_path, stopped):
    (tmp_path / "compose.yaml").touch()
    (tmp_path / ".env.production").write_text("AGENTOS_URL=https://remote.invalid")
    services = {
        name: {"environment": {"AGENTOS_URL": "http://localhost:8080"}, "ports": [{"target": 8080}]}
        for name in ("one", "two")
    }

    def docker(args, **kwargs):
        if "port" in args:
            return subprocess.CompletedProcess(args, int(stopped), stdout="127.0.0.1:8100", stderr="secret")
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"services": services}))

    monkeypatch.setattr(subprocess, "run", docker)
    calls = install(monkeypatch, FakeAgentOS(auth_mode="none"))
    data = invoke("check", ok=False)
    if stopped:
        assert "stopped" in data["error"] and "docker compose ps" in data["error"]
        assert "AGENTOS_URL" not in data["error"]
    else:
        assert "one (127.0.0.1:8100)" in data["error"]
    assert not calls and "secret" not in str(data)


@pytest.mark.parametrize("mode", ["oauth", "missing", "protected", "disabled", "empty", "bad", "forbidden", "metadata"])
def test_check_exported_without_docker(monkeypatch, tmp_path, mode):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9281")
    (tmp_path / "compose.yaml").touch()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("Docker invoked"))
    fake = FakeAgentOS(
        auth_mode="security_key" if mode in ("missing", "protected") else "none",
        oauth=mode in ("oauth", "forbidden"),
        mcp_enabled=mode != "disabled",
    )
    if mode == "protected":
        monkeypatch.setenv("AGNO_ADMIN_TOKEN", fake.security_key)
    fake.mcp_tools = []

    def mutate(req, res, calls):
        if req.url.path == "/info":
            if mode == "metadata":
                return httpx.Response(200, json={})
            info = res.json()
            info["mcp"]["path"] = "/custom"
            return httpx.Response(200, json=info)
        if req.url.path == "/custom":
            if mode == "bad" and calls[-1] == "tools/list":
                return httpx.Response(200, json={"result": {}})
            if mode == "forbidden":
                return httpx.Response(403, headers={"WWW-Authenticate": "Bearer challenge"})
            req.url = req.url.copy_with(path="/mcp")
            return fake.handler(req)
        return res

    calls = install(monkeypatch, fake, mutate)
    if mode == "protected":
        result = invoke("check", ok=False)
        assert "No credential was sent" in result["error"]
        assert "Export" not in result["hint"]
        assert "agno check --use-env-credentials" in result["hint"]
        assert calls == ["/health", "/info", "initialize"]
        assert invoke("check", "--use-env-credentials")["checks"]["mcp"]["ok"]
        return
    data = invoke("check", ok=mode not in ("bad", "missing", "forbidden", "metadata"))
    if mode == "disabled":
        assert calls == ["/health", "/info"]
    if mode == "oauth":
        assert data["checks"]["mcp"]["oauth_challenge"]
    if mode == "empty":
        assert data["checks"]["mcp"]["tools"] == 0


@pytest.mark.parametrize(
    "path", [None, "/internal/ready", True, "", "https://other.invalid/ready", "//other/ready", "/../ready"]
)
def test_check_readiness_path(monkeypatch, path):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9100")

    def mutate(req, res, calls):
        if req.url.path == "/info":
            return httpx.Response(200, json=dict(res.json(), readiness_path=path))
        if req.url.path == "/internal/ready":
            return httpx.Response(200, json={"status": "ok"})
        return res

    calls = install(monkeypatch, FakeAgentOS(auth_mode="none", mcp_enabled=False), mutate)
    valid = path in (None, "/internal/ready")
    result = invoke("check", ok=valid)
    if not valid:
        assert "readiness_path" in result["error"]
    assert calls == ["/health", "/info"] + (["/internal/ready"] if path == "/internal/ready" else [])


def test_cold_and_ready_timeout(monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9100")
    monkeypatch.setattr(check, "CHECK_TIMEOUT", 0.8)

    def mutate(req, res, calls):
        if len(calls) == 1:
            return httpx.Response(503)
        if req.url.path == "/info":
            return httpx.Response(200, json=dict(res.json(), readiness_path="/readyz"))
        if req.url.path == "/readyz":
            return httpx.Response(503)
        return res

    calls = install(monkeypatch, FakeAgentOS(), mutate)
    assert "/readyz" in invoke("check", ok=False)["error"]
    assert calls == ["/health", "/health", "/info", "/readyz"]


@pytest.mark.parametrize("credential", ["OS_SECURITY_KEY", "AGNO_ADMIN_TOKEN"])
def test_failed_up_retries_same_project_without_foreign_credentials(monkeypatch, tmp_path, credential):
    project = tmp_path / "other project.yml"
    project.touch()
    (tmp_path / "compose.yaml").touch()
    monkeypatch.setenv("AGENTOS_URL", "https://other.invalid")
    monkeypatch.setenv(credential, "test-admin-key")
    monkeypatch.setattr("shutil.which", lambda name: name)
    commands = []

    def docker(args, **kwargs):
        assert args[3] == str(project)
        commands.append(args[4])
        if args[4] == "port":
            return subprocess.CompletedProcess(args, 0, stdout="127.0.0.1:8000")
        config = {
            "services": {"web": {"ports": [{"target": 8000}], "environment": {"AGENTOS_URL": "http://localhost:8000"}}}
        }
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(config))

    monkeypatch.setattr(subprocess, "run", docker)

    def local_only(req, res, calls):
        assert req.url.host == "127.0.0.1"
        assert "authorization" not in req.headers
        return res

    calls = install(monkeypatch, FakeAgentOS(auth_mode="security_key"), local_only)
    data = invoke("up", "-f", project.name, ok=False)
    assert data["command"][-3:] == ["up", "-d", "--build"]
    assert data["checks"]["api"]["ok"] and data["checks"]["mcp"]["status_code"] == 401
    assert commands == ["up", "config", "port"] and calls == ["/health", "/info", "initialize"]
    retry = shlex.split(data["hint"].split("Run agno ")[1].removesuffix(" to retry."))
    assert retry == ["check", "--file", str(project), "--use-env-credentials"]
    mismatch = invoke(*retry, ok=False)
    assert mismatch["target"] == data["target"]
    assert mismatch["checks"]["mcp"]["status_code"] == 401
    assert commands == ["up", "config", "port", "config", "port"]

    # A different project previously used the same local port.
    monkeypatch.setenv("AGENTOS_URL", data["target"])
    flag_only = invoke("up", "-f", project.name, ok=False)
    assert "Export" not in flag_only["hint"]
    assert shlex.split(flag_only["hint"].split("Run agno ")[1].removesuffix(" to retry.")) == retry
    assert invoke("check", ok=False)["checks"]["mcp"]["status_code"] == 401
    assert invoke("check", "-f", project.name, ok=False)["checks"]["mcp"]["status_code"] == 401
    install(monkeypatch, FakeAgentOS(auth_mode="security_key"))
    assert invoke(*retry)["checks"]["mcp"]["ok"]
    project.unlink()
    assert "Compose file not found" in invoke(*retry, ok=False)["error"]


def test_compose_ignores_remote_metadata_and_udp(monkeypatch, tmp_path):
    (tmp_path / "compose.yaml").touch()

    def docker(args, **kwargs):
        assert args[4] == "config"
        config = {
            "services": {
                "remote": {"ports": [{"target": 8000}], "environment": {"AGENTOS_URL": "https://private.invalid:8000"}},
                "udp": {
                    "ports": [{"target": 8000, "protocol": "udp"}],
                    "environment": {"AGENTOS_URL": "http://localhost:8000"},
                },
            }
        }
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(config))

    monkeypatch.setattr(subprocess, "run", docker)
    result = invoke("check", ok=False)
    assert "private.invalid" not in str(result)
    assert "loopback" in result["error"] and "container port" in result["error"]


@pytest.mark.parametrize("invalid", [False, True])
def test_mcp_notification_before_result_and_incomplete_identity(monkeypatch, invalid):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9100")

    def mutate(req, res, calls):
        if calls[-1] == "initialize":
            if invalid:
                body = res.json()
                body["result"]["serverInfo"] = {}
                return httpx.Response(200, json=body, headers={"mcp-session-id": "fake-session-1"})
        elif calls[-1] == "tools/list":
            assert req.headers["mcp-protocol-version"] == "2025-03-26"
            assert req.headers["mcp-session-id"] == "fake-session-1"
            notice = {"jsonrpc": "2.0", "method": "notifications/tools/list_changed"}
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text="data: " + json.dumps(notice) + "\n\ndata: " + res.text + "\n\n",
            )
        return res

    calls = install(monkeypatch, FakeAgentOS(auth_mode="none"), mutate)
    result = invoke("check", ok=not invalid)
    assert calls[-2:] == ["initialize" if invalid else "tools/list", "DELETE"]
    assert result["checks"]["mcp"]["ok"] == (not invalid)


@pytest.mark.parametrize("method", ["initialize", "tools/list"])
def test_check_finishes_on_sse_reply_without_waiting_for_disconnect(monkeypatch, method):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9100")
    closed = []

    class Events(httpx.SyncByteStream):
        def __init__(self, payload):
            self.payload = payload

        def __iter__(self):
            yield b": heartbeat\n\n"
            yield b"data: " + self.payload + b"\n\n"
            raise httpx.ReadTimeout("Connection is still open")

        def close(self):
            closed.append(True)

    def mutate(req, res, calls):
        if calls[-1] == method:
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream", "mcp-session-id": "fake-session-1"},
                stream=Events(res.content),
            )
        return res

    calls = install(monkeypatch, FakeAgentOS(auth_mode="none"), mutate)
    result = invoke("check")
    assert closed == [True]
    assert result["checks"]["mcp"]["ok"]
    assert calls[-2:] == ["tools/list", "DELETE"]


def test_check_stops_at_deadline_during_sse_heartbeats(monkeypatch):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9100")
    monkeypatch.setattr(check, "CHECK_TIMEOUT", 2)
    now = [0]
    monkeypatch.setattr(check.time, "monotonic", lambda: now[0])

    class NoReply(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(10):
                now[0] += 1
                yield b": heartbeat\n\n"

    def mutate(req, res, calls):
        if calls[-1] == "initialize":
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=NoReply())
        return res

    calls = install(monkeypatch, FakeAgentOS(auth_mode="none"), mutate)
    assert not invoke("check", ok=False)["checks"]["mcp"]["ok"]
    assert now[0] == 2
    assert calls[-1] == "initialize"


@pytest.mark.parametrize("enabled", [True, False, None])
def test_public_only_checks_require_mcp_metadata(monkeypatch, enabled):
    monkeypatch.setenv("AGENTOS_URL", "http://localhost:9281")

    def public(req, res, calls):
        if req.url.path == "/info":
            return httpx.Response(404)
        if req.url.path == "/readyz":
            ready = {"status": "ok"}
            if enabled is not None:
                ready["agentos_mcp"] = {"enabled": enabled, "path": "/mcp" if enabled else None}
            return httpx.Response(200, json=ready)
        return res

    calls = install(monkeypatch, FakeAgentOS(auth_mode="none"), public)
    result = invoke("check", ok=enabled is not None)
    assert calls[:3] == ["/health", "/info", "/readyz"]
    if enabled is None:
        assert "agentos_mcp" in result["error"] and "Upgrade" in result["error"]
    else:
        assert result["checks"]["mcp"]["enabled"] is enabled
        assert ("tools/list" in calls) is enabled
        monkeypatch.delenv("AGENTOS_URL")
        assert invoke("check")["target"] == "http://localhost:7777"


def test_check_open_localhost_does_not_send_credentials(monkeypatch):
    monkeypatch.setenv("AGNO_ADMIN_TOKEN", "unrelated")

    def anonymous(req, res, calls):
        assert "authorization" not in req.headers
        return res

    install(monkeypatch, FakeAgentOS(auth_mode="none"), anonymous)
    result = runner.invoke(app, ["check"])
    assert result.exit_code == 0
    assert "AgentOS API" in result.output and "MCP server" in result.output
    assert result.output.isascii()


def test_windows_retry_uses_double_quotes(monkeypatch):
    project = PureWindowsPath(r"C:\My Projects\agentos\compose.yaml")
    monkeypatch.setattr(check, "find_compose_file", lambda path: project)
    monkeypatch.setattr(check, "operation_target", lambda *args, **kwargs: "http://localhost:8000")
    install(monkeypatch, FakeAgentOS(auth_mode="security_key"))
    result = invoke("check", "--file", str(project), ok=False)
    assert f'agno check --file "{project}"' in result["hint"]
