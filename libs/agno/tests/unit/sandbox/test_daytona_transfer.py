import asyncio
import gzip
import hashlib
import io
import os
import pwd
import stat
import tarfile
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from daytona_fakes import DaytonaTimeoutError, FakeDaytona, FakeService

from agno.sandbox.base import SandboxError
from agno.sandbox.checkpoint import CheckpointArchive, CheckpointRef, FileCheckpointStore, _discard
from agno.sandbox.daytona import DaytonaCheckpointTransfer
from agno.sandbox.transfer import DEFAULT_NATIVE_EXCLUSIONS, CheckpointTransfer

STATE = {"native_session_id": "abc", "turn": 3}
ACCOUNT = pwd.getpwuid(os.getuid())
RUNS_AS_ROOT = os.geteuid() == 0


class MaterializingStore:
    """A store with no root: archives exist only as bytes until a lease materializes them."""

    def __init__(self) -> None:
        self.blobs: Dict[str, bytes] = {}
        self.events: List[str] = []

    def add(self, data: bytes) -> CheckpointRef:
        digest = hashlib.sha256(data).hexdigest()
        self.blobs[digest] = data
        return CheckpointRef(digest, len(data))

    @asynccontextmanager
    async def aopen_archive(self, reference: CheckpointRef):
        data = self.blobs[reference.sha256]
        self.events.append("lease_open")
        path = Path(os.path.join(os.environ.get("TMPDIR", "/tmp"), f"lease-{reference.sha256[:12]}.tar"))
        path.write_bytes(data)
        try:
            yield path
        finally:
            path.unlink(missing_ok=True)
            self.events.append("lease_closed")


def make_source(base: Path) -> Path:
    source = base / "source"
    (source / "workspace" / "ro_dir").mkdir(parents=True)
    (source / "native" / "codex").mkdir(parents=True)
    files = {
        "workspace/a.txt": (b"a", 0o644),
        "workspace/read_only.txt": (b"r", 0o444),
        "workspace/run.sh": (b"#!/bin/sh\necho ran\n", 0o755),
        "workspace/ro_dir/inner.txt": (b"i", 0o644),
        "native/session.json": (b"{}", 0o600),
        "native/codex/auth.json": (b"secret", 0o600),
    }
    for name, (data, mode) in files.items():
        (source / name).write_bytes(data)
        (source / name).chmod(mode)
    (source / "workspace" / "link").symlink_to("a.txt")
    (source / "workspace" / "ro_dir").chmod(0o555)
    (source / "native").chmod(0o750)
    return source


def archive_bytes(base: Path, *, compress: bool = True) -> bytes:
    source = make_source(base)
    destination = base / "checkpoint.tar"
    try:
        CheckpointArchive(compress=compress).capture(
            {"workspace": source / "workspace", "native": source / "native"},
            destination,
            state=STATE,
            exclude=DEFAULT_NATIVE_EXCLUSIONS,
        )
    finally:
        _discard(source)
    return destination.read_bytes()


async def setup(tmp_path: Path, *, store: Any = None, guest_name: str = "guest", **overrides: Any) -> SimpleNamespace:
    """A guest laid out as the accepted layout: roots and scratch under a runtime directory, and a
    workspace link beside it standing in for /workspace."""
    guest = tmp_path / guest_name
    runtime = guest / "runtime"
    paths = {name: runtime / name for name in ("workspace", "native", "scratch")}
    for path in paths.values():
        path.mkdir(parents=True)
        # Where a directory's group is inherited, objects created in it follow the directory.
        os.chown(path, -1, ACCOUNT.pw_gid)
    link = guest / "workspace"
    link.symlink_to(paths["workspace"])
    store = store or MaterializingStore()
    ref = store.add(archive_bytes(tmp_path))
    service = FakeService()
    service.guest_env["AGNO_SANDBOX_RUNTIME_DIR"] = str(runtime)
    provider = FakeDaytona(service=service)
    handle = await provider.acreate("session")
    options = dict(
        workload_user=ACCOUNT.pw_name,
        workspace_root=str(paths["workspace"]),
        native_root=str(paths["native"]),
        scratch_dir=str(paths["scratch"]),
    )
    options.update(overrides)
    transfer = DaytonaCheckpointTransfer(provider, store, **options)
    transfer._runtime_workspace = str(link)
    return SimpleNamespace(
        transfer=transfer,
        provider=provider,
        service=service,
        handle=handle,
        ref=ref,
        store=store,
        link=link,
        runtime=runtime,
        **paths,
    )


def mode(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


@pytest.fixture(autouse=True)
def reopen_read_only_trees(tmp_path):
    yield
    _discard(tmp_path)


@pytest.mark.asyncio
async def test_restore_round_trip_preserves_modes_links_and_ownership(tmp_path):
    env = await setup(tmp_path)
    assert await env.transfer.arestore(env.handle, env.ref) == STATE
    workspace, native = env.workspace, env.native
    assert (workspace / "a.txt").read_bytes() == b"a" and (workspace / "ro_dir" / "inner.txt").read_bytes() == b"i"
    assert {name: mode(workspace / name) for name in ("a.txt", "read_only.txt", "run.sh", "ro_dir")} == {
        "a.txt": 0o644,
        "read_only.txt": 0o444,
        "run.sh": 0o755,
        "ro_dir": 0o555,
    }
    assert mode(native) == 0o750 and mode(native / "session.json") == 0o600
    assert os.readlink(workspace / "link") == "a.txt"
    assert not (native / "codex" / "auth.json").exists()
    for root in (workspace, native):
        for directory, names, files in os.walk(root):
            for entry in [directory] + [os.path.join(directory, name) for name in names + files]:
                info = os.lstat(entry)
                assert (info.st_uid, info.st_gid) == (ACCOUNT.pw_uid, ACCOUNT.pw_gid), entry
    assert os.listdir(env.scratch) == []
    assert env.service.count("stop") == 0


@pytest.mark.asyncio
@pytest.mark.skipif(RUNS_AS_ROOT, reason="root bypasses file permission checks")
async def test_restored_permissions_are_enforced_for_the_workload_identity(tmp_path):
    env = await setup(tmp_path)
    await env.transfer.arestore(env.handle, env.ref)
    with pytest.raises(PermissionError):
        (env.workspace / "read_only.txt").open("wb")
    with pytest.raises(PermissionError):
        (env.workspace / "ro_dir" / "new.txt").write_bytes(b"x")
    (env.workspace / "a.txt").write_bytes(b"changed")
    assert os.access(env.workspace / "run.sh", os.X_OK)


@pytest.mark.asyncio
async def test_a_second_restore_into_the_restored_generation_changes_nothing(tmp_path):
    env = await setup(tmp_path)
    await env.transfer.arestore(env.handle, env.ref)
    (env.workspace / "a.txt").write_bytes(b"edited after restore")
    with pytest.raises(SandboxError, match="empty, unused"):
        await env.transfer.arestore(env.handle, env.ref)
    assert (env.workspace / "a.txt").read_bytes() == b"edited after restore"
    # A refused restore touched nothing, so the healthy generation keeps running.
    assert env.service.count("stop") == 0 and os.listdir(env.scratch) == []


@pytest.mark.asyncio
async def test_a_non_empty_root_is_refused_without_touching_anything(tmp_path):
    env = await setup(tmp_path)
    (env.native / "leftover").write_bytes(b"x")
    with pytest.raises(SandboxError, match="empty, unused"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(env.native) == ["leftover"]
    assert env.service.count("stop") == 0 and os.listdir(env.scratch) == []


@pytest.mark.asyncio
@pytest.mark.skipif(RUNS_AS_ROOT, reason="needs a second account that is not the current one")
async def test_restore_refuses_to_run_as_the_wrong_account(tmp_path):
    env = await setup(tmp_path, workload_user="root")
    with pytest.raises(SandboxError, match="must run as the workload account"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and env.service.count("stop") == 0
    env = await setup(tmp_path / "other", workload_user="no-such-account-here")
    with pytest.raises(SandboxError):
        await env.transfer.arestore(env.handle, env.ref)
    assert env.service.count("stop") == 0


@pytest.mark.asyncio
@pytest.mark.skipif(RUNS_AS_ROOT, reason="root can chown to anything")
async def test_objects_in_the_wrong_group_are_refused_before_anything_is_installed(tmp_path):
    other = [gid for gid in os.getgroups() if gid != ACCOUNT.pw_gid]
    env = await setup(tmp_path)
    try:
        if not other:
            pytest.skip("the account has no second group")
        os.chown(env.scratch, -1, other[0])
        os.chmod(env.scratch, 0o2700)
    except PermissionError:
        pytest.skip("cannot assign a second group here")
    with pytest.raises(SandboxError, match="not owned"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(env.native) == []
    assert env.service.count("stop") == 0
    assert env.provider.get(env.handle.provider_ref).state == "running"


def refuse_rename_to(env, tmp_path, destination):
    """Make the guest's rename onto one root fail, as it does for a mount point or another filesystem."""
    hook = tmp_path / "hook"
    hook.mkdir()
    (hook / "sitecustomize.py").write_text(
        "import os\n"
        "_rename = os.rename\n"
        "def rename(source, destination, *args, **kwargs):\n"
        "    if str(destination) == os.environ['REFUSE_RENAME_TO']:\n"
        "        raise OSError(18, 'Invalid cross-device link')\n"
        "    return _rename(source, destination, *args, **kwargs)\n"
        "os.rename = rename\n"
    )
    env.service.guest_paths.append(str(hook))
    env.service.guest_env["REFUSE_RENAME_TO"] = str(destination)


@pytest.mark.asyncio
async def test_failure_of_the_first_root_is_a_refusal_that_leaves_the_sandbox_running(tmp_path):
    env = await setup(tmp_path)
    refuse_rename_to(env, tmp_path, env.workspace)
    with pytest.raises(SandboxError, match="workspace root"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(env.native) == []
    assert env.service.count("stop") == 0 and os.listdir(env.scratch) == []


@pytest.mark.asyncio
async def test_failure_between_the_two_roots_is_a_partial_restore(tmp_path):
    env = await setup(tmp_path)
    refuse_rename_to(env, tmp_path, env.native)
    with pytest.raises(SandboxError, match="partially"):
        await env.transfer.arestore(env.handle, env.ref)
    assert (env.workspace / "a.txt").exists() and os.listdir(env.native) == []
    assert env.service.count("stop") == 1 and os.listdir(env.scratch) == []
    # The generation is never presented as healthy again: it will not run commands.
    with pytest.raises(SandboxError, match="not running"):
        await env.provider.aexec(env.handle, ["ls"])


@pytest.mark.asyncio
async def test_a_guest_whose_state_disagrees_with_the_validated_archive_is_a_failed_restore(tmp_path):
    class Lying(CheckpointArchive):
        def validate(self, source):
            return {"other": 1}

    env = await setup(tmp_path, archive=Lying())
    with pytest.raises(SandboxError, match="state"):
        await env.transfer.arestore(env.handle, env.ref)
    assert env.service.count("stop") == 1


def tar_with(*members: tuple) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "build",
    [
        lambda good, plain: b"not an archive at all" * 100,
        lambda good, plain: good[: len(good) // 2],
        lambda good, plain: plain.rstrip(b"\0") + b"\0" * (-len(plain.rstrip(b"\0")) % 512),
        lambda good, plain: gzip.compress(tar_with(("../evil", b"x"))),
        lambda good, plain: gzip.compress(tar_with(("manifest.json", b"{}"), ("elsewhere/x", b"x"))),
    ],
    ids=["garbage", "truncated-gzip", "missing-end-marker", "traversal", "outside-roots"],
)
async def test_invalid_archives_are_refused_on_the_host_before_anything_is_uploaded(tmp_path, build):
    env = await setup(tmp_path)
    good = env.store.blobs[env.ref.sha256]
    (tmp_path / "plain").mkdir()
    ref = env.store.add(build(good, archive_bytes(tmp_path / "plain", compress=False)))
    with pytest.raises(SandboxError):
        await env.transfer.arestore(env.handle, ref)
    assert env.service.count("upload_file_stream") == 0 and env.service.count("exec") == 0
    assert env.service.count("delete_file") == 0 and env.service.count("upload_file") == 0
    assert env.service.count("stop") == 0 and os.listdir(env.workspace) == []


@pytest.mark.asyncio
async def test_a_restore_needs_a_running_owned_sandbox_and_uploads_nothing_otherwise(tmp_path):
    env = await setup(tmp_path)
    await env.provider.astop(env.handle)
    with pytest.raises(SandboxError, match="running"):
        await env.transfer.arestore(env.handle, env.ref)
    assert env.service.count("upload_file_stream") == 0


@pytest.mark.asyncio
async def test_a_failed_upload_leaves_the_roots_untouched_and_the_sandbox_running(tmp_path):
    env = await setup(tmp_path)
    env.service.fail("upload_file_stream", DaytonaTimeoutError("network"))
    with pytest.raises(SandboxError, match="upload"):
        await env.transfer.arestore(env.handle, env.ref)
    assert env.service.count("exec") == 0 and env.service.count("stop") == 0
    assert os.listdir(env.workspace) == [] and os.listdir(env.scratch) == []
    # Nothing was consumed, so the same restore succeeds afterwards.
    assert await env.transfer.arestore(env.handle, env.ref) == STATE


@pytest.mark.asyncio
async def test_a_lost_guest_reply_stops_the_sandbox_and_returns_no_state(tmp_path):
    env = await setup(tmp_path)
    env.service.fail("exec", DaytonaTimeoutError("reply lost"))
    with pytest.raises(SandboxError):
        await env.transfer.arestore(env.handle, env.ref)
    assert env.service.count("exec") == 1 and env.service.count("stop") == 1
    with pytest.raises(SandboxError, match="not running"):
        await env.provider.aexec(env.handle, ["ls"])


@pytest.mark.asyncio
async def test_cancellation_signals_the_upload_and_drains_it_before_the_lease_closes(tmp_path):
    env = await setup(tmp_path)
    events = env.store.events

    def hold_until_cancelled(cancel):
        events.append("upload_started")
        deadline = time.monotonic() + 5
        while not cancel.is_set() and time.monotonic() < deadline:
            time.sleep(0.01)
        events.append("upload_stopped" if cancel.is_set() else "upload_never_cancelled")

    env.service.hooks["upload_file_stream"] = hold_until_cancelled
    task = asyncio.create_task(env.transfer.arestore(env.handle, env.ref))
    while "upload_started" not in events:
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert events == ["lease_open", "upload_started", "upload_stopped", "lease_closed"]
    assert env.service.count("exec") == 0 and env.service.count("stop") == 0
    assert os.listdir(env.workspace) == [] and os.listdir(env.scratch) == []


@pytest.mark.asyncio
async def test_restore_works_with_a_file_backed_store_too(tmp_path):
    env = await setup(tmp_path)
    store = FileCheckpointStore(tmp_path / "store")
    source = tmp_path / "stored.tar"
    source.write_bytes(env.store.blobs[env.ref.sha256])
    env.transfer.store = store
    assert await env.transfer.arestore(env.handle, store.put(source)) == STATE


@pytest.mark.parametrize(
    "overrides",
    [
        {"workload_user": ""},
        {"workspace_root": "relative/path"},
        {"native_root": "/guest/../escape"},
        {"workspace_root": "/guest/ws/", "native_root": "/guest/ws"},
        {"native_root": "/guest/ws/inside"},
        {"scratch_dir": "/guest/ws/scratch"},
        {"scratch_dir": "/guest"},
        {"workspace_root": "/guest/a\x00b"},
    ],
)
def test_transfer_configuration_is_validated(overrides):
    options = dict(
        workload_user="agent", workspace_root="/guest/ws", native_root="/guest/native", scratch_dir="/guest/s"
    )
    options.update(overrides)
    with pytest.raises(ValueError):
        DaytonaCheckpointTransfer(FakeDaytona(service=FakeService()), MaterializingStore(), **options)


def test_sync_restore_wrapper_and_timeout_validation(tmp_path):
    env = asyncio.run(setup(tmp_path))
    assert env.transfer.restore(env.handle, env.ref) == STATE
    with pytest.raises(ValueError):
        DaytonaCheckpointTransfer(
            env.provider,
            env.store,
            workload_user="agent",
            workspace_root="/guest/ws",
            native_root="/guest/native",
            scratch_dir="/guest/s",
            restore_timeout=0,
        )


def test_capture_is_not_implemented_and_the_class_is_a_transfer(tmp_path):
    transfer = DaytonaCheckpointTransfer(
        FakeDaytona(service=FakeService()),
        MaterializingStore(),
        workload_user="agent",
        workspace_root="/guest/ws",
        native_root="/guest/native",
        scratch_dir="/guest/scratch",
    )
    assert isinstance(transfer, CheckpointTransfer)
    with pytest.raises(NotImplementedError, match="capture"):
        transfer.capture(None, state={})
    with pytest.raises(NotImplementedError, match="capture"):
        asyncio.run(transfer.acapture(None, state={}))


# Edge cases: refusals that must change nothing, partial installs, uploads and cleanup.


@pytest.mark.asyncio
async def test_a_store_that_cannot_open_the_archive_causes_no_remote_changes(tmp_path):
    env = await setup(tmp_path)
    env.store.blobs.clear()
    with pytest.raises(KeyError):
        await env.transfer.arestore(env.handle, env.ref)
    changed = [call for call in env.service.calls if call[0] not in ("get", "create")]
    assert changed == [] and env.store.events == []


@pytest.mark.asyncio
async def test_a_failed_request_staging_after_the_upload_leaves_no_archive_behind(tmp_path):
    env = await setup(tmp_path)
    env.service.fail("upload_file", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError, match="staging"):
        await env.transfer.arestore(env.handle, env.ref)
    assert env.service.count("exec") == 0 and env.service.count("stop") == 0
    assert os.listdir(env.scratch) == [] and os.listdir(env.workspace) == []


@pytest.mark.asyncio
async def test_a_short_transfer_is_refused_by_the_sandbox_and_changes_nothing(tmp_path):
    env = await setup(tmp_path)

    def cut_short(destination):
        data = Path(destination).read_bytes()
        Path(destination).write_bytes(data[: len(data) // 2])

    env.service.hooks["after_upload"] = cut_short
    with pytest.raises(SandboxError, match="refused"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(env.native) == [] and os.listdir(env.scratch) == []
    assert env.service.count("stop") == 0 and env.store.events == ["lease_open", "lease_closed"]
    env.service.hooks.clear()
    assert await env.transfer.arestore(env.handle, env.ref) == STATE


@pytest.mark.asyncio
@pytest.mark.parametrize("damage", ["missing", "symlink"])
async def test_a_root_that_is_missing_or_a_link_is_refused_without_following_it(tmp_path, damage):
    env = await setup(tmp_path)
    victim = tmp_path / "victim"
    victim.mkdir()
    env.native.rmdir()
    if damage == "symlink":
        env.native.symlink_to(victim)
    with pytest.raises(SandboxError, match="not a directory"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(victim) == [] and os.listdir(env.scratch) == []
    assert env.service.count("stop") == 0


@pytest.mark.asyncio
async def test_a_dangling_relative_link_restores_because_ownership_is_read_without_following(tmp_path):
    env = await setup(tmp_path)
    source = tmp_path / "linked"
    (source / "workspace").mkdir(parents=True)
    (source / "native").mkdir()
    (source / "workspace" / "dangling").symlink_to("missing.txt")
    archive = tmp_path / "linked.tar"
    CheckpointArchive().capture({"workspace": source / "workspace", "native": source / "native"}, archive, state=STATE)
    ref = env.store.add(archive.read_bytes())
    assert await env.transfer.arestore(env.handle, ref) == STATE
    assert os.readlink(env.workspace / "dangling") == "missing.txt" and not (env.workspace / "dangling").exists()


@pytest.mark.asyncio
async def test_a_failed_stop_after_a_partial_restore_does_not_hide_the_partial_install(tmp_path):
    env = await setup(tmp_path)
    refuse_rename_to(env, tmp_path, env.native)
    env.service.fail("stop", DaytonaTimeoutError("stop lost"))
    with pytest.raises(SandboxError) as caught:
        await env.transfer.arestore(env.handle, env.ref)
    assert "partially restored" in str(caught.value) and "stopping the sandbox also failed" in str(caught.value)
    assert (env.workspace / "a.txt").exists() and env.provider.get(env.handle.provider_ref).state == "running"


@pytest.mark.asyncio
async def test_cancelling_while_the_sandbox_restores_stops_it_and_returns_no_state(tmp_path):
    env = await setup(tmp_path)
    release = threading.Event()
    env.service.exec_override = lambda command: (release.wait(5), SimpleNamespace(exit_code=0, result=""))[1]
    task = asyncio.create_task(env.transfer.arestore(env.handle, env.ref))
    while env.service.count("exec") == 0:
        await asyncio.sleep(0.01)
    task.cancel()
    asyncio.get_running_loop().call_later(0.05, release.set)
    with pytest.raises(asyncio.CancelledError):
        await task
    assert env.service.count("exec") == 1 and env.service.count("stop") == 1
    assert env.store.events == ["lease_open", "lease_closed"]


@pytest.mark.asyncio
async def test_roots_with_spaces_and_quotes_restore_inside_the_test_directory(tmp_path):
    env = await setup(tmp_path, guest_name="my guest 'dir' \"x\"")
    assert await env.transfer.arestore(env.handle, env.ref) == STATE
    assert (env.workspace / "a.txt").read_bytes() == b"a" and "my guest" in str(env.workspace)


@pytest.mark.asyncio
@pytest.mark.skipif(RUNS_AS_ROOT, reason="root bypasses file permission checks")
async def test_a_planted_link_where_the_staging_tree_goes_is_not_followed_or_modified(tmp_path, monkeypatch):
    from agno.sandbox.daytona import transfer as transfer_module

    env = await setup(tmp_path)
    victim = tmp_path / "victim"
    (victim / "inner").mkdir(parents=True)
    (victim / "inner").chmod(0o500)
    (env.scratch / "fixedtoken0000.tree").symlink_to(victim)
    monkeypatch.setattr(transfer_module.secrets, "token_hex", lambda n: "fixedtoken0000"[: n * 2 if n < 8 else 14])
    with pytest.raises(SandboxError, match="refused"):
        await env.transfer.arestore(env.handle, env.ref)
    assert mode(victim / "inner") == 0o500 and os.listdir(env.workspace) == []


def patch_guest_os(env, tmp_path, name, source, **variables):
    """Run the fake guest's commands with a sitecustomize that changes what the restore observes."""
    hook = tmp_path / name
    hook.mkdir()
    (hook / "sitecustomize.py").write_text(source)
    env.service.guest_paths.append(str(hook))
    env.service.guest_env.update(variables)


# Reports another device for a path and its parent: a simulation, since no second filesystem exists here.
OTHER_DEVICE = """
import os
_stat = os.stat
def stat(path, *args, **kwargs):
    result = _stat(path, *args, **kwargs)
    target = os.environ['OTHER_DEVICE_AT']
    if str(path) in (target, os.path.dirname(target)):
        fields = list(result)
        fields[2] += 1
        return os.stat_result(fields)
    return result
os.stat = stat
"""

# Makes only os.path.ismount see a device change between a path and its parent: a simulated mount point.
MOUNT_POINT = """
import os
_lstat = os.lstat
def lstat(path, *args, **kwargs):
    result = _lstat(path, *args, **kwargs)
    if str(path) == os.environ['MOUNT_POINT_AT']:
        fields = list(result)
        fields[2] += 1
        return os.stat_result(fields)
    return result
os.lstat = lstat
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("root", ["workspace", "native"])
@pytest.mark.parametrize(
    "hook,variable,reason",
    [(OTHER_DEVICE, "OTHER_DEVICE_AT", "another filesystem"), (MOUNT_POINT, "MOUNT_POINT_AT", "mount point")],
    ids=["other-filesystem", "mount-point"],
)
async def test_a_root_that_cannot_be_replaced_is_refused_before_either_root_is_installed(
    tmp_path, root, hook, variable, reason
):
    # The native root gets a parent of its own, so a device change reported for one root's parent
    # cannot also reach the other root.
    nested = tmp_path / "guest" / "nest" / "native"
    nested.mkdir(parents=True)
    os.chown(nested, -1, ACCOUNT.pw_gid)
    env = await setup(tmp_path, native_root=str(nested))
    env.native = nested
    env.service.guest_env["AGNO_SANDBOX_RUNTIME_DIR"] = str(nested.parent)
    patch_guest_os(env, tmp_path, "hook", hook, **{variable: str(getattr(env, root))})
    with pytest.raises(SandboxError, match=f"refused.*{root} root.*{reason}"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(env.native) == []
    assert env.service.count("stop") == 0 and os.listdir(env.scratch) == []
    assert env.provider.get(env.handle.provider_ref).state == "running"
    assert env.store.events == ["lease_open", "lease_closed"]
    # Once the condition is gone the same restore succeeds and leaves nothing behind.
    env.service.guest_paths.clear()
    env.service.guest_env.clear()
    env.service.guest_env["AGNO_SANDBOX_RUNTIME_DIR"] = str(nested.parent)
    assert await env.transfer.arestore(env.handle, env.ref) == STATE
    assert (env.workspace / "a.txt").read_bytes() == b"a" and os.listdir(env.scratch) == []


@pytest.mark.asyncio
@pytest.mark.skipif(RUNS_AS_ROOT, reason="root bypasses directory permissions, so the check cannot be shown with them")
async def test_a_second_root_whose_parent_cannot_be_written_is_refused_before_the_first_is_installed(tmp_path):
    guarded = tmp_path / "guest" / "guarded"
    (guarded / "native").mkdir(parents=True)
    env = await setup(tmp_path, native_root=str(guarded / "native"))
    env.service.guest_env["AGNO_SANDBOX_RUNTIME_DIR"] = str(guarded)
    guarded.chmod(0o555)
    try:
        with pytest.raises(SandboxError, match="refused.*native root.*parent"):
            await env.transfer.arestore(env.handle, env.ref)
        assert os.listdir(env.workspace) == [] and os.listdir(guarded / "native") == []
        assert env.service.count("stop") == 0 and os.listdir(env.scratch) == []
    finally:
        guarded.chmod(0o755)
    assert await env.transfer.arestore(env.handle, env.ref) == STATE
    assert (guarded / "native" / "session.json").exists()


@pytest.mark.asyncio
async def test_a_root_filled_while_the_archive_uploads_is_refused_untouched(tmp_path):
    env = await setup(tmp_path)

    def fill_native_during_upload(destination):
        (env.native / "late").write_bytes(b"x")

    env.service.hooks["after_upload"] = fill_native_during_upload
    with pytest.raises(SandboxError, match="refused"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(env.native) == ["late"]
    assert env.service.count("stop") == 0


@pytest.mark.asyncio
async def test_restored_data_is_reachable_through_the_workspace_link_and_the_runtime_native_path(tmp_path):
    env = await setup(tmp_path)
    await env.transfer.arestore(env.handle, env.ref)
    assert (env.link / "a.txt").read_bytes() == b"a"
    (env.link / "written.txt").write_bytes(b"w")
    assert (env.workspace / "written.txt").read_bytes() == b"w"
    assert env.native == env.runtime / "native" and (env.runtime / "native" / "session.json").read_bytes() == b"{}"
    assert os.path.islink(env.link) and os.readlink(env.link) == str(env.workspace)


@pytest.mark.asyncio
async def test_a_native_root_that_is_not_the_runtime_native_directory_is_refused(tmp_path):
    other = tmp_path / "guest" / "elsewhere"
    other.mkdir(parents=True)
    os.chown(other, -1, ACCOUNT.pw_gid)
    env = await setup(tmp_path, native_root=str(other))
    with pytest.raises(SandboxError, match="runtime"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(other) == [] and os.listdir(env.scratch) == []
    assert env.service.count("stop") == 0


@pytest.mark.asyncio
async def test_an_environment_override_that_moves_the_runtime_directory_is_not_followed(tmp_path):
    env = await setup(tmp_path)
    moved = tmp_path / "guest" / "moved"
    (moved / "native").mkdir(parents=True)
    env.service.guest_env["AGNO_SANDBOX_RUNTIME_DIR"] = str(moved)
    with pytest.raises(SandboxError, match="runtime"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.native) == [] and os.listdir(env.workspace) == [] and os.listdir(moved / "native") == []
    assert env.service.count("stop") == 0


@pytest.mark.asyncio
async def test_a_workspace_link_that_points_elsewhere_or_is_missing_is_refused(tmp_path):
    env = await setup(tmp_path)
    env.link.unlink()
    (tmp_path / "guest" / "decoy").mkdir()
    env.link.symlink_to(tmp_path / "guest" / "decoy")
    with pytest.raises(SandboxError, match="workspace"):
        await env.transfer.arestore(env.handle, env.ref)
    env.link.unlink()
    with pytest.raises(SandboxError, match="workspace"):
        await env.transfer.arestore(env.handle, env.ref)
    env.link.mkdir()
    with pytest.raises(SandboxError, match="workspace"):
        await env.transfer.arestore(env.handle, env.ref)
    assert os.listdir(env.workspace) == [] and os.listdir(env.native) == [] and os.listdir(env.scratch) == []
    assert env.service.count("stop") == 0


@pytest.mark.asyncio
async def test_the_runtime_workspace_itself_may_be_the_root(tmp_path):
    env = await setup(tmp_path)
    env.link.unlink()
    env.link.mkdir()
    os.chown(env.link, -1, ACCOUNT.pw_gid)
    env.transfer.workspace_root = str(env.link)
    await env.transfer.arestore(env.handle, env.ref)
    assert (env.link / "a.txt").read_bytes() == b"a" and not os.path.islink(env.link)


# Simulates the workspace link being re-pointed between the checks and the end of the install.
RETARGET_LINK = """
import os
_rename = os.rename
def rename(source, destination, *args, **kwargs):
    _rename(source, destination, *args, **kwargs)
    if str(destination) == os.environ['RETARGET_AFTER']:
        os.unlink(os.environ['RETARGET_LINK'])
        os.symlink(os.environ['RETARGET_TO'], os.environ['RETARGET_LINK'])
os.rename = rename
"""


@pytest.mark.asyncio
async def test_a_workspace_link_that_stops_resolving_to_the_root_after_install_is_a_partial_restore(tmp_path):
    env = await setup(tmp_path)
    decoy = tmp_path / "guest" / "decoy"
    decoy.mkdir()
    patch_guest_os(
        env,
        tmp_path,
        "hook",
        RETARGET_LINK,
        RETARGET_AFTER=str(env.native),
        RETARGET_LINK=str(env.link),
        RETARGET_TO=str(decoy),
    )
    with pytest.raises(SandboxError, match="partially restored"):
        await env.transfer.arestore(env.handle, env.ref)
    assert env.service.count("stop") == 1
