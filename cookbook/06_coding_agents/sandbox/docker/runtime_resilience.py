"""Hand a running stream to a second client using the last journal cursor."""

import os
from contextlib import ExitStack
from uuid import uuid4

from agno.sandbox.base import SandboxError
from agno.sandbox.client import SandboxRuntimeClient
from agno.sandbox.docker import DockerSandbox


def main() -> None:
    sandbox = DockerSandbox(
        image=os.environ.get("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="handoff-" + uuid4().hex,
        network="isolated",
        subnet=os.environ.get("AGNO_SANDBOX_SUBNET", "172.30.0.0/22"),
        memory_mb=512,
        runtime_port=8765,
    )
    with ExitStack() as cleanup:
        cleanup.callback(sandbox.remove_network)
        computer = sandbox.create(
            session_id="example",
            agent_id="coder",
            env={"AGNO_SANDBOX_TEST_RUNTIME": "1"},
        )
        cleanup.callback(sandbox.destroy, computer)

        first = SandboxRuntimeClient(sandbox)
        execution = first.start(
            computer,
            execution_id="handoff",
            run_id="run-1",
            sdk="fixture",
            input="All steps complete.",
            config={"delay": 4.0, "steps": 8},
        )
        cursor = 0
        for page in first.pages(execution, timeout=30):
            for event in page.events:
                print("First reader:", event["content"])
            cursor = page.cursor
            if page.result is not None:
                if page.result["type"] != "execution_finished":
                    raise SandboxError(page.result["type"])
                print("The first reader received the entire turn.")
                return
            if page.events:
                break

        print("Resuming at cursor", cursor)
        second = SandboxRuntimeClient(sandbox)
        for page in second.pages(execution, cursor=cursor, timeout=30):
            for event in page.events:
                print("Second reader:", event["content"])
            if page.result is not None:
                if page.result["type"] != "execution_finished":
                    raise SandboxError(page.result["type"])
                print("Status:", page.result["run"]["status"])


if __name__ == "__main__":
    main()
