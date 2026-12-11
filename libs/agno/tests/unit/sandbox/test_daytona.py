import asyncio
import json
import subprocess
import sys
import threading
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from daytona_fakes import (
    DaytonaAuthenticationError,
    DaytonaBadRequestError,
    DaytonaConflictError,
    DaytonaFileNotFoundError,
    DaytonaForbiddenError,
    DaytonaRateLimitError,
    DaytonaTimeoutError,
    DaytonaUnprocessableEntityError,
    FakeDaytona,
    FakeService,
    FakeState,
)

from agno.sandbox.base import SandboxError
from agno.sandbox.client import SandboxRuntimeClient
from agno.sandbox.daytona import DaytonaSandbox


def provider(service=None, **kwargs):
    return FakeDaytona(service=service or FakeService(), **kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"snapshot": ""},
        {"snapshot": "s\x00"},
        {"namespace": ""},
        {"os_user": ""},
        {"cpus": 0},
        {"cpus": True},
        {"memory_gb": "4"},
        {"disk_gb": -1},
        {"ttl_minutes": 0},
        {"ttl_minutes": 1.5},
        {"auto_delete_interval": True},
        {"block_network": "yes"},
        {"api_url": ""},
    ],
)
def test_invalid_configuration_is_rejected_before_any_client_exists(kwargs):
    kwargs.setdefault("snapshot", "snap")
    with pytest.raises(ValueError):
        DaytonaSandbox(**kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs",
    [
        {"session_id": ""},
        {"session_id": "s", "agent_id": ""},
        {"session_id": "s", "generation": 0},
        {"session_id": "s", "generation": True},
        {"session_id": "s", "env": {"A=B": "x"}},
    ],
)
async def test_invalid_create_arguments_are_rejected_before_daytona(kwargs):
    sandbox = provider()
    with pytest.raises(ValueError):
        await sandbox.acreate(**kwargs)
    assert sandbox.service.calls == [] and sandbox.clients_built == 0


def test_importing_the_package_does_not_import_the_sdk():
    code = "import sys, agno.sandbox.daytona; print('daytona' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout == "False\n"


def test_missing_sdk_is_reported_at_first_use(monkeypatch):
    monkeypatch.setitem(sys.modules, "daytona", None)
    with pytest.raises(ImportError, match="daytona"):
        DaytonaSandbox("snap")._sdk()


def test_equal_configuration_has_equal_digest_and_any_change_differs():
    base = DaytonaSandbox("snap", cpus=2)._digest("s", None, 1, {})
    assert base == DaytonaSandbox("snap", cpus=2)._digest("s", None, 1, {})
    for changed in (
        DaytonaSandbox("other", cpus=2)._digest("s", None, 1, {}),
        DaytonaSandbox("snap", cpus=2, block_network=False)._digest("s", None, 1, {}),
        DaytonaSandbox("snap", cpus=2, ttl_minutes=5)._digest("s", None, 1, {}),
        DaytonaSandbox("snap", cpus=2, auto_delete_interval=0)._digest("s", None, 1, {}),
        DaytonaSandbox("snap", cpus=3)._digest("s", None, 1, {}),
        DaytonaSandbox("snap", cpus=2)._digest("s", None, 2, {}),
        DaytonaSandbox("snap", cpus=2)._digest("s", None, 1, {"A": "1"}),
    ):
        assert changed != base


@pytest.mark.asyncio
async def test_create_returns_a_running_owned_handle_and_reuses_it():
    sandbox = provider(os_user="agent", cpus=2, memory_gb=4, disk_gb=8)
    first = await sandbox.acreate("session", agent_id="agent", generation=2, env={"A": "1"})
    second = await sandbox.acreate("session", agent_id="agent", generation=2, env={"A": "1"})
    assert first == second
    assert first.state == "running" and first.session_id == "session" and first.generation == 2
    assert sandbox.service.count("create") == 1
    created = sandbox.service.sandboxes[first.provider_ref]
    assert created.labels["agno_session"] == "session" and created.labels["agno_config"] == first.config_digest
    assert sandbox.clients_built == 1


@pytest.mark.asyncio
async def test_create_passes_the_configured_isolation_and_lifecycle():
    captured = {}
    sandbox = provider(
        service=FakeService(), os_user="agent", block_network=False, ttl_minutes=30, auto_delete_interval=-1
    )
    original = sandbox.service.create

    def spy(params, *, timeout=60):
        captured.update(vars(params))
        return original(params, timeout=timeout)

    sandbox.service.create = spy
    await sandbox.acreate("s", env={"K": "V"})
    assert captured["snapshot"] == "snap" and captured["os_user"] == "agent" and captured["env_vars"] == {"K": "V"}
    assert captured["network_block_all"] is False and captured["public"] is False
    assert captured["auto_stop_interval"] == 0 and captured["auto_pause_interval"] == 0
    assert captured["auto_delete_interval"] == -1 and captured["ttl_minutes"] == 30


@pytest.mark.asyncio
async def test_changed_configuration_for_an_existing_generation_is_refused():
    service = FakeService()
    await provider(service).acreate("s")
    with pytest.raises(SandboxError, match="different configuration"):
        await provider(service, ttl_minutes=5).acreate("s")
    assert service.count("create") == 1


@pytest.mark.asyncio
async def test_foreign_or_unlabelled_sandbox_with_the_same_name_is_refused():
    sandbox = provider()
    name = sandbox._name("s", None, 1)
    sandbox.service.seed(name, {"other": "label"})
    with pytest.raises(SandboxError, match="namespace"):
        await sandbox.acreate("s")
    assert sandbox.service.count("create") == 0
    stranger = provider()
    labels = stranger._labels("s", None, 1, stranger._digest("s", None, 1, {}))
    labels["agno_namespace"] = "elsewhere"
    stranger.service.seed(stranger._name("s", None, 1), labels)
    with pytest.raises(SandboxError, match="namespace"):
        await stranger.acreate("s")
    assert stranger.service.count("create") == 0


@pytest.mark.asyncio
async def test_sandbox_whose_name_does_not_match_its_labels_is_refused():
    sandbox = provider()
    labels = sandbox._labels("s", None, 1, sandbox._digest("s", None, 1, {}))
    sandbox.service.seed(sandbox._name("s", None, 1), labels)
    sandbox.service.seed("renamed", labels)
    with pytest.raises(SandboxError, match="identity"):
        await sandbox.aget("renamed")


@pytest.mark.asyncio
async def test_incomplete_identity_labels_are_refused():
    sandbox = provider()
    labels = sandbox._labels("s", None, 1, "digest")
    del labels["agno_generation"]
    sandbox.service.seed(sandbox._name("s", None, 1), labels)
    with pytest.raises(SandboxError, match="incomplete"):
        await sandbox.acreate("s")


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["stopped", "stopping", "starting", "paused", "archived", "error", "destroying"])
async def test_a_sandbox_that_is_not_running_is_never_started(state):
    service = FakeService()
    sandbox = provider(service)
    handle = await sandbox.acreate("s")
    service.sandboxes[handle.provider_ref].state = FakeState(state)
    with pytest.raises(SandboxError, match="not running|paused"):
        await sandbox.acreate("s")
    assert service.count("create") == 1 and not any(call[0] in ("start", "resume") for call in service.calls)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"network_block_all": False},
        {"cpu": 8},
        {"memory": 1},
        {"disk": 1},
        {"auto_stop_interval": 15},
        {"auto_pause_interval": 15},
        {"auto_delete_interval": 0},
        {"auto_delete_interval": 7},
        {"auto_delete_interval": None},
        {"auto_destroy_at": None},
        {"snapshot": "other"},
        {"user": "root"},
    ],
)
async def test_an_existing_sandbox_is_adopted_only_when_its_settings_match(overrides):
    sandbox = provider(os_user="agent", cpus=2, memory_gb=4, disk_gb=8)
    seeded = sandbox.service.seed(
        sandbox._name("s", None, 1),
        sandbox._labels("s", None, 1, sandbox._digest("s", None, 1, {})),
        **{"user": "agent", **overrides},
    )
    with pytest.raises(SandboxError, match="does not match"):
        await sandbox.acreate("s")
    assert sandbox.service.count("create") == 0 and seeded.id in sandbox.service.sandboxes


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        DaytonaBadRequestError("bad"),
        DaytonaAuthenticationError("auth"),
        DaytonaForbiddenError("forbidden"),
        DaytonaUnprocessableEntityError("invalid"),
        DaytonaRateLimitError("slow down"),
    ],
)
async def test_a_definitive_rejection_allows_a_later_attempt(error):
    sandbox = provider()
    sandbox.service.fail("create", error)
    sandbox.service.hide_after_create = True
    with pytest.raises(SandboxError, match="rejected"):
        await sandbox.acreate("s")
    sandbox.service.hide_after_create = False
    handle = await sandbox.acreate("s")
    assert handle.state == "running" and sandbox.service.count("create") == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [DaytonaTimeoutError("t"), DaytonaConflictError("409"), RuntimeError("socket closed"), ConnectionError("x")],
)
async def test_an_uncertain_create_never_triggers_a_second_create(error):
    sandbox = provider()
    sandbox.service.fail("create", error)
    with pytest.raises(SandboxError, match="outcome is unknown"):
        await sandbox.acreate("s")
    # The sandbox exists, so the next call resolves the record by adopting it.
    handle = await sandbox.acreate("s")
    assert handle.state == "running" and sandbox.service.count("create") == 1


@pytest.mark.asyncio
async def test_an_invisible_uncertain_create_keeps_blocking_without_allocating_again():
    sandbox = provider()
    sandbox.service.hide_after_create = True
    sandbox.service.fail("create", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError, match="outcome is unknown"):
        await sandbox.acreate("s")
    for _ in range(3):
        with pytest.raises(SandboxError, match="unresolved"):
            await sandbox.acreate("s")
    assert sandbox.service.count("create") == 1


@pytest.mark.asyncio
async def test_a_failed_lookup_before_create_is_not_treated_as_absence():
    sandbox = provider()
    sandbox.service.fail("get", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError, match="lookup"):
        await sandbox.acreate("s")
    assert sandbox.service.count("create") == 0
    assert (await sandbox.acreate("s")).state == "running"


@pytest.mark.asyncio
async def test_cancelled_create_leaves_the_record_so_the_sandbox_is_adopted_not_duplicated():
    service = FakeService()
    sandbox = provider(service)
    release = threading.Event()
    service.create_gate = lambda: release.wait(5)
    task = asyncio.create_task(sandbox.acreate("s"))
    while service.count("create") == 0:
        await asyncio.sleep(0.01)
    task.cancel()
    asyncio.get_running_loop().call_later(0.05, release.set)
    with pytest.raises(asyncio.CancelledError):
        await task
    handle = await sandbox.acreate("s")
    assert handle.state == "running" and service.count("create") == 1


@pytest.mark.asyncio
async def test_concurrent_creates_for_one_identity_allocate_once():
    service = FakeService()
    sandbox = provider(service)
    release = threading.Event()
    service.create_gate = lambda: release.wait(5)
    first = asyncio.create_task(sandbox.acreate("s"))
    while service.count("create") == 0:
        await asyncio.sleep(0.01)
    with pytest.raises(SandboxError, match="unresolved"):
        await sandbox.acreate("s")
    release.set()
    await first
    assert service.count("create") == 1


@pytest.mark.asyncio
async def test_aget_distinguishes_absence_from_unreadable_state():
    service = FakeService()
    sandbox = provider(service)
    assert await sandbox.aget("missing") is None
    handle = await sandbox.acreate("s")
    service.sandboxes[handle.provider_ref].state = FakeState("destroyed")
    assert await sandbox.aget(handle.provider_ref) is None
    service.sandboxes[handle.provider_ref].state = FakeState("started")
    # A file or process "not found" subclass is not a missing sandbox.
    service.fail("get", DaytonaFileNotFoundError("file"))
    with pytest.raises(SandboxError):
        await sandbox.aget(handle.provider_ref)
    service.fail("get", RuntimeError("boom"))
    with pytest.raises(SandboxError):
        await sandbox.aget(handle.provider_ref)
    assert (await sandbox.aget(handle.provider_ref)).state == "running"


async def make(**kwargs):
    sandbox = provider(**kwargs)
    return sandbox, await sandbox.acreate("session")


@pytest.mark.asyncio
async def test_exec_returns_separate_streams_status_and_binary_stdin():
    sandbox, handle = await make()
    result = await sandbox.aexec(
        handle,
        [
            sys.executable,
            "-c",
            "import sys; data=sys.stdin.buffer.read(); sys.stdout.write(str(len(data))); sys.stderr.write('err'); raise SystemExit(3)",
        ],
        stdin=bytes(range(256)) * 4,
    )
    assert (result.exit_code, result.stdout, result.stderr) == (3, "1024", "err")
    assert not result.timed_out and not result.output_limited


@pytest.mark.asyncio
async def test_exec_passes_arguments_with_shell_metacharacters_verbatim():
    sandbox, handle = await make()
    tricky = "a b'\"; $(echo pwned) `id` \\ \n *"
    result = await sandbox.aexec(handle, [sys.executable, "-c", "import sys; sys.stdout.write(sys.argv[1])", tricky])
    assert result.stdout == tricky


@pytest.mark.asyncio
async def test_exec_removes_its_staged_files_after_a_result():
    sandbox, handle = await make()
    await sandbox.aexec(handle, [sys.executable, "-c", "print(1)"])
    staged = [call[1] for call in sandbox.service.calls if call[0] == "upload_file"]
    assert len(staged) == 1 and not Path(staged[0]).exists()
    assert sandbox.service.count("delete_file") == 2


@pytest.mark.asyncio
async def test_exec_timeout_and_output_limit_are_reported_and_stop_compute():
    sandbox, handle = await make()
    slow = await sandbox.aexec(handle, [sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.3)
    assert slow.timed_out
    assert sandbox.service.count("stop") == 1
    sandbox, handle = await make()
    loud = await sandbox.aexec(handle, [sys.executable, "-c", "print('x' * 5000)"], max_output_bytes=100)
    assert loud.output_limited and len(loud.stdout) <= 100
    assert sandbox.service.count("stop") == 1


@pytest.mark.asyncio
async def test_exec_reply_envelope_for_maximum_output_fits_the_download_bound():
    sandbox, handle = await make()
    four_mib = 4 * 1024 * 1024
    result = await sandbox.aexec(
        handle,
        [sys.executable, "-c", f"import sys; sys.stdout.buffer.write(b'\\0' * {four_mib})"],
        max_output_bytes=four_mib,
        timeout=60,
    )
    assert len(result.stdout) == four_mib and not result.output_limited
    assert sandbox.service.count("stop") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs",
    [
        {"argv": []},
        {"argv": "ls"},
        {"argv": ["ls", "a\x00"]},
        {"argv": ["ls"], "timeout": 0},
        {"argv": ["ls"], "timeout": float("inf")},
        {"argv": ["ls"], "max_output_bytes": 0},
        {"argv": ["ls"], "max_output_bytes": 4 * 1024 * 1024 + 1},
        {"argv": ["ls"], "stdin": "text"},
        {"argv": ["ls"], "stdin": b"x" * (8 * 1024 * 1024 + 1)},
    ],
)
async def test_invalid_exec_input_is_rejected_before_any_daytona_call(kwargs):
    sandbox, handle = await make()
    calls = len(sandbox.service.calls)
    with pytest.raises(ValueError):
        await sandbox.aexec(handle, **kwargs)
    assert len(sandbox.service.calls) == calls


@pytest.mark.asyncio
async def test_exec_refuses_a_stopped_or_replaced_sandbox_without_running_anything():
    sandbox, handle = await make()
    sandbox.service.sandboxes[handle.provider_ref].state = FakeState("stopped")
    with pytest.raises(SandboxError, match="not running"):
        await sandbox.aexec(handle, ["ls"])
    sandbox.service.sandboxes[handle.provider_ref].state = FakeState("started")
    sandbox.service.sandboxes[handle.provider_ref].labels["agno_config"] = "other"
    with pytest.raises(SandboxError, match="identity changed"):
        await sandbox.aexec(handle, ["ls"])
    sandbox.service.sandboxes.clear()
    with pytest.raises(SandboxError, match="not running"):
        await sandbox.aexec(handle, ["ls"])
    assert sandbox.service.count("exec") == 0 and sandbox.service.count("upload_file") == 0


@pytest.mark.asyncio
async def test_a_lost_exec_reply_stops_compute_and_is_never_retried():
    sandbox, handle = await make()
    sandbox.service.fail("exec", DaytonaTimeoutError("reply lost"))
    with pytest.raises(SandboxError, match="transport"):
        await sandbox.aexec(handle, ["ls"])
    assert sandbox.service.count("exec") == 1 and sandbox.service.count("stop") == 1
    # Staged files stay: the command may still be running when the reply is lost.
    assert sandbox.service.count("delete_file") == 0


@pytest.mark.asyncio
async def test_a_failure_staging_the_request_runs_nothing_and_leaves_compute_alone():
    sandbox, handle = await make()
    sandbox.service.fail("upload_file", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError, match="staging"):
        await sandbox.aexec(handle, ["ls"])
    assert sandbox.service.count("exec") == 0 and sandbox.service.count("stop") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reply",
    [SimpleNamespace(exit_code=127, result="python: not found"), SimpleNamespace(exit_code=None, result="")],
)
async def test_a_failed_runner_is_a_transport_failure_that_stops_compute(reply):
    sandbox, handle = await make()
    sandbox.service.exec_override = lambda command: reply
    with pytest.raises(SandboxError, match="transport"):
        await sandbox.aexec(handle, ["ls"])
    assert sandbox.service.count("stop") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body", [b"not json", b'{"exit_code": 0}', b"[]", b'{"exit_code":0,"stdout":"","stderr":"","x":1}']
)
async def test_a_malformed_runner_reply_is_rejected_and_stops_compute(body):
    sandbox, handle = await make()

    def respond(command):
        # The reply path is the second redirect target in the command.
        sandbox.service.replies[command.split(" > ")[-1].strip("'")] = body
        return SimpleNamespace(exit_code=0, result="")

    sandbox.service.exec_override = respond
    with pytest.raises(SandboxError, match="invalid command result"):
        await sandbox.aexec(handle, ["ls"])
    assert sandbox.service.count("stop") == 1


@pytest.mark.asyncio
async def test_an_oversized_runner_reply_is_cut_off_by_the_download_ceiling():
    sandbox, handle = await make()

    def respond(command):
        sandbox.service.replies[command.split(" > ")[-1].strip("'")] = b" " * (7 * 1024 * 1024)
        return SimpleNamespace(exit_code=0, result="")

    sandbox.service.exec_override = respond
    with pytest.raises(SandboxError, match="exceeds"):
        await sandbox.aexec(handle, ["ls"], max_output_bytes=1024)
    assert sandbox.service.count("stop") == 1


@pytest.mark.asyncio
async def test_cancelling_exec_waits_for_the_call_then_stops_compute():
    service = FakeService()
    sandbox = provider(service)
    handle = await sandbox.acreate("s")
    release = threading.Event()
    service.exec_override = lambda command: (release.wait(5), SimpleNamespace(exit_code=0, result=""))[1]
    task = asyncio.create_task(sandbox.aexec(handle, ["ls"]))
    while service.count("exec") == 0:
        await asyncio.sleep(0.01)
    task.cancel()
    asyncio.get_running_loop().call_later(0.05, release.set)
    with pytest.raises(asyncio.CancelledError):
        await task
    assert service.count("exec") == 1 and service.count("stop") == 1


def test_request_replay_is_disabled_on_both_sdk_clients_before_first_use():
    sandbox = provider()
    sandbox.create("s")
    client = sandbox._client
    for api in (client._api_client, client._toolbox_api_client):
        assert api.configuration.retries == 0
        assert api.rest_client.pool_manager.connection_pool_kw["retries"] == 0
        assert api.rest_client.pool_manager.cleared == 1
    sandbox.create("s")
    assert sandbox.clients_built == 1


@pytest.mark.asyncio
async def test_an_sdk_without_the_expected_client_structure_is_refused_before_any_call():
    class Unknown(FakeDaytona):
        def _new_client(self):
            client = super()._new_client()
            del client._toolbox_api_client
            return client

    sandbox = Unknown(service=FakeService())
    with pytest.raises(SandboxError, match="request replay"):
        await sandbox.acreate("s")
    assert sandbox.service.calls == []


def test_the_client_is_built_from_credentials_only_and_never_relaxes_tls():
    seen = {}
    service = FakeService()
    sdk = SimpleNamespace(
        DaytonaConfig=lambda **kwargs: seen.update(kwargs) or SimpleNamespace(**kwargs),
        Daytona=lambda config: service.new_client(),
    )

    class Direct(DaytonaSandbox):
        def _sdk(self):
            return sdk

    Direct("snap", api_key="k", api_url="https://example.invalid/api", target="us")._new_client()
    assert seen == {"api_key": "k", "api_url": "https://example.invalid/api", "target": "us"}


@pytest.mark.asyncio
async def test_runtime_rpc_failure_never_stops_compute_and_exec_policy_is_unchanged():
    sandbox, handle = await make()
    sandbox.service.fail("exec", DaytonaTimeoutError("reply lost"))
    with pytest.raises(SandboxError):
        await SandboxRuntimeClient(sandbox).astart(handle, execution_id="e", run_id="r", sdk="codex", input="hi")
    assert sandbox.service.count("exec") == 1 and sandbox.service.count("stop") == 0
    # The shared runtime is reached with fixed argv, not a caller command.
    staged = {}

    def lose_reply(command):
        request_path = command.split(" < ")[-1].split(" > ")[0]
        staged.update(json.loads(Path(request_path).read_bytes()))
        return SimpleNamespace(exit_code=127, result="")

    sandbox.service.exec_override = lose_reply
    with pytest.raises(SandboxError, match="transport"):
        await sandbox.arpc(handle, "poll", json.dumps({"wait": 5}).encode())
    assert staged["argv"] == ["python", "-I", "-m", "agno.sandbox.runtime", "poll"]
    assert staged["timeout"] == 20 and sandbox.service.count("stop") == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("operation,payload", [("exec", b"{}"), ("start", "text"), ("poll", b"x" * (1024 * 1024 + 1))])
async def test_runtime_rpc_rejects_bad_requests_before_daytona(operation, payload):
    sandbox, handle = await make()
    calls = len(sandbox.service.calls)
    with pytest.raises(ValueError):
        await sandbox.arpc(handle, operation, payload)
    assert len(sandbox.service.calls) == calls


@pytest.mark.asyncio
async def test_stop_is_idempotent_and_refuses_a_foreign_handle():
    sandbox, handle = await make()
    await sandbox.astop(handle)
    await sandbox.astop(handle)
    assert sandbox.service.count("stop") == 1
    with pytest.raises(SandboxError, match="not running"):
        await sandbox.aexec(handle, ["ls"])
    other, other_handle = await make()
    other.service.sandboxes[other_handle.provider_ref].labels["agno_session"] = "intruder"
    with pytest.raises(SandboxError, match="identity"):
        await other.astop(other_handle)
    assert other.service.count("stop") == 0
    gone = replace(handle, provider_ref="absent")
    await sandbox.astop(gone)


@pytest.mark.asyncio
async def test_a_failed_stop_is_reported():
    sandbox, handle = await make()
    sandbox.service.fail("stop", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError, match="stop failed"):
        await sandbox.astop(handle)


@pytest.mark.asyncio
async def test_destroy_confirms_absence_and_is_idempotent():
    sandbox, handle = await make()
    await sandbox.adestroy(handle)
    await sandbox.adestroy(handle)
    assert handle.provider_ref not in sandbox.service.sandboxes and sandbox.service.count("delete") == 1


@pytest.mark.asyncio
async def test_destroy_survives_a_lost_delete_reply_when_the_sandbox_is_gone():
    sandbox, handle = await make()
    original = sandbox.service.sandboxes[handle.provider_ref].delete

    def delete_then_lose_reply(*args, **kwargs):
        original(*args, **kwargs)
        raise DaytonaTimeoutError("reply lost")

    sandbox.service.sandboxes[handle.provider_ref].delete = delete_then_lose_reply
    await sandbox.adestroy(handle)
    assert handle.provider_ref not in sandbox.service.sandboxes


@pytest.mark.asyncio
async def test_destroy_fails_when_absence_cannot_be_confirmed():
    sandbox, handle = await make()
    sandbox.service.fail("delete", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError, match="not confirmed"):
        await sandbox.adestroy(handle)
    assert handle.provider_ref in sandbox.service.sandboxes
    # Still present and destroying forever is not absence either.
    sandbox.service.sandboxes[handle.provider_ref].delete = lambda *a, **k: setattr(
        sandbox.service.sandboxes[handle.provider_ref], "state", FakeState("destroying")
    )
    with pytest.raises(SandboxError, match="not confirmed"):
        await sandbox.adestroy(handle)


@pytest.mark.asyncio
async def test_destroy_waits_through_a_transitional_state():
    sandbox, handle = await make()
    target = sandbox.service.sandboxes[handle.provider_ref]
    polls = {"n": 0}
    real_get = sandbox.service.get

    def get(ident, request_timeout=None):
        polls["n"] += 1
        if polls["n"] > 3:
            sandbox.service.sandboxes.pop(handle.provider_ref, None)
        return real_get(ident, request_timeout)

    target.delete = lambda *a, **k: setattr(target, "state", FakeState("destroying"))
    sandbox.service.get = get
    sandbox._client = None
    await sandbox.adestroy(handle)
    assert handle.provider_ref not in sandbox.service.sandboxes


@pytest.mark.asyncio
async def test_destroy_refuses_a_replaced_sandbox():
    sandbox, handle = await make()
    sandbox.service.sandboxes[handle.provider_ref].labels["agno_generation"] = "9"
    with pytest.raises(SandboxError, match="identity"):
        await sandbox.adestroy(handle)
    assert sandbox.service.count("delete") == 0


def test_sync_wrappers_run_the_full_lifecycle_and_leave_pause_unimplemented():
    sandbox = provider()
    handle = sandbox.create("s")
    assert sandbox.get(handle.provider_ref) == handle
    assert sandbox.exec(handle, [sys.executable, "-c", "print('hi')"]).stdout == "hi\n"
    with pytest.raises(NotImplementedError):
        sandbox.pause(handle)
    with pytest.raises(NotImplementedError):
        sandbox.resume(handle)
    sandbox.stop(handle)
    sandbox.destroy(handle)
    assert sandbox.get(handle.provider_ref) is None


@pytest.mark.asyncio
async def test_a_sandbox_created_with_the_wrong_resources_is_removed_not_left_running():
    sandbox = provider(cpus=4)
    with pytest.raises(SandboxError, match="does not match"):
        await sandbox.acreate("s")
    assert sandbox.service.count("create") == 1 and sandbox.service.count("delete") == 1
    assert sandbox.service.sandboxes == {}


# Edge cases: creation cleanup, execution replies, retry control, deletion, concurrency.


@pytest.mark.asyncio
async def test_a_failed_cleanup_of_a_rejected_new_sandbox_is_reported_not_hidden():
    sandbox = provider(cpus=4)
    sandbox.service.fail("delete", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError) as caught:
        await sandbox.acreate("s")
    message = str(caught.value)
    assert "does not match" in message and "may still be running" in message
    assert len(sandbox.service.sandboxes) == 1
    # The leftover is found, refused again, and never answered with a second allocation.
    with pytest.raises(SandboxError, match="does not match"):
        await sandbox.acreate("s")
    assert sandbox.service.count("create") == 1


@pytest.mark.asyncio
async def test_a_new_sandbox_that_comes_back_without_identity_labels_is_removed():
    sandbox = provider()
    real_create = sandbox.service.create

    def create_without_labels(params, *, timeout=60):
        created = real_create(params, timeout=timeout)
        created.labels = {}
        return created

    sandbox.service.create = create_without_labels
    with pytest.raises(SandboxError, match="namespace"):
        await sandbox.acreate("s")
    assert sandbox.service.sandboxes == {} and sandbox.service.count("delete") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("problem", ["configuration", "namespace", "stopped", "settings"])
async def test_an_existing_sandbox_is_never_deleted_when_adoption_fails(problem):
    service = FakeService()
    first = provider(service)
    handle = await first.acreate("s")
    existing = service.sandboxes[handle.provider_ref]
    if problem == "configuration":
        second = provider(service, ttl_minutes=5)
    elif problem == "namespace":
        existing.labels["agno_namespace"] = "elsewhere"
        second = first
    elif problem == "stopped":
        existing.state = FakeState("stopped")
        second = first
    else:
        existing.network_block_all = False
        second = first
    with pytest.raises(SandboxError):
        await second.acreate("s")
    assert service.count("delete") == 0 and existing.id in service.sandboxes


@pytest.mark.asyncio
async def test_unicode_empty_output_and_arguments_round_trip():
    sandbox, handle = await make()
    quiet = await sandbox.aexec(handle, [sys.executable, "-c", "pass"])
    assert (quiet.exit_code, quiet.stdout, quiet.stderr) == (0, "", "")
    text = "héllo ✓ 日本 😀"
    echoed = await sandbox.aexec(
        handle,
        [sys.executable, "-c", "import sys; sys.stdout.write(sys.argv[1]); sys.stderr.write(sys.argv[1][::-1])", text],
    )
    assert (echoed.stdout, echoed.stderr) == (text, text[::-1])


@pytest.mark.asyncio
async def test_output_beyond_the_ceiling_is_flagged_and_stops_compute():
    sandbox, handle = await make()
    four_mib = 4 * 1024 * 1024
    result = await sandbox.aexec(
        handle,
        [sys.executable, "-c", f"import sys; sys.stdout.write('y' * {four_mib + 1})"],
        max_output_bytes=four_mib,
        timeout=60,
    )
    assert result.output_limited and len(result.stdout) <= four_mib
    assert sandbox.service.count("stop") == 1


@pytest.mark.asyncio
async def test_each_command_reads_only_its_own_reply_even_when_run_together():
    sandbox, handle = await make()
    commands = [[sys.executable, "-c", f"import time; time.sleep({0.3 - n * 0.1}); print({n})"] for n in range(3)]
    results = await asyncio.gather(*(sandbox.aexec(handle, command) for command in commands))
    assert [result.stdout for result in results] == ["0\n", "1\n", "2\n"]
    replies = [call[1] for call in sandbox.service.calls if call[0] == "download_file_stream"]
    assert len(replies) == 3 and len(set(replies)) == 3
    again = await sandbox.aexec(handle, [sys.executable, "-c", "print('later')"])
    assert again.stdout == "later\n"


@pytest.mark.asyncio
async def test_the_exec_deadline_is_forwarded_with_margin_for_the_runner_to_report():
    sandbox, handle = await make()
    await sandbox.aexec(handle, [sys.executable, "-c", "pass"], timeout=2.5)
    assert [call[2] for call in sandbox.service.calls if call[0] == "exec"] == [18]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body", [b"", b'{"exit_code": 0, "stdout": "x"', b'{"exit_code": 0, "stdout": "", "stderr": ""}x']
)
async def test_a_truncated_or_empty_reply_is_not_a_result(body):
    sandbox, handle = await make()

    def respond(command):
        sandbox.service.replies[command.split(" > ")[-1].strip("'")] = body
        return SimpleNamespace(exit_code=0, result="")

    sandbox.service.exec_override = respond
    # An empty download is served from the file the shell created, so make the fake return the bytes.
    with pytest.raises(SandboxError, match="invalid command result"):
        await sandbox.aexec(handle, ["ls"])
    assert sandbox.service.count("stop") == 1


@pytest.mark.asyncio
async def test_a_reply_that_cannot_be_read_back_is_uncertain_and_never_rerun():
    sandbox, handle = await make()
    sandbox.service.fail("download_file_stream", DaytonaTimeoutError("t"))
    with pytest.raises(SandboxError, match="reply failed"):
        await sandbox.aexec(handle, [sys.executable, "-c", "print(1)"])
    assert sandbox.service.count("exec") == 1 and sandbox.service.count("stop") == 1


@pytest.mark.asyncio
async def test_a_failed_stop_after_an_uncertain_command_is_reported_with_the_original_failure():
    sandbox, handle = await make()
    sandbox.service.fail("exec", DaytonaTimeoutError("reply lost"))
    sandbox.service.fail("stop", DaytonaTimeoutError("stop lost"))
    with pytest.raises(SandboxError) as caught:
        await sandbox.aexec(handle, ["ls"])
    assert "reply lost" in str(caught.value) and "stopping the sandbox also failed" in str(caught.value)
    assert sandbox.service.count("exec") == 1


@pytest.mark.asyncio
async def test_a_timeout_whose_stop_fails_raises_instead_of_returning_a_result():
    sandbox, handle = await make()
    sandbox.service.fail("stop", DaytonaTimeoutError("stop lost"))
    with pytest.raises(SandboxError, match="stop failed"):
        await sandbox.aexec(handle, [sys.executable, "-c", "import time; time.sleep(30)"], timeout=0.3)


@pytest.mark.asyncio
async def test_unsupported_client_structure_is_refused_on_every_attempt_before_any_call():
    class Partial(FakeDaytona):
        def _new_client(self):
            client = super()._new_client()
            del client._api_client.rest_client
            return client

    sandbox = Partial(service=FakeService())
    for _ in range(2):
        with pytest.raises(SandboxError, match="request replay"):
            await sandbox.acreate("s")
        with pytest.raises(SandboxError, match="request replay"):
            await sandbox.aget("anything")
    assert sandbox.service.calls == [] and sandbox._client is None


@pytest.mark.asyncio
async def test_destroy_does_not_report_absence_when_the_follow_up_lookup_fails():
    sandbox, handle = await make()
    target = sandbox.service.sandboxes[handle.provider_ref]
    target.delete = lambda *a, **k: sandbox.service.fail("get", DaytonaTimeoutError("unreadable"))
    with pytest.raises(SandboxError, match="lookup"):
        await sandbox.adestroy(handle)
    assert handle.provider_ref in sandbox.service.sandboxes


def test_threads_creating_one_identity_through_the_sync_wrapper_allocate_once():
    sandbox = provider()
    barrier = threading.Barrier(4)
    outcomes = []

    def worker():
        barrier.wait()
        try:
            outcomes.append(sandbox.create("shared"))
        except SandboxError as error:
            outcomes.append(error)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert len(outcomes) == 4 and sandbox.service.count("create") == 1
    handles = [outcome for outcome in outcomes if not isinstance(outcome, Exception)]
    assert handles and all(handle == handles[0] for handle in handles)


def test_sync_wrapper_propagates_a_definitive_rejection():
    sandbox = provider()
    sandbox.service.fail("create", DaytonaForbiddenError("no quota"))
    with pytest.raises(SandboxError, match="rejected"):
        sandbox.create("s")


def test_public_exports_resolve_and_the_transfer_matches_the_protocol():
    import agno.sandbox.daytona as package

    assert sorted(package.__all__) == ["DaytonaCheckpointTransfer", "DaytonaSandbox"]
    assert all(getattr(package, name) for name in package.__all__)


# Boundaries of the guarantees: what survives a new provider instance, and what stop does under the
# provisional delete-after-stop default.


@pytest.mark.asyncio
async def test_a_new_instance_adopts_a_sandbox_that_a_lookup_shows():
    service = FakeService()
    service.fail("create", DaytonaTimeoutError("reply lost"))
    first = provider(service)
    with pytest.raises(SandboxError, match="unknown"):
        await first.acreate("s")
    second = provider(service)
    handle = await second.acreate("s")
    assert handle.state == "running" and service.count("create") == 1


@pytest.mark.asyncio
async def test_unresolved_create_memory_is_per_instance_known_limitation():
    """Characterizes the documented limit; it is not a requirement. A new instance has no record of an
    unresolved create, so when a lookup does not show the sandbox yet it allocates a second one."""
    service = FakeService()
    service.fail("create", DaytonaTimeoutError("reply lost"))
    first = provider(service)
    with pytest.raises(SandboxError, match="unknown"):
        await first.acreate("s")
    assert service.count("create") == 1
    # The same instance is protected even while the lookup lags.
    service.invisible_lookups = 1
    with pytest.raises(SandboxError, match="unresolved"):
        await first.acreate("s")
    assert service.count("create") == 1
    # A new instance is not.
    service.invisible_lookups = 1
    await provider(service).acreate("s")
    assert service.count("create") == 2 and len(service.sandboxes) == 2


@pytest.mark.asyncio
async def test_stop_that_deletes_leaves_nothing_to_stop_destroy_or_run():
    service = FakeService()
    sandbox = provider(service, auto_delete_interval=0)
    handle = await sandbox.acreate("s")
    await sandbox.astop(handle)
    assert handle.provider_ref not in service.sandboxes
    await sandbox.astop(handle)
    await sandbox.adestroy(handle)
    with pytest.raises(SandboxError, match="not running"):
        await sandbox.aexec(handle, ["ls"])
    assert service.count("stop") == 1 and service.count("delete") == 0


@pytest.mark.asyncio
async def test_create_after_a_deleting_stop_allocates_a_fresh_sandbox_for_the_same_generation():
    """Characterizes an explicit auto_delete_interval=0: a deleted sandbox is gone, so the same
    generation is allocated again. With the default retention the same call refuses."""
    service = FakeService()
    sandbox = provider(service, auto_delete_interval=0)
    first = await sandbox.acreate("s")
    await sandbox.astop(first)
    second = await sandbox.acreate("s")
    assert second.name == first.name and second.provider_ref != first.provider_ref
    assert service.count("create") == 2


@pytest.mark.asyncio
async def test_default_lifecycle_retains_stopped_sandboxes_for_120_minutes():
    captured = {}
    sandbox = provider(service=FakeService())
    original = sandbox.service.create

    def spy(params, *, timeout=60):
        captured.update(vars(params))
        return original(params, timeout=timeout)

    sandbox.service.create = spy
    await sandbox.acreate("s")
    assert captured["auto_delete_interval"] == -1 and captured["ttl_minutes"] == 120
    assert captured["auto_stop_interval"] == 0 and captured["auto_pause_interval"] == 0
    assert sandbox.auto_delete_interval == -1 and sandbox.ttl_minutes == 120


@pytest.mark.asyncio
async def test_a_retained_stopped_generation_is_refused_without_another_allocation():
    service = FakeService()
    sandbox = provider(service)
    handle = await sandbox.acreate("s")
    await sandbox.astop(handle)
    assert service.sandboxes[handle.provider_ref].state.value == "stopped"
    for _ in range(2):
        with pytest.raises(SandboxError):
            await sandbox.acreate("s")
    assert service.count("create") == 1 and len(service.sandboxes) == 1
    await sandbox.astop(handle)
    assert service.count("stop") == 1


@pytest.mark.asyncio
async def test_destroy_after_a_retained_stop_confirms_absence_and_repeats_safely():
    service = FakeService()
    sandbox = provider(service)
    handle = await sandbox.acreate("s")
    await sandbox.astop(handle)
    await sandbox.adestroy(handle)
    assert handle.provider_ref not in service.sandboxes and service.count("delete") == 1
    await sandbox.adestroy(handle)
    await sandbox.astop(handle)
    assert service.count("delete") == 1


@pytest.mark.asyncio
async def test_a_generation_created_under_the_old_default_is_a_different_configuration():
    service = FakeService()
    old = provider(service, auto_delete_interval=0)
    first = await old.acreate("s")
    with pytest.raises(SandboxError, match="configuration"):
        await provider(service).acreate("s")
    assert service.count("create") == 1
    assert first.config_digest != DaytonaSandbox("snap")._digest("s", None, 1, {})


@pytest.mark.asyncio
async def test_a_fresh_instance_with_a_lagging_lookup_is_stopped_by_a_service_that_enforces_unique_names():
    """Submissions and allocations differ: the fresh instance submits a second create, and only the
    service's refusal keeps it from becoming a second sandbox. Whether Daytona refuses is not observed."""
    service = FakeService()
    service.unique_names = True
    service.fail("create", DaytonaTimeoutError("reply lost"))
    with pytest.raises(SandboxError, match="unknown"):
        await provider(service).acreate("s")
    second = provider(service)
    service.invisible_lookups = 1
    with pytest.raises(SandboxError, match="unknown"):
        await second.acreate("s")
    assert service.count("create") == 2 and len(service.sandboxes) == 1
    # The refusal is an uncertain outcome, so the second instance now also refuses to submit again.
    service.invisible_lookups = 1
    with pytest.raises(SandboxError, match="unresolved"):
        await second.acreate("s")
    assert service.count("create") == 2
    assert (await second.acreate("s")).state == "running" and service.count("create") == 2


@pytest.mark.asyncio
async def test_an_orphan_found_after_a_lost_response_is_replaced_by_exactly_one_new_sandbox():
    service = FakeService()
    service.fail("create", DaytonaTimeoutError("reply lost"))
    first = provider(service)
    with pytest.raises(SandboxError, match="unknown"):
        await first.acreate("s")
    restarted = provider(service)
    orphan = await restarted.aget(restarted._name("s", None, 1))
    assert orphan is not None and orphan.generation == 1
    await restarted.adestroy(orphan)
    replacement = await restarted.acreate("s")
    assert replacement.provider_ref != orphan.provider_ref and replacement.state == "running"
    assert service.count("create") == 2 and list(service.sandboxes) == [replacement.provider_ref]
    assert service.sandboxes[replacement.provider_ref].labels["agno_generation"] == "1"


@pytest.mark.asyncio
async def test_two_sandboxes_with_one_name_are_not_detected_known_limitation():
    """Characterizes the limit; it is not a requirement. Lookup is by name and returns one sandbox, so
    a duplicate allocation stays invisible to the provider and is adopted without notice."""
    sandbox = provider(os_user="agent", cpus=2, memory_gb=4, disk_gb=8)
    name = sandbox._name("s", None, 1)
    labels = sandbox._labels("s", None, 1, sandbox._digest("s", None, 1, {}))
    seeded = [sandbox.service.seed(name, labels, user="agent", auto_delete_interval=-1) for _ in range(2)]
    handle = await sandbox.acreate("s")
    assert handle.provider_ref in {entry.id for entry in seeded} and sandbox.service.count("create") == 0
