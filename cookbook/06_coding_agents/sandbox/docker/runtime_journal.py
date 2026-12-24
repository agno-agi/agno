"""Recover a lost start acknowledgement by repeating the same execution ID."""

import os
from uuid import uuid4

from agno.sandbox.base import SandboxError, SandboxHandle
from agno.sandbox.client import RuntimeExecution, SandboxRuntimeClient
from agno.sandbox.docker import DockerSandbox


def start(client: SandboxRuntimeClient, computer: SandboxHandle) -> RuntimeExecution:
    return client.start(
        computer,
        execution_id="execution-1",
        run_id="run-1",
        sdk="fixture",
        input="hello",
    )


if __name__ == "__main__":
    sandbox = DockerSandbox(
        image=os.environ.get("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="journal-" + uuid4().hex,
        memory_mb=512,
    )
    computer = sandbox.create(
        session_id="example", agent_id="coder", env={"AGNO_SANDBOX_TEST_RUNTIME": "1"}
    )
    try:
        # Ignore the first acknowledgement, as if the connection closed.
        start(SandboxRuntimeClient(sandbox), computer)
        reader = SandboxRuntimeClient(sandbox)
        execution = start(reader, computer)
        result = reader.wait_result(execution, timeout=30)
        if result["type"] != "execution_finished":
            raise SandboxError(result["type"])
        print("Recovered reply:", result["run"]["content"])

        # The fixture appends one line each time it runs.
        record = sandbox.exec(computer, ["cat", "fixture-effects.txt"])
        if record.exit_code or record.timed_out or record.output_limited:
            raise SandboxError("Could not read the execution log.")
        print("Run IDs after two starts:", record.stdout.splitlines())
    finally:
        sandbox.destroy(computer)
