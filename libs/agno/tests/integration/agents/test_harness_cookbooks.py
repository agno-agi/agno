"""Check the shipping project locally and opt in to live SDK and loopback HTTP tests."""

import asyncio
import hashlib
import json
import os
import runpy
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[5]
COOKBOOK = ROOT / "cookbook/06_coding_agents"
PROVIDER_DIRS = {"claude": "01_claude", "codex": "02_codex"}
GATES = {"claude": "AGNO_TEST_CLAUDE_SDK", "codex": "AGNO_TEST_CODEX_SDK"}
PROMPT = (
    "Read shipping.py and orders.json with your file or shell tools. "
    "Explain the shipping fee for each order and the boundary condition. "
    "Do not modify files or use the network."
)


def _example_path(provider, example):
    directory = "00_quickstart" if example in ("basic", "tools") else PROVIDER_DIRS[provider]
    return COOKBOOK / directory / f"{provider}_{example}.py"


def _require_live(provider):
    if os.getenv(GATES[provider]) != "1":
        pytest.skip(f"Set {GATES[provider]}=1 with working SDK authentication")


def _fixture_digest():
    return {
        str(path.relative_to(COOKBOOK)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (COOKBOOK / "data" / "sample_project").rglob("*")
        if path.is_file()
    }


def test_shipping_project(tmp_path):
    script = COOKBOOK / "data" / "sample_project" / "shipping.py"
    result = subprocess.run([sys.executable, str(script)], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert result.stdout.splitlines() == ["small: $8", "boundary: $0", "large: $0"]
    fee = runpy.run_path(str(script))["shipping_fee"]
    assert fee(99) == 8 and fee(100) == 0 and fee(101) == 0
    with pytest.raises(ValueError, match="non-negative"):
        fee(-1)


@pytest.mark.parametrize("provider", GATES)
@pytest.mark.parametrize("example", ["basic", "native_sdk", "tools", "agentos"])
def test_example_exists(provider, example):
    assert _example_path(provider, example).is_file()


@pytest.mark.parametrize("provider", GATES)
@pytest.mark.parametrize("example", ["native_sdk", "basic", "tools"])
def test_live_harness_script(provider, example, tmp_path):
    _require_live(provider)
    before = _fixture_digest()
    command = [sys.executable, "-u", str(_example_path(provider, example))]
    tool_result_path = tmp_path / "run.json"
    if example == "tools":
        # Execute the actual main block and inspect the printer's returned result.
        command = [
            sys.executable,
            "-u",
            "-c",
            "import runpy, sys; from pathlib import Path; "
            "example = runpy.run_path(sys.argv[1], run_name='__main__'); "
            "Path(sys.argv[2]).write_text(example['result'].to_json())",
            str(_example_path(provider, example)),
            str(tool_result_path),
        ]
    result = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    (tmp_path / "output.log").write_text(result.stdout + result.stderr)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Status:" in result.stdout
    if example == "tools":
        assert "Tool Calls" in result.stdout
        assert ("Read(" if provider == "claude" else "shell(") in result.stdout
        run = json.loads(tool_result_path.read_text())
        assert run["status"] == "COMPLETED" and run["content"], run
        results = [str(tool.get("result", "")) for tool in run["tools"] if not tool.get("tool_call_error")]
        assert any("def shipping_fee" in value for value in results), results
        assert any("subtotal" in value and "boundary" in value for value in results), results
    assert _fixture_digest() == before, "The read-only exercise modified its fixture"


@contextmanager
def _server(provider, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, PORT=str(port), HARNESS_STATE_DIR=str(tmp_path / "state"))
    log_path = tmp_path / "server.log"
    with log_path.open("w") as log:
        process = subprocess.Popen(
            [sys.executable, "-u", str(_example_path(provider, "agentos"))],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=120, trust_env=False) as client:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    assert process.poll() is None, log_path.read_text()
                    try:
                        if client.get("/health", timeout=1).is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.1)
                else:
                    pytest.fail("AgentOS did not become healthy: " + log_path.read_text())
                yield client
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def _assert_stored_run(client, provider, session_id, run_id):
    response = client.get(f"/agents/{provider}-reviewer/runs/{run_id}", params={"session_id": session_id})
    response.raise_for_status()
    run = response.json()
    assert run["status"] == "COMPLETED", run
    assert run["content"], run
    assert run["tools"], run
    results = [str(tool.get("result", "")) for tool in run["tools"] if not tool.get("tool_call_error")]
    assert any("subtotal" in result for result in results), results
    return run


@pytest.mark.parametrize("provider", GATES)
def test_live_harness_agentos_http(provider, tmp_path):
    _require_live(provider)
    before = _fixture_digest()
    with _server(provider, tmp_path) as client:
        agents = client.get("/agents")
        agents.raise_for_status()
        assert any(agent["id"] == f"{provider}-reviewer" for agent in agents.json())

        session_id = str(uuid4())
        response = client.post(
            f"/agents/{provider}-reviewer/runs",
            data={"message": PROMPT, "session_id": session_id, "stream": "false"},
        )
        response.raise_for_status()
        result = response.json()
        assert result["status"] == "COMPLETED", result
        stored = _assert_stored_run(client, provider, session_id, result["run_id"])
        (tmp_path / "nonstream.json").write_text(json.dumps(stored, indent=2))

        # A fresh session makes both requests exercise tool execution independently.
        session_id = str(uuid4())
        events = []
        with client.stream(
            "POST",
            f"/agents/{provider}-reviewer/runs",
            data={"message": PROMPT, "session_id": session_id, "stream": "true"},
        ) as response:
            response.raise_for_status()
            assert "text/event-stream" in response.headers["content-type"]
            for line in response.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
        (tmp_path / "events.json").write_text(json.dumps(events, indent=2))
        names = [event.get("event") for event in events]
        assert "RunError" not in names and "RunCancelled" not in names, events
        assert names[0] == "RunStarted", events
        for name in ("RunContent", "ToolCallStarted", "ToolCallCompleted", "RunCompleted"):
            assert name in names, events
        run_id = events[0]["run_id"]
        assert all(event.get("run_id") == run_id for event in events), events
        stored = _assert_stored_run(client, provider, session_id, run_id)
        (tmp_path / "stream.json").write_text(json.dumps(stored, indent=2))
    assert _fixture_digest() == before, "The read-only API exercise modified its fixture"


@pytest.mark.asyncio
async def test_live_claude_native_options():
    """The native comparison's options can be reused directly by the Agno adapter."""
    _require_live("claude")
    from agno.agents.claude import ClaudeAgent
    from agno.run.base import RunStatus

    example = runpy.run_path(str(_example_path("claude", "native_sdk")))
    options = example["build_options"]()
    original = (options.resume, options.include_partial_messages, list(options.tools))
    agent = ClaudeAgent(id="claude-native-options", options=options)
    result = await asyncio.wait_for(agent.aprint_response(example["PROMPT"], stream=True), timeout=120)
    assert result.status == RunStatus.completed, result.content
    assert result.content
    assert (options.resume, options.include_partial_messages, options.tools) == original


@pytest.mark.asyncio
async def test_live_codex_native_options(tmp_path):
    """Native process options and named overrides work with an actual app-server."""
    _require_live("codex")
    from openai_codex import CodexConfig

    from agno.agents.codex import CodexAgent
    from agno.db.sqlite import SqliteDb
    from agno.run.base import RunStatus

    client_options = CodexConfig(client_name="agno_codex_dx", client_title="Agno Codex DX")
    agent = CodexAgent(
        id="codex-native-options",
        client_options=client_options,
        model=os.getenv("CODEX_MODEL", "gpt-5.6-luna"),
        sandbox_mode="read-only",
        approval_mode="deny_all",
        reasoning_effort="low",
        thread_options={"model": "invalid-model-overridden-by-named-setting", "ephemeral": True},
        turn_options={"model": "invalid-model-overridden-by-named-setting", "effort": "high"},
        db=SqliteDb(db_file=str(tmp_path / "options.db")),
    )
    result = await asyncio.wait_for(
        agent.arun("Reply with exactly CODEX_OPTIONS_OK", session_id="options"), timeout=120
    )
    (tmp_path / "run.json").write_text(result.to_json())
    assert result.status == RunStatus.completed, result.content
    assert "CODEX_OPTIONS_OK" in result.content
    assert agent._thread_ids == {}
    session = agent.db.get_session(session_id="options")
    assert "codex_thread_id" not in (session.session_data or {})
    assert client_options.client_name == "agno_codex_dx" and client_options.env is None
    assert agent.turn_options["effort"] == "high"
