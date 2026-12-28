"""Pause a Docker container between two Claude turns and inspect its native session.

Use the runtime image and credentials described in README.md. Both turns can
incur model charges. The runtime journal lives in the container until cleanup.
"""

import os
from uuid import uuid4

from agno.sandbox.client import SandboxRuntimeClient
from agno.sandbox.docker import DockerSandbox

if __name__ == "__main__":
    credentials = {
        key: os.environ[key]
        for key in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")
        if os.getenv(key)
    }
    if not credentials:
        raise SystemExit(
            "Export ANTHROPIC_API_KEY or CLAUDE_CODE_OAUTH_TOKEN for the container"
        )

    sandbox = DockerSandbox(
        image=os.environ.get("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="claude-runtime-" + uuid4().hex,
        network="isolated",
        # A host whose networks overlap the default range sets AGNO_SANDBOX_SUBNET to a free one.
        subnet=os.environ.get("AGNO_SANDBOX_SUBNET", "172.30.0.0/22"),
        memory_mb=1024,
        # The container serves the runtime over HTTP on a loopback-published port, so start and
        # poll are pooled requests instead of a docker exec each.
        runtime_port=8765,
    )
    runtime_config = {
        "model": "claude-sonnet-5-5",
        "permission_mode": "dontAsk",
        "tools": ["Read", "Write"],
        "allowed_tools": ["Read", "Write"],
        "strict_mcp_config": True,
        "setting_sources": [],
        "max_turns": 12,
    }
    client = SandboxRuntimeClient(sandbox)

    def run_turn(
        computer, number: int, prompt: str, native_id: str | None = None
    ) -> str:
        execution = client.start(
            computer,
            execution_id=f"turn-{number}",
            run_id=f"run-{number}",
            sdk="claude",
            input=prompt,
            config=runtime_config,
            native_session_id=native_id,
            execution_timeout=600,
        )
        result = None
        for page in client.pages(execution, timeout=600, poll_interval=0.5):
            for event in page.events:
                if event.get("event") == "ToolCallStarted":
                    print(f"  tool: {(event.get('tool') or {}).get('tool_name')}")
                elif event.get("event") == "RunContent" and event.get("content"):
                    print("  content:", str(event["content"]).strip()[:120])
            result = page.result
        if not result or result.get("type") != "execution_finished":
            raise SystemExit(f"Turn {number} ended without a runtime result.")
        run = result["run"]
        if run["status"] != "COMPLETED":
            raise SystemExit(f"Claude turn {number} ended with {run['status']}.")
        session = result["session"].get("session_data") or {}
        session_id = session.get("claude_sdk_session_id")
        if not session_id:
            raise SystemExit("No Claude session was recorded.")
        print(f"Turn {number}, Claude session {session_id}:", run.get("content"))
        return session_id

    computer = sandbox.create("example", agent_id="coder", env=credentials)
    try:
        print("Container:", computer.name)
        first = run_turn(
            computer,
            1,
            "Write release.txt with the line 'Ready for review'. Tell me its name.",
        )
        sandbox.pause(computer)
        print("Paused container:", computer.name)
        resumed = sandbox.resume(computer)
        print("Resumed container:", resumed.name)
        second = run_turn(
            resumed, 2, "Read the file you created and quote the line.", native_id=first
        )
        print("Same native session:", second == first)
    finally:
        sandbox.destroy(computer)
