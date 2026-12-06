"""Checkpoint restore into a Daytona sandbox."""

import asyncio
import json
import math
import secrets
import threading
from contextlib import suppress
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Optional, Sequence

from agno.sandbox.base import SandboxError, SandboxHandle, _sync
from agno.sandbox.checkpoint import CheckpointArchive, CheckpointRef, CheckpointStore, _drain
from agno.sandbox.daytona.sandbox import DaytonaSandbox
from agno.sandbox.transfer import DEFAULT_NATIVE_EXCLUSIONS

# Exit code of an in-sandbox restore that changed nothing outside scratch; any other failure may
# have installed one root and not the other.
_REFUSED = 10

# Runs inside the sandbox as the workload account, with the same ``agno`` the host uses.
_RESTORE = r"""
import json, os, pwd, stat, sys
from pathlib import Path
from agno.sandbox.checkpoint import CheckpointArchive, CheckpointLimits, _discard

REFUSED, PARTIAL = 10, 11
user, workspace, native, scratch, archive, token, link = sys.argv[1:8]
limits = CheckpointLimits(*map(int, sys.argv[8:11]))
tree = Path(scratch) / (token + ".tree")


def stop(code, message):
    print(message, file=sys.stderr)
    raise SystemExit(code)


def plain_directory(path):
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def occupied(path):
    with os.scandir(path) as entries:
        return any(True for _ in entries)


def layout_refusal():
    # The roots must be where the runtime reads: its native directory, and the workspace it runs in.
    expected = os.path.join(os.environ.get("AGNO_SANDBOX_RUNTIME_DIR", "/runtime"), "native")
    if native != expected:
        return "the native root must be the runtime's native directory " + expected
    if workspace != link:
        try:
            target = os.readlink(link)
        except OSError:
            return link + " is neither the workspace root nor a link to it"
        if target != workspace:
            return link + " links to " + target + ", not to the workspace root"
    return None


def obstacle(source, destination):
    # Why renaming source over destination would be refused, found before either root is touched.
    parent = os.path.dirname(destination)
    if not plain_directory(destination) or occupied(destination):
        return "it is no longer an empty directory"
    if os.path.ismount(destination):
        return "it is a mount point"
    if not os.stat(source).st_dev == os.stat(destination).st_dev == os.stat(parent).st_dev:
        return "it is on another filesystem than scratch"
    if not os.access(parent, os.W_OK | os.X_OK) or not os.access(os.path.dirname(source), os.W_OK | os.X_OK):
        return "the account cannot write the parent directory it needs"
    return None


try:
    try:
        account = pwd.getpwnam(user)
        if (os.geteuid(), os.getegid()) != (account.pw_uid, account.pw_gid):
            stop(REFUSED, "Restore must run as the workload account with its primary group")
        reason = layout_refusal()
        if reason:
            stop(REFUSED, "Restore layout does not match the runtime: " + reason)
        for path in (scratch, workspace, native):
            if not plain_directory(path):
                stop(REFUSED, path + " is not a directory")
        if occupied(workspace) or occupied(native):
            stop(REFUSED, "Restore requires an empty, unused generation")
        state = CheckpointArchive(limits).restore(Path(archive), tree)
        for directory, names, files in os.walk(tree):
            for entry in [directory] + [os.path.join(directory, name) for name in names + files]:
                info = os.lstat(entry)
                if (info.st_uid, info.st_gid) != (account.pw_uid, account.pw_gid):
                    stop(REFUSED, entry + " is not owned by the workload account")
        for name, destination in (("workspace", workspace), ("native", native)):
            reason = obstacle(str(tree / name), destination)
            if reason:
                stop(REFUSED, "Cannot replace the " + name + " root: " + reason)
    except Exception as error:
        stop(REFUSED, type(error).__name__ + ": " + str(error))
    try:
        os.rename(tree / "workspace", workspace)
    except OSError as error:
        stop(REFUSED, "Cannot replace the workspace root: " + str(error))
    try:
        os.rename(tree / "native", native)
    except OSError as error:
        stop(PARTIAL, "Cannot replace the native root: " + str(error))
    if os.path.realpath(link) != os.path.realpath(workspace):
        stop(PARTIAL, link + " no longer resolves to the workspace root")
    print(json.dumps({"state": state}))
finally:
    if not os.path.islink(tree):
        _discard(tree)
    try:
        os.unlink(archive)
    except OSError:
        pass
"""


def _absolute(value: str) -> PurePosixPath:
    if not isinstance(value, str):
        raise ValueError("Checkpoint paths must be strings")
    path = PurePosixPath(value)
    if "\x00" in value or not path.is_absolute() or str(path) != value or ".." in path.parts or len(path.parts) < 2:
        raise ValueError("Checkpoint paths must be normalized absolute paths below the filesystem root")
    return path


def _related(first: PurePosixPath, second: PurePosixPath) -> bool:
    return first == second or first in second.parents or second in first.parents


class DaytonaCheckpointTransfer:
    """Restore a stored checkpoint into a fresh Daytona sandbox; capture is not implemented.

    The archive is checked on the host, streamed into ``scratch_dir`` inside the sandbox, and
    restored there by the unmodified shared archive code running as ``workload_user``, which must
    be the account the sandbox runs commands as. The two roots must be empty directories that the
    account can replace by rename within the filesystem of ``scratch_dir``; before installing
    anything both are checked for that (still empty, not a mount point, same filesystem as scratch,
    parents writable), so a volume mounted at a root fails the restore. Nothing is copied as a
    fallback, and ownership is never repaired: objects not owned by the account's uid and primary
    group fail the restore.

    The roots follow the layout the shared runtime reads. It runs agents with a working directory of
    ``/workspace`` and keeps native state in ``<AGNO_SANDBOX_RUNTIME_DIR, default /runtime>/native``.
    The prepared image provides, owned by the workload account with mode 0700 and on one filesystem:
    ``/runtime/workspace`` (``workspace_root``), ``/runtime/native`` (``native_root``), a scratch
    directory under ``/runtime`` outside both roots, and ``/workspace`` as a link to
    ``/runtime/workspace``. The restore checks inside the sandbox that ``native_root`` equals the
    runtime's native directory (so an environment override that moves the runtime directory is
    refused, not followed) and that ``/workspace`` is the workspace root or a link to exactly it
    (it can be the root itself only if its parent is writable by the account); a mismatch is a
    refusal. Bind mounts, ACLs and sticky directories are not detected, races are not prevented
    (a workspace link re-pointed during the install is reported as partial), and a rename that still
    fails after the first root was installed is a partial restore.

    A restore refused before it changes anything leaves the sandbox running. Any other failure,
    including a lost reply, may have installed one root and not the other, so the sandbox is
    stopped and no state is returned. The caller must own the generation: nothing here locks it,
    and ``scratch_dir`` must not be writable by other processes while a restore runs.
    The sandbox image must carry the same ``agno`` version as the host.
    """

    _runtime_workspace = "/workspace"

    def __init__(
        self,
        provider: DaytonaSandbox,
        store: CheckpointStore,
        *,
        workload_user: str,
        workspace_root: str,
        native_root: str,
        scratch_dir: str,
        archive: Optional[CheckpointArchive] = None,
        restore_timeout: float = 600,
    ) -> None:
        if not isinstance(workload_user, str) or not workload_user or any(c in workload_user for c in "\x00:/ \n"):
            raise ValueError("Workload user must be an account name")
        workspace, native, scratch = (_absolute(value) for value in (workspace_root, native_root, scratch_dir))
        if _related(workspace, native) or _related(workspace, scratch) or _related(native, scratch):
            raise ValueError("Workspace root, native root and scratch directory must be separate, unnested paths")
        self.provider, self.store = provider, store
        self.workload_user = workload_user
        self.workspace_root, self.native_root, self.scratch_dir = workspace_root, native_root, scratch_dir
        if not math.isfinite(restore_timeout) or restore_timeout <= 0:
            raise ValueError("Restore timeout must be a positive number of seconds")
        self.archive = archive or CheckpointArchive()
        self.restore_timeout = restore_timeout

    async def acapture(
        self, handle: SandboxHandle, *, state: Mapping[str, Any], exclude: Sequence[str] = DEFAULT_NATIVE_EXCLUSIONS
    ) -> CheckpointRef:
        raise NotImplementedError("Daytona capture is not implemented: it needs a defined way to quiesce writers")

    def capture(
        self, handle: SandboxHandle, *, state: Mapping[str, Any], exclude: Sequence[str] = DEFAULT_NATIVE_EXCLUSIONS
    ) -> CheckpointRef:
        raise NotImplementedError("Daytona capture is not implemented: it needs a defined way to quiesce writers")

    def _upload(self, sandbox: Any, source: Path, remote: str, cancel: Any) -> None:
        with source.open("rb") as stream:
            sandbox.fs.upload_file_stream(stream, remote, 600, None, cancel)

    async def _send(self, sandbox: Any, source: Path, remote: str) -> None:
        """Upload a leased archive; on cancellation, signal the transfer and wait for its worker."""
        cancel = threading.Event()
        task = asyncio.create_task(asyncio.to_thread(self._upload, sandbox, source, remote, cancel))
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as cancelled:
            cancel.set()
            failure = await _drain(task)
            if failure is not None:
                raise cancelled from failure
            raise
        except Exception as error:
            raise SandboxError(f"Checkpoint upload failed: {type(error).__name__}: {error}"[:500]) from error

    async def arestore(self, handle: SandboxHandle, reference: CheckpointRef) -> Mapping[str, Any]:
        sandbox, current = await self.provider._owned(handle)
        if current is None or current.state != "running":
            raise SandboxError("Checkpoint restore requires a running, owned sandbox")
        limits = self.archive.limits
        token = secrets.token_hex(8)
        remote = f"{self.scratch_dir}/{token}.tar"
        async with self.store.aopen_archive(reference) as checkpoint:
            state = await self.archive.avalidate(checkpoint)
            try:
                await self._send(sandbox, checkpoint, remote)
            except BaseException:
                # Nothing outside scratch has changed; drop the partial upload.
                with suppress(Exception):
                    await asyncio.to_thread(sandbox.fs.delete_file, remote)
                raise
        try:
            result = await self.provider.aexec(
                handle,
                [
                    "python",
                    "-I",
                    "-c",
                    _RESTORE,
                    self.workload_user,
                    self.workspace_root,
                    self.native_root,
                    self.scratch_dir,
                    remote,
                    token,
                    self._runtime_workspace,
                    str(limits.max_bytes),
                    str(limits.max_entries),
                    str(limits.max_manifest_bytes),
                ],
                timeout=self.restore_timeout,
                max_output_bytes=4 * 1024 * 1024,
            )
        except SandboxError:
            # The sandbox may never have run the restore (for example its request could not be staged),
            # so the archive would stay behind; once it did run, it removes the file itself.
            with suppress(Exception):
                await asyncio.to_thread(sandbox.fs.delete_file, remote)
            raise
        if result.exit_code == _REFUSED and not result.timed_out and not result.output_limited:
            raise SandboxError("Checkpoint restore refused: " + result.stderr[-500:].strip())
        if result.exit_code or result.timed_out or result.output_limited:
            raise await self.provider._uncertain(
                handle,
                "Checkpoint restore failed and the sandbox may be partially restored: " + result.stderr[-500:],
                True,
            )
        try:
            restored = json.loads(result.stdout)["state"]
        except (ValueError, KeyError, TypeError) as error:
            raise await self.provider._uncertain(
                handle, "Checkpoint restore returned an invalid reply", True
            ) from error
        if restored != state:
            raise await self.provider._uncertain(handle, "Restored state does not match the validated checkpoint", True)
        return state

    def restore(self, handle: SandboxHandle, reference: CheckpointRef) -> Mapping[str, Any]:
        return _sync(self.arestore(handle, reference))
