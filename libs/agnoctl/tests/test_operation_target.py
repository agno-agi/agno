import json
import subprocess
import time

import httpx
import pytest

import agnoctl.http
from agnoctl.discovery import operation_target
from agnoctl.errors import CLIError


@pytest.mark.parametrize("reverse", [True, False])
def test_dual_stack_is_one_published_port(tmp_path, monkeypatch, reverse):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AGENTOS_URL", raising=False)
    (tmp_path / "compose.yaml").touch()
    bindings = ["0.0.0.0:51804", "[::]:51804"]
    if reverse:
        bindings.reverse()

    def compose(args, **kwargs):
        service = {"environment": {"AGENTOS_URL": "http://localhost:8082"}, "ports": [{"target": 8082}]}
        output = json.dumps({"services": {"web": service}}) if args[4] == "config" else "\n".join(bindings)
        return subprocess.CompletedProcess(args, 0, stdout=output)

    monkeypatch.setattr(subprocess, "run", compose)
    assert operation_target(time.monotonic() + 2, write=True) == "http://127.0.0.1:51804"


def test_local_probe_skips_unrelated_services_and_never_selects_a_write(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AGENTOS_URL", raising=False)
    calls = []

    def respond(request):
        calls.append(request.url.port)
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(200, json={"agno_version": "3"} if request.url.port == 8000 else {})

    monkeypatch.setattr(agnoctl.http, "_transport_override", httpx.MockTransport(respond))
    with pytest.raises(CLIError):
        operation_target(time.monotonic() + 2, write=True)
    assert not calls
    assert operation_target(time.monotonic() + 2) == "http://localhost:8000"
