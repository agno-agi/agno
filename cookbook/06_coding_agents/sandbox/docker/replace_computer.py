"""Move a local Git project to a replacement container, then open its artifact offline.

The source repository and all Git and Python commands stay inside Docker.
Use the runtime image from ../build_image.py. No model credentials are required.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from agno.sandbox.base import SandboxHandle
from agno.sandbox.checkpoint import FileCheckpointStore
from agno.sandbox.docker import DockerCheckpointTransfer, DockerSandbox

# This program runs in the first container. No remote repository is involved.
PREPARE = r"""
from pathlib import Path
from subprocess import run

source = Path("/tmp/source")
source.mkdir()
(source / "app.py").write_text("def add(a, b): return 0\n")
(source / ".gitignore").write_text("ignored.txt\n__pycache__/\n")
run(["git","init","--quiet",str(source)], check=True)
run(["git","-C",str(source),"add","."], check=True)
run(["git","-C",str(source),"-c","user.name=Example","-c","user.email=example@example.invalid",
     "commit","--quiet","-m","Start a calculator"], check=True)
project = Path("/workspace/project")
run(["git","clone","--quiet",str(source),str(project)], check=True)
(project / "app.py").write_text(
    "def add(a, b):\n"
    "    '''\n"
    "    >>> add(2, 3)\n"
    "    5\n"
    "    '''\n"
    "    return a + b\n"
)
(project / "notes.txt").write_text("Review addition")
(project / "ignored.txt").write_text("Local draft")
from project.app import add
(project / "report.txt").write_text(f"Sum: {add(2, 3)}")
native = Path("/runtime/native/codex")
native.mkdir(parents=True,exist_ok=True)
(native / "thread.jsonl").write_text('{"topic":"addition"}\n')
(native / "auth.json").write_text("placeholder only")
"""


def command(provider: DockerSandbox, computer: SandboxHandle, *args: str) -> str:
    result = provider.exec(computer, list(args))
    if result.exit_code:
        raise SystemExit(
            f"{args[0]} failed in generation {computer.generation}: {result.stderr}"
        )
    return result.stdout.strip()


if __name__ == "__main__":
    sandbox = DockerSandbox(
        os.getenv("AGNO_SANDBOX_IMAGE", "agno-sandbox:local"),
        namespace="recovery-" + uuid4().hex,
        memory_mb=512,
    )
    check = ["python", "-m", "doctest", "-v", "project/app.py"]
    with TemporaryDirectory() as folder:
        store = FileCheckpointStore(Path(folder) / "objects")
        transfer = DockerCheckpointTransfer(sandbox, store)

        first = sandbox.create("example", agent_id="coder")
        try:
            command(sandbox, first, "python", "-c", PREPARE)
            print("Before replacement:", command(sandbox, first, *check))
            reference = transfer.capture(first, state={"topic": "addition"})
            print("Checkpoint:", reference.sha256[:12], reference.size, "bytes")
        finally:
            sandbox.destroy(first)

        second = sandbox.create("example", agent_id="coder", generation=2)
        try:
            state = transfer.restore(second, reference)
            print("Restored topic:", state["topic"])
            print(
                "Local changes:",
                command(
                    sandbox,
                    second,
                    "git",
                    "-C",
                    "project",
                    "status",
                    "--short",
                    "--ignored",
                ),
            )
            print("After replacement:", command(sandbox, second, *check))
        finally:
            sandbox.destroy(second)

        # Inspect the archive after both containers have gone.
        offline = Path(folder) / "offline"
        store.restore(reference, offline)
        print("Offline report:", (offline / "workspace/project/report.txt").read_text())
        print("Native files:", [f.name for f in (offline / "native/codex").iterdir()])
