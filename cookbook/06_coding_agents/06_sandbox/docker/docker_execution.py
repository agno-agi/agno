"""Write a note and reopen it through the same Docker session.

Use a local Python image as described in README.md. No model credentials are needed.
"""

import os
from uuid import uuid4

from agno.sandbox.docker import DockerSandbox

if __name__ == "__main__":
    sandbox = DockerSandbox(
        image=os.environ.get("AGNO_SANDBOX_IMAGE", "python:3.12-slim"),
        namespace="cookbook-" + uuid4().hex,
        memory_mb=256,
    )
    handle = sandbox.create(session_id="example")
    try:
        result = sandbox.exec(
            handle,
            [
                "python",
                "-c",
                "from pathlib import Path; Path('hello.txt').write_text('hello')",
            ],
        )
        if result.exit_code:
            raise SystemExit(
                f"Could not write hello.txt inside Docker: {result.stderr}"
            )
        # The same identity retrieves the already running container.
        reopened = sandbox.create(session_id="example")
        print("Same computer:", reopened.provider_ref == handle.provider_ref)
        result = sandbox.exec(reopened, ["cat", "hello.txt"])
        if result.exit_code:
            raise SystemExit(f"Could not reopen hello.txt: {result.stderr}")
        print("hello.txt:", result.stdout)
    finally:
        sandbox.destroy(handle)
