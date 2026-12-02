"""Kill a timed-out command together with every process it started.

``subprocess.run(..., timeout=...)`` and ``Process.kill()`` signal the direct child
only. A command that starts its own workers -- pytest-xdist, ``npm``, a dev server,
``(cmd & wait)`` -- leaves those grandchildren running after the tool reports a
timeout: they keep CPU and ports, and on Python 3.11+ they also hold the stdout and
stderr pipes, so ``await proc.wait()`` blocks until the grandchild exits on its own.

Putting the child in its own process group (POSIX) or a new process group (Windows)
makes one call enough to take the whole tree down.
"""

import os
import signal
import subprocess
from typing import Any, Dict

POSIX = os.name == "posix"


def spawn_options() -> Dict[str, Any]:
    """Keyword arguments that start the child in its own process group."""
    if POSIX:
        return {"start_new_session": True}
    return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}


def kill_process_tree(pid: int) -> None:
    """Kill ``pid`` and everything it started.

    The group is signalled rather than the single pid, so a shell that already exited
    after spawning a worker still takes that worker with it. A pid that is already gone
    is not an error: the command may have finished while the timeout was being handled.
    """
    if POSIX:
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        return
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        capture_output=True,
        check=False,
    )
