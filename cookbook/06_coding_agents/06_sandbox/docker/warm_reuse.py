"""Compare a paused Docker container with a fresh generation.

The temporary counter runs only inside the container. Watch the file and
the process survive pause and resume. See README.md for setup.
"""

import os
import time
from uuid import uuid4

from agno.sandbox import SandboxError
from agno.sandbox.docker import DockerSandbox

# Publish complete counter values so reads never see a half-written file.
COUNTER = """
import time
from pathlib import Path
Path("notes.txt").write_text("Written before the pause")
for i in range(600):
    Path("next").write_text(str(i))
    Path("next").replace("ticks")
    time.sleep(0.1)
"""

if __name__ == "__main__":
    sandbox = DockerSandbox(
        image=os.getenv("AGNO_SANDBOX_IMAGE", "python:3.12-slim"),
        namespace="warm-reuse-" + uuid4().hex,
        memory_mb=256,
    )
    handle = sandbox.create("example", agent_id="coder")
    try:
        started = sandbox.exec(
            handle,
            ["sh", "-c", 'nohup python -c "$0" </dev/null >/dev/null 2>&1 &', COUNTER],
        )
        if started.exit_code:
            raise SystemExit("Could not start the counter inside Docker.")
        for _ in range(20):
            reading = sandbox.exec(handle, ["cat", "ticks"])
            if reading.exit_code == 0:
                break
            time.sleep(0.1)
        else:
            raise SystemExit(
                "No counter appeared. Check the container's Python installation."
            )

        sandbox.pause(handle)
        print("Counter before pause:", reading.stdout)
        try:
            sandbox.exec(handle, ["cat", "notes.txt"])
        except SandboxError as error:
            print("Command while paused:", error)
        try:
            sandbox.create("example", agent_id="coder")
        except SandboxError as error:
            print("Create while paused:", error)

        resumed = sandbox.resume(handle)
        print(
            "Resumed the same container:", resumed.provider_ref == handle.provider_ref
        )
        time.sleep(0.5)
        for name in ("notes.txt", "ticks"):
            value = sandbox.exec(resumed, ["cat", name])
            if value.exit_code:
                raise SystemExit(f"Could not read {name} after resume.")
            print(name, "after resume:", value.stdout)

        sandbox.stop(handle)
        try:
            sandbox.create("example", agent_id="coder")
        except SandboxError as error:
            print("Create after stop:", error)
    finally:
        sandbox.destroy(handle)

    fresh = sandbox.create("example", agent_id="coder", generation=2)
    try:
        found = sandbox.exec(fresh, ["test", "-f", "notes.txt"])
        print("Generation 2 has the previous note:", found.exit_code == 0)
    finally:
        sandbox.destroy(fresh)
