"""A fake Daytona service for provider tests.

No SDK, network or credential is involved. The fake sandbox "guest" is this machine:
commands staged through the file API really run here, so the shared command runner and
the checkpoint restore snippet execute for real against temporary paths.
"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Dict, Iterator, List, Optional

from agno.sandbox.daytona import DaytonaSandbox

AGNO_SOURCE = str(Path(__file__).resolve().parents[3])


class DaytonaNotFoundError(Exception):
    pass


class DaytonaFileNotFoundError(DaytonaNotFoundError):
    """A subclass of not-found that must never read as a missing sandbox."""


class DaytonaError(Exception):
    pass


class DaytonaBadRequestError(DaytonaError):
    pass


class DaytonaAuthenticationError(DaytonaError):
    pass


class DaytonaForbiddenError(DaytonaError):
    pass


class DaytonaUnprocessableEntityError(DaytonaError):
    pass


class DaytonaRateLimitError(DaytonaError):
    pass


class DaytonaConflictError(DaytonaError):
    pass


class DaytonaTimeoutError(DaytonaError):
    pass


SDK = SimpleNamespace(
    DaytonaNotFoundError=DaytonaNotFoundError,
    DaytonaBadRequestError=DaytonaBadRequestError,
    DaytonaAuthenticationError=DaytonaAuthenticationError,
    DaytonaForbiddenError=DaytonaForbiddenError,
    DaytonaUnprocessableEntityError=DaytonaUnprocessableEntityError,
    DaytonaRateLimitError=DaytonaRateLimitError,
    CancelEvent=threading.Event,
    CreateSandboxFromSnapshotParams=SimpleNamespace,
)


class FakeState:
    def __init__(self, value: str) -> None:
        self.value = value


class FakeFiles:
    """Files staged through the SDK land on this machine, under the paths the provider names."""

    def __init__(self, sandbox: "FakeSandbox") -> None:
        self.sandbox = sandbox

    def upload_file(self, data: Any, destination: str, timeout: int = 1800) -> None:
        self.sandbox.service.record("upload_file", destination)
        self.sandbox.service.maybe_fail("upload_file")
        Path(destination).write_bytes(data)

    def upload_file_stream(
        self, source: Any, destination: str, timeout: int = 1800, on_progress: Any = None, cancel_event: Any = None
    ) -> None:
        self.sandbox.service.record("upload_file_stream", destination)
        self.sandbox.service.maybe_fail("upload_file_stream")
        hook = self.sandbox.service.hooks.get("upload_file_stream")
        if hook is not None:
            hook(cancel_event)
        with open(destination, "wb") as output:
            shutil.copyfileobj(source, output)
        after = self.sandbox.service.hooks.get("after_upload")
        if after is not None:
            after(destination)

    def download_file_stream(
        self, path: str, timeout: int = 1800, on_progress: Any = None, cancel_event: Any = None
    ) -> Iterator[bytes]:
        self.sandbox.service.record("download_file_stream", path)
        self.sandbox.service.maybe_fail("download_file_stream")
        data = self.sandbox.service.replies.get(path)
        if data is None:
            data = Path(path).read_bytes()
        for start in range(0, len(data), 65536):
            if cancel_event is not None and cancel_event.is_set():
                return
            yield data[start : start + 65536]

    def delete_file(self, path: str, recursive: bool = False) -> None:
        self.sandbox.service.record("delete_file", path)
        self.sandbox.service.maybe_fail("delete_file")
        try:
            os.unlink(path)
        except FileNotFoundError:
            raise DaytonaFileNotFoundError(path) from None


class FakeProcess:
    def __init__(self, sandbox: "FakeSandbox") -> None:
        self.sandbox = sandbox

    def exec(
        self,
        command: str,
        cwd: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
        timeout: Optional[int] = None,
    ) -> SimpleNamespace:
        service = self.sandbox.service
        service.record("exec", command, timeout)
        service.maybe_fail("exec")
        if service.exec_override is not None:
            return service.exec_override(command)
        # The staged request is the last redirect source. Isolated mode would hide the checkout
        # under test, so the fake guest runs the runtime's interpreter without it.
        request_path = Path(command.split(" < ")[-1].split(" > ")[0].strip())
        request = json.loads(request_path.read_bytes())
        if request["argv"][:2] == ["python", "-I"]:
            request["argv"][1] = "-s"
            request_path.write_text(json.dumps(request))
        shim = Path(tempfile.mkdtemp(prefix="fake-python-"))
        try:
            (shim / "python").symlink_to(sys.executable)
            local = command.replace("python -I ", "python -s ")
            completed = subprocess.run(
                ["/bin/sh", "-c", local],
                capture_output=True,
                env={
                    "PATH": f"{shim}:/usr/bin:/bin",
                    "PYTHONPATH": os.pathsep.join([AGNO_SOURCE, *service.guest_paths]),
                    **service.guest_env,
                },
                timeout=timeout,
            )
        finally:
            shutil.rmtree(shim, ignore_errors=True)
        return SimpleNamespace(exit_code=completed.returncode, result=completed.stdout.decode(errors="replace"))


class FakeSandbox:
    def __init__(self, service: "FakeService", ident: str, name: str, labels: Dict[str, str], params: Any) -> None:
        self.service = service
        self.id, self.name, self.labels = ident, name, dict(labels)
        self.state = FakeState("started")
        self.user = params.os_user or "daytona"
        self.snapshot = params.snapshot
        self.cpu, self.memory, self.disk = 2, 4, 8
        self.network_block_all = params.network_block_all
        self.auto_stop_interval = params.auto_stop_interval
        self.auto_pause_interval = params.auto_pause_interval
        self.auto_delete_interval = params.auto_delete_interval
        self.auto_destroy_at = "2099-01-01T00:00:00Z" if params.ttl_minutes else None
        self.organization_id = service.organization_id
        self.target = service.region
        self.fs = FakeFiles(self)
        self.process = FakeProcess(self)

    def stop(self, timeout: Optional[float] = 60, force: bool = False) -> None:
        self.service.record("stop", self.id)
        self.service.maybe_fail("stop")
        if self.auto_delete_interval == 0:
            # What auto_delete_interval=0 is documented to do: a stopped sandbox is removed.
            self.service.sandboxes.pop(self.id, None)
        else:
            self.state = FakeState("stopped")

    def delete(self, timeout: Optional[float] = 60, wait: bool = False) -> None:
        self.service.record("delete", self.id)
        self.service.maybe_fail("delete")
        self.service.sandboxes.pop(self.id, None)


class FakeRestClient:
    def __init__(self) -> None:
        self.pool_manager = SimpleNamespace(connection_pool_kw={"retries": 3}, cleared=0)
        self.pool_manager.clear = lambda: setattr(self.pool_manager, "cleared", self.pool_manager.cleared + 1)


class FakeApiClient:
    def __init__(self) -> None:
        self.configuration = SimpleNamespace(retries=SimpleNamespace(total=3))
        self.rest_client = FakeRestClient()


class FakeService:
    """The Daytona side: sandboxes by id, a call log and failure injection."""

    def __init__(self) -> None:
        self.sandboxes: Dict[str, FakeSandbox] = {}
        self.calls: List[tuple] = []
        self.failures: Dict[str, List[BaseException]] = {}
        self.replies: Dict[str, bytes] = {}
        self.hooks: Dict[str, Callable[..., None]] = {}
        self.exec_override: Optional[Callable[[str], Any]] = None
        self.created = 0
        self.create_gate: Optional[Callable[[], None]] = None
        self.hide_after_create = False
        # A service that refuses a second sandbox with an existing name. Not an observed Daytona property.
        self.unique_names = False
        # Name lookups that pretend the sandbox is not there yet, as a lagging listing would.
        self.invisible_lookups = 0
        # Extra import paths and environment for commands the fake guest runs.
        self.guest_paths: List[str] = []
        self.guest_env: Dict[str, str] = {}
        # What the service reports for the credentials in use, and the region sandboxes land in.
        self.organization_id: Optional[str] = "org-1"
        self.region = "us"

    def record(self, *call: Any) -> None:
        self.calls.append(call)

    def count(self, operation: str) -> int:
        return sum(1 for call in self.calls if call[0] == operation)

    def fail(self, operation: str, *errors: BaseException) -> None:
        self.failures.setdefault(operation, []).extend(errors)

    def maybe_fail(self, operation: str) -> None:
        queue = self.failures.get(operation)
        if queue:
            raise queue.pop(0)

    def seed(self, name: str, labels: Dict[str, str], **overrides: Any) -> FakeSandbox:
        params = SimpleNamespace(
            os_user=None,
            snapshot="snap",
            network_block_all=True,
            auto_stop_interval=0,
            auto_pause_interval=0,
            auto_delete_interval=0,
            ttl_minutes=60,
        )
        sandbox = FakeSandbox(self, f"id-{len(self.sandboxes) + 1}-{name[-6:]}", name, labels, params)
        for key, value in overrides.items():
            setattr(sandbox, key, value)
        self.sandboxes[sandbox.id] = sandbox
        return sandbox

    # The client surface the provider uses.
    def get(self, id_or_name: str, request_timeout: Optional[float] = None) -> FakeSandbox:
        self.record("get", id_or_name)
        self.maybe_fail("get")
        if self.invisible_lookups and id_or_name.startswith("agno-"):
            self.invisible_lookups -= 1
            raise DaytonaNotFoundError(id_or_name)
        for sandbox in self.sandboxes.values():
            if id_or_name in (sandbox.id, sandbox.name):
                return sandbox
        raise DaytonaNotFoundError(id_or_name)

    def create(self, params: Any, *, timeout: float = 60) -> FakeSandbox:
        self.record("create", params.name)
        if self.create_gate is not None:
            self.create_gate()
        if self.unique_names and any(sandbox.name == params.name for sandbox in self.sandboxes.values()):
            raise DaytonaConflictError(params.name)
        # An uncertain outcome is injected as an error raised after the sandbox exists.
        self.created += 1
        sandbox = FakeSandbox(self, f"id-{self.created}", params.name, params.labels, params)
        if not self.hide_after_create:
            self.sandboxes[sandbox.id] = sandbox
        self.maybe_fail("create")
        return sandbox

    def new_client(self) -> SimpleNamespace:
        client = SimpleNamespace(get=self.get, create=self.create)
        client._api_client = FakeApiClient()
        client._toolbox_api_client = FakeApiClient()
        return client


class FakeDaytona(DaytonaSandbox):
    """The provider over a fake service: no SDK import and no client construction."""

    def __init__(self, *args: Any, service: Optional[FakeService] = None, **kwargs: Any) -> None:
        kwargs.setdefault("snapshot", "snap")
        super().__init__(*args, **kwargs)
        self.service = service or FakeService()
        self.clients_built = 0
        # Staged commands land in a directory of their own, removed when the test run ends.
        self._staging = tempfile.mkdtemp(prefix="daytona-staging-")
        atexit.register(shutil.rmtree, self._staging, ignore_errors=True)
        # Tests wait for transitional states without sleeping.
        self._DESTROY_POLL_SECONDS = 0.001
        self._DESTROY_SECONDS = 0.05

    def _sdk(self) -> Any:
        return SDK

    def _new_client(self) -> Any:
        self.clients_built += 1
        return self.service.new_client()

    def _organization(self, client: Any) -> Optional[str]:
        self.service.record("current_key")
        self.service.maybe_fail("current_key")
        return self.service.organization_id
