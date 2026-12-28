"""Exercise the AgentOS cookbook's review decisions without a live provider."""

import runpy
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

EXAMPLES = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/05_human_in_the_loop"


@pytest.mark.parametrize("decline,expected", [(False, "COMPLETED"), (True, "CANCELLED")])
def test_release_workflow_without_credentials(tmp_path, monkeypatch, capsys, decline, expected):
    monkeypatch.chdir(tmp_path)
    for key in ("OPENAI_API_KEY", "OS_SECURITY_KEY", "JWT_VERIFICATION_KEY", "JWT_JWKS_FILE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AGNO_TELEMETRY", "false")
    script = runpy.run_path(str(EXAMPLES / "workflow_hitl.py"))
    with TestClient(script["app"]()) as client:
        script["review_release"](client, decline)
    output = capsys.readouterr().out
    assert "Selected environment: staging" in output
    assert f"Final status: {expected}" in output


@pytest.mark.parametrize(
    "script,args",
    [("basic", (True,)), ("team_approval", (False, True)), ("external_execution", ()), ("user_input", ("Kyoto",))],
)
def test_failed_run_is_not_a_successful_review(monkeypatch, script, args):
    run_demo = runpy.run_path(str(EXAMPLES / f"{script}.py"))["run_demo"]

    def fail(request):
        return httpx.Response(200, json={"status": "ERROR", "content": "Provider unavailable"})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(fail), **kwargs))
    with pytest.raises(RuntimeError, match="ERROR"):
        run_demo(*args)


@pytest.mark.parametrize("status", ["PAUSED", "ERROR"])
def test_one_confirmation_does_not_resolve_a_second_call(monkeypatch, status):
    run_demo = runpy.run_path(str(EXAMPLES / "basic.py"))["run_demo"]
    requests = []

    def respond(request):
        requests.append(request.url.path)
        if len(requests) == 1:
            tool = {"requires_confirmation": True, "tool_name": "restart_service", "tool_args": {"service": "billing"}}
            return httpx.Response(
                200, json={"status": "PAUSED", "run_id": "one", "session_id": "billing", "tools": [tool]}
            )
        assert len(requests) == 2
        return httpx.Response(200, json={"status": status})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    with pytest.raises(RuntimeError, match=status):
        run_demo(True)
    assert requests[-1].endswith("/one/continue")
