"""Keep each WorkflowAgent client conversation in its own session."""

import runpy
from pathlib import Path
from urllib.parse import parse_qs

import httpx

EXAMPLE = Path(__file__).resolve().parents[5] / "cookbook/05_agent_os/09_serving_workflows/with_workflow_agent.py"


def test_two_turns_per_demo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AGENT_OS_BASE_URL", raising=False)
    example = runpy.run_path(str(EXAMPLE))
    assert not (tmp_path / "tmp/workflow_agent.db").exists()
    sessions = []

    def respond(request):
        if request.method == "GET":
            assert request.url.path == "/workflows/brief-workflow-agent"
            return httpx.Response(200, json={"workflow_agent": True})
        assert request.url.path == "/workflows/brief-workflow-agent/runs"
        form = parse_qs(request.content.decode())
        sessions.append(form["session_id"][0])
        return httpx.Response(200, json={"status": "COMPLETED", "run_id": str(len(sessions)), "content": "Brief"})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    example["run_chat_demo"]()
    example["run_chat_demo"]()
    assert len(sessions) == 4
    assert sessions[0] == sessions[1] != sessions[2] == sessions[3]
