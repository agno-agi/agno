"""Compare a restored Claude session with a missing transcript.

Only generation 1 creates a checkpoint. Generations 2 and 5 restore it.
Generation 3 starts without a transcript and without an expected session ID.
Generation 4 asks for the original session without restoring it first.
Expect four paid turns. See README.md for Docker and credential setup.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.client import SandboxRuntimeClient
from agno.sandbox.docker import DockerCheckpointTransfer, DockerSandbox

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

    config = {
        "model": "claude-sonnet-5-5",
        "tools": [],
        "setting_sources": [],
        "strict_mcp_config": True,
        "max_turns": 2,
    }
    sandbox = DockerSandbox(
        image=os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="native-recovery-" + uuid4().hex,
        network="isolated",
        subnet=os.getenv("AGNO_SANDBOX_SUBNET", "172.30.0.0/22"),
        memory_mb=1024,
    )
    client = SandboxRuntimeClient(sandbox)
    recall = "Which fruit did I ask you to remember? Reply with its name, or NONE."
    with TemporaryDirectory() as folder:
        transfer = DockerCheckpointTransfer(sandbox, FileCheckpointStore(Path(folder)))
        reference = None
        native_id: str | None = None
        for generation in range(1, 6):
            computer = sandbox.create(
                "example", agent_id="coder", generation=generation, env=credentials
            )
            try:
                if generation in (2, 5) and reference is not None:
                    transfer.restore(computer, reference)
                    print("Restored checkpoint:", reference.sha256[:12])
                expected = native_id if generation in (2, 4, 5) else None
                print(f"Generation {generation}, expected session:", expected)
                execution = client.start(
                    computer,
                    execution_id=f"turn-{generation}",
                    run_id=f"run-{generation}",
                    sdk="claude",
                    input="Remember the fruit pineapple. Reply OK."
                    if generation == 1
                    else recall,
                    config=config,
                    native_session_id=expected,
                    execution_timeout=240,
                )
                result = client.wait_result(execution, timeout=250)
                if generation == 4:
                    # The missing transcript must stop the request before it reaches Claude.
                    if result.get("reason") != "native_state_missing":
                        raise SystemExit(
                            "Expected the runtime to refuse missing native state."
                        )
                    print("Runtime refused the turn:", result["reason"])
                    continue
                if (
                    result.get("type") != "execution_finished"
                    or result["run"]["status"] != "COMPLETED"
                ):
                    raise SystemExit(
                        f"Turn {generation} failed. Check the Docker runtime and credentials."
                    )
                session_id = (result["session"].get("session_data") or {}).get(
                    "claude_sdk_session_id"
                )
                if not session_id:
                    raise SystemExit("The runtime did not record a Claude session.")
                print(
                    "Actual session:",
                    session_id,
                    "Answer:",
                    result["run"].get("content"),
                )
                if generation == 1:
                    native_id = session_id
                    reference = transfer.capture(
                        computer, state={"claude_sdk_session_id": native_id}
                    )
                else:
                    print("Original conversation:", session_id == native_id)
            finally:
                sandbox.destroy(computer)
