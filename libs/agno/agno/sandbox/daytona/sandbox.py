"""Daytona sandbox compute for prepared snapshots."""

import asyncio
import base64
import hashlib
import json
import math
import secrets
import shlex
import threading
from contextlib import closing, suppress
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Set, Tuple, TypeVar

from agno.sandbox.base import ExecResult, Sandbox, SandboxCreateNotSent, SandboxError, SandboxHandle, _identity
from agno.sandbox.checkpoint import _drain, _thread

_T = TypeVar("_T")

_LABEL = "agno_"
_RUNNER = Path(__file__).resolve().parent.parent.joinpath("_exec.py").read_text()
_STOP_SECONDS = 60
_REQUEST_SECONDS = 120


class DaytonaSandbox(Sandbox):
    """Linux/Python sandbox compute created from a prepared Daytona snapshot.

    The snapshot must carry Python and the same ``agno`` version as the host. By default a stopped
    sandbox is retained (``auto_delete_interval=-1``): a later ``acreate`` for the same session and
    generation refuses it, a stopped generation is never restarted, and recovery needs a new generation
    and a checkpoint. ``adestroy`` is the explicit removal. Retained sandboxes may incur storage
    charges until they are destroyed or expire. With ``auto_delete_interval=0`` the service removes a
    sandbox once it stops, and a later ``acreate`` for that generation then allocates a new, empty
    sandbox. Either way the caller chooses generation numbers, does not reuse them, and destroys the
    last generation. The interval is part of the configuration digest, so a generation created with
    another value is refused as a different configuration. ``ttl_minutes`` (default 120) is a
    lifetime requested from the service, not a guarantee of removal or an upper bound on cost.
    Only a confirmed removal establishes that the resource is gone.

    Environment values are stored on the Daytona sandbox record. Credentials belong in a
    separate step after creation, not in ``env``.

    A create whose outcome is unknown (timeout, dropped connection, conflict, cancellation) is
    remembered by this provider instance, which refuses to create that generation again and adopts
    the sandbox once a lookup finds it. A restarted process has no such memory; the coordinator's
    durable record of the attempt and its token (sent as a sandbox label) is what lets
    ``afind_owned`` recognize the sandbox later. An empty lookup is never proof that nothing was
    allocated, and a duplicate of the same name is not detected.

    Daytona's SDK can replay a request after a dropped connection. The provider switches
    that off on its own clients and refuses to run when it cannot.
    """

    # A create whose outcome is unknown is recorded durably by the coordinator before it is sent.
    track_unconfirmed_create = True

    _DESTROY_SECONDS = 120.0
    # Where each command's request and reply are staged inside the sandbox.
    _staging = "/tmp"
    _DESTROY_POLL_SECONDS = 1.0

    def __init__(
        self,
        snapshot: str,
        *,
        namespace: str = "default",
        os_user: Optional[str] = None,
        cpus: Optional[int] = None,
        memory_gb: Optional[int] = None,
        disk_gb: Optional[int] = None,
        block_network: bool = True,
        ttl_minutes: Optional[int] = 120,
        auto_delete_interval: int = -1,
        api_key: Optional[str] = None,
        api_url: Optional[str] = None,
        target: Optional[str] = None,
    ) -> None:
        for value in (snapshot, namespace):
            if not isinstance(value, str) or not value or "\x00" in value:
                raise ValueError("Sandbox snapshot and namespace must be nonempty strings")
        for optional in (os_user, api_key, api_url, target):
            if optional is not None and (not isinstance(optional, str) or not optional or "\x00" in optional):
                raise ValueError("Sandbox user, API key, API URL and target must be None or nonempty strings")
        if any(
            value is not None and (type(value) is not int or value < 1)
            for value in (cpus, memory_gb, disk_gb, ttl_minutes)
        ):
            raise ValueError("Sandbox resources and lifetime must be None or positive integers")
        if type(block_network) is not bool or type(auto_delete_interval) is not int:
            raise ValueError("Sandbox network policy must be a bool and auto delete interval an integer")
        self.snapshot = snapshot
        self.namespace = namespace
        self.os_user = os_user
        # Expected sizes, checked against what Daytona reports; a snapshot fixes them.
        self.cpus, self.memory_gb, self.disk_gb = cpus, memory_gb, disk_gb
        self.block_network = block_network
        self.ttl_minutes = ttl_minutes
        self.auto_delete_interval = auto_delete_interval
        self.api_key, self.api_url, self.target = api_key, api_url, target
        self._client: Any = None
        self._client_lock = threading.Lock()
        self._unresolved: Set[str] = set()
        self._unresolved_lock = threading.Lock()

    def _sdk(self) -> Any:
        try:
            import daytona
        except ImportError as error:
            raise ImportError(
                "`daytona` not installed. Please install using `uv pip install 'daytona>=0.224.0,<1'` (requires Python 3.10 or newer)"
            ) from error
        return daytona

    def _new_client(self) -> Any:
        sdk = self._sdk()
        return sdk.Daytona(sdk.DaytonaConfig(api_key=self.api_key, api_url=self.api_url, target=self.target))

    @staticmethod
    def _disable_replay(client: Any) -> None:
        """Stop the SDK resending a request whose reply was lost.

        A command may already have run when its connection drops, so a silent second send
        would run it twice. The SDK offers no public switch, so this reaches the clients'
        retry settings and pools; if their structure is not found the provider refuses to
        run rather than guess.
        """
        try:
            for api in (client._api_client, client._toolbox_api_client):
                api.configuration.retries = 0
                pool = api.rest_client.pool_manager
                pool.connection_pool_kw["retries"] = 0
                pool.clear()
        except AttributeError as error:
            raise SandboxError(
                "This Daytona SDK does not expose the settings needed to disable request replay; "
                "refusing to run commands without that control"
            ) from error

    def _get_client(self) -> Any:
        with self._client_lock:
            if self._client is None:
                client = self._new_client()
                self._disable_replay(client)
                self._client = client
            return self._client

    async def _call(self, function: Callable[[Any], _T]) -> _T:
        """Run a blocking SDK call on a worker thread, which cancellation waits for."""
        return await _thread(lambda: function(self._get_client()))

    def _name(self, session_id: str, agent_id: Optional[str], generation: int) -> str:
        identity = json.dumps([self.namespace, agent_id, session_id, generation])
        return "agno-" + hashlib.sha256(identity.encode()).hexdigest()[:40]

    def _digest(self, session_id: str, agent_id: Optional[str], generation: int, env: Mapping[str, str]) -> str:
        data = {
            "snapshot": self.snapshot,
            "os_user": self.os_user,
            "cpus": self.cpus,
            "memory_gb": self.memory_gb,
            "disk_gb": self.disk_gb,
            "block_network": self.block_network,
            "ttl_minutes": self.ttl_minutes,
            "auto_delete_interval": self.auto_delete_interval,
            "agent_id": agent_id,
            "session_id": session_id,
            "generation": generation,
            "env": dict(env),
        }
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    def _labels(
        self,
        session_id: str,
        agent_id: Optional[str],
        generation: int,
        digest: str,
        attempt_token: Optional[str] = None,
    ) -> Dict[str, str]:
        labels = {
            _LABEL + "namespace": self.namespace,
            _LABEL + "agent": agent_id or "",
            _LABEL + "session": session_id,
            _LABEL + "generation": str(generation),
            _LABEL + "config": digest,
        }
        if attempt_token is not None:
            labels[_LABEL + "attempt"] = attempt_token
        return labels

    @staticmethod
    def _state(sandbox: Any) -> str:
        raw = getattr(sandbox.state, "value", sandbox.state)
        if not isinstance(raw, str) or not raw or raw == "unknown_default_open_api":
            return "unknown"
        return "running" if raw.lower() == "started" else raw.lower()

    def _handle(self, sandbox: Any) -> SandboxHandle:
        labels = dict(sandbox.labels or {})
        if labels.get(_LABEL + "namespace") != self.namespace:
            raise SandboxError("Sandbox does not belong to this sandbox namespace")
        try:
            agent_id = labels[_LABEL + "agent"] or None
            session_id = labels[_LABEL + "session"]
            generation = int(labels[_LABEL + "generation"])
            digest = labels[_LABEL + "config"]
        except (KeyError, ValueError) as error:
            raise SandboxError("Sandbox has incomplete identity labels") from error
        if sandbox.name != self._name(session_id, agent_id, generation):
            raise SandboxError("Sandbox name does not match its identity labels; refusing the operation")
        return SandboxHandle(
            provider_ref=sandbox.id,
            name=sandbox.name,
            agent_id=agent_id,
            session_id=session_id,
            generation=generation,
            state=self._state(sandbox),
            config_digest=digest,
        )

    def _check_settings(self, sandbox: Any) -> None:
        """Compare what Daytona reports with what this provider asks for."""
        expected = {
            "snapshot": (sandbox.snapshot, self.snapshot),
            "network policy": (sandbox.network_block_all, self.block_network),
            "auto stop interval": (sandbox.auto_stop_interval, 0),
            "auto pause interval": (sandbox.auto_pause_interval, 0),
            "auto delete interval": (sandbox.auto_delete_interval, self.auto_delete_interval),
        }
        if self.os_user is not None:
            expected["user"] = (sandbox.user, self.os_user)
        for field, value in (("cpu", self.cpus), ("memory", self.memory_gb), ("disk", self.disk_gb)):
            if value is not None:
                expected[field] = (getattr(sandbox, field), value)
        for field, (actual, wanted) in expected.items():
            if type(actual) is not type(wanted) or actual != wanted:
                raise SandboxError(f"Sandbox {field} does not match the configuration")
        if self.ttl_minutes is not None and sandbox.auto_destroy_at is None:
            raise SandboxError("Sandbox lifetime does not match the configuration")

    async def _fetch(self, id_or_name: str) -> Optional[Any]:
        """The SDK sandbox, or None when Daytona reports it gone.

        Only a not-found for the sandbox itself or its destroyed state means gone. File and
        process not-found errors subclass it, and a failed lookup says nothing about absence.
        """
        sdk = self._sdk()
        try:
            sandbox = await self._call(lambda client: client.get(id_or_name, request_timeout=30))
        except Exception as error:
            if type(error) is sdk.DaytonaNotFoundError:
                return None
            raise SandboxError(f"Daytona lookup failed: {type(error).__name__}: {error}"[:500]) from error
        return None if self._state(sandbox) == "destroyed" else sandbox

    @staticmethod
    def _organization(client: Any) -> Optional[str]:
        """The organization the client's credentials belong to, as the service reports it."""
        from daytona_api_client import ApiKeysApi

        return ApiKeysApi(client._api_client).get_current_api_key(_request_timeout=30).organization_id

    async def ascope(self) -> Dict[str, str]:
        if self.target is None:
            raise SandboxError("Tracked Daytona creation needs an explicit target region")
        try:
            organization = await self._call(self._organization)
        except Exception as error:
            raise SandboxError(f"Daytona account identity unavailable: {type(error).__name__}") from error
        if not isinstance(organization, str) or not organization:
            raise SandboxError("Daytona reported no organization for these credentials")
        return {
            "namespace": self.namespace,
            "endpoint": hashlib.sha256((self.api_url or "default").encode()).hexdigest()[:16],
            "organization": organization,
            "target": self.target,
        }

    async def _check_scope(self, sandbox: Any) -> None:
        """Refuse a sandbox the service places outside the account and region these credentials verify."""
        scope = await self.ascope()
        if (sandbox.organization_id, sandbox.target) != (scope["organization"], scope["target"]):
            raise SandboxError("Sandbox belongs to another account or region; refusing to use it")

    @staticmethod
    def _check_attempt(sandbox: Any, attempt_token: str) -> None:
        if (sandbox.labels or {}).get(_LABEL + "attempt") != attempt_token:
            raise SandboxError("A sandbox with this identity belongs to another attempt; refusing to use it")

    async def afind_owned(
        self, session_id: str, *, agent_id: str, generation: int, attempt_token: str
    ) -> Optional[SandboxHandle]:
        sandbox = await self._fetch(self._name(session_id, agent_id, generation))
        if sandbox is None:
            return None
        await self._check_scope(sandbox)
        self._check_attempt(sandbox, attempt_token)
        return self._handle(sandbox)

    async def aget(self, provider_ref: str) -> Optional[SandboxHandle]:
        if not provider_ref or "\x00" in provider_ref:
            raise ValueError("Invalid Daytona sandbox reference")
        sandbox = await self._fetch(provider_ref)
        return None if sandbox is None else self._handle(sandbox)

    async def _owned(self, handle: SandboxHandle) -> Tuple[Any, Optional[SandboxHandle]]:
        """The SDK sandbox and its verified handle; both None when the sandbox is gone."""
        sandbox = await self._fetch(handle.provider_ref)
        if sandbox is None:
            return None, None
        current = self._handle(sandbox)
        if (
            current.provider_ref != handle.provider_ref
            or current.name != handle.name
            or current.agent_id != handle.agent_id
            or current.session_id != handle.session_id
            or current.generation != handle.generation
            or current.config_digest != handle.config_digest
        ):
            raise SandboxError("Sandbox identity changed; refusing the operation")
        return sandbox, current

    def _adopt(self, sandbox: Any, name: str, digest: str) -> SandboxHandle:
        """Return a handle for an existing or just-created sandbox once it is positively ours."""
        handle = self._handle(sandbox)
        if handle.name != name:
            raise SandboxError("Sandbox identity changed; refusing the operation")
        if handle.config_digest != digest:
            raise SandboxError("Sandbox generation already exists with different configuration")
        self._check_settings(sandbox)
        if handle.state == "paused":
            raise SandboxError("Sandbox generation is paused; resume it or destroy it")
        if handle.state != "running":
            raise SandboxError("Sandbox generation is not running; recovery requires a new generation")
        return handle

    def _definitive(self, error: Exception) -> bool:
        """Whether Daytona certainly rejected a create, so nothing was allocated."""
        sdk = self._sdk()
        names = (
            "DaytonaBadRequestError",
            "DaytonaAuthenticationError",
            "DaytonaAuthorizationError",
            "DaytonaForbiddenError",
            "DaytonaUnprocessableEntityError",
            "DaytonaRateLimitError",
        )
        return isinstance(error, tuple(getattr(sdk, name) for name in names if hasattr(sdk, name)))

    def _release(self, name: str) -> None:
        with self._unresolved_lock:
            self._unresolved.discard(name)

    async def acreate(
        self,
        session_id: str,
        *,
        agent_id: Optional[str] = None,
        generation: int = 1,
        env: Optional[Mapping[str, str]] = None,
        attempt_token: Optional[str] = None,
    ) -> SandboxHandle:
        values = _identity(session_id, agent_id, generation, env)
        name = self._name(session_id, agent_id, generation)
        digest = self._digest(session_id, agent_id, generation, values)
        # The reservation also covers the lookup, so two callers of one identity cannot both create.
        with self._unresolved_lock:
            unresolved = name in self._unresolved
            if not unresolved:
                self._unresolved.add(name)
        try:
            existing = await self._fetch(name)
        except BaseException as error:
            if not unresolved:
                self._release(name)
            if isinstance(error, Exception):
                raise SandboxCreateNotSent(f"{error} (before any create request)"[:500]) from error
            raise
        if existing is not None:
            self._release(name)
            if attempt_token is not None:
                self._check_attempt(existing, attempt_token)
                await self._check_scope(existing)
            return self._adopt(existing, name, digest)
        if unresolved:
            raise SandboxError(
                "A create for this sandbox generation is unresolved and Daytona does not show it yet; "
                "refusing to create it again"
            )
        try:
            sdk = self._sdk()
            params = sdk.CreateSandboxFromSnapshotParams(
                name=name,
                snapshot=self.snapshot,
                os_user=self.os_user,
                env_vars=values,
                labels=self._labels(session_id, agent_id, generation, digest, attempt_token),
                public=False,
                network_block_all=self.block_network,
                auto_stop_interval=0,
                auto_pause_interval=0,
                auto_delete_interval=self.auto_delete_interval,
                ttl_minutes=self.ttl_minutes,
            )
        except BaseException as error:
            self._release(name)
            if isinstance(error, Exception):
                raise SandboxCreateNotSent(
                    f"Daytona sandbox parameters were rejected before creation: {type(error).__name__}"
                ) from error
            raise
        try:
            sandbox = await self._call(lambda client: client.create(params, timeout=120))
        except Exception as error:
            if self._definitive(error):
                self._release(name)
                raise SandboxError(
                    f"Daytona rejected sandbox creation: {type(error).__name__}: {error}"[:500]
                ) from error
            # The reservation stays: the sandbox may still appear, and a later call adopts it.
            raise SandboxError(
                f"Daytona sandbox creation outcome is unknown ({type(error).__name__}: {error})"[:500]
            ) from error
        self._release(name)
        if attempt_token is not None:
            # A returned sandbox is trusted only where it was reported: not proven ours, so never deleted here.
            await self._check_scope(sandbox)
        try:
            return self._adopt(sandbox, name, digest)
        except SandboxError as rejected:
            # This call created it and it cannot be used, so leaving it would only bill until its lifetime ends.
            try:
                await _thread(sandbox.delete, timeout=_STOP_SECONDS, wait=False)
            except Exception as error:
                raise SandboxError(
                    f"{rejected}; removing it also failed and it may still be running: {type(error).__name__}: {error}"[
                        :1000
                    ]
                ) from rejected
            raise

    def _download(self, sandbox: Any, path: str, limit: int) -> bytes:
        # The SDK's CancelEvent is a structural type, so any threading.Event serves as the token.
        cancel = threading.Event()
        chunks, size = [], 0
        with closing(sandbox.fs.download_file_stream(path, _REQUEST_SECONDS, None, cancel)) as stream:
            for chunk in stream:
                size += len(chunk)
                if size > limit:
                    cancel.set()
                    raise SandboxError("Sandbox command reply exceeds its limit")
                chunks.append(chunk)
        return b"".join(chunks)

    async def _halt(self, handle: SandboxHandle) -> Optional[BaseException]:
        """Stop compute after an uncertain command, finishing even if the caller is cancelled."""
        return await _drain(asyncio.create_task(self.astop(handle)))

    async def _uncertain(self, handle: SandboxHandle, message: str, stop: bool) -> SandboxError:
        failure = await self._halt(handle) if stop else None
        if failure is not None:
            message += f"; stopping the sandbox also failed: {failure}"
        return SandboxError(message[:1000])

    async def aexec(
        self,
        handle: SandboxHandle,
        argv: Sequence[str],
        *,
        timeout: float = 60,
        max_output_bytes: int = 1_048_576,
        stdin: bytes = b"",
    ) -> ExecResult:
        return await self._aexec(handle, argv, timeout=timeout, max_output_bytes=max_output_bytes, stdin=stdin)

    async def _aexec(
        self,
        handle: SandboxHandle,
        argv: Sequence[str],
        *,
        timeout: float = 60,
        max_output_bytes: int = 1_048_576,
        stdin: bytes = b"",
        stop_on_failure: bool = True,
    ) -> ExecResult:
        """Run a command. With ``stop_on_failure`` an uncertain outcome stops the sandbox, since
        a dropped connection does not stop the remote command; runtime control requests pass False
        because they end on their own and leaving compute alone is the safe outcome for them."""
        if isinstance(argv, (str, bytes)) or not argv or any(not isinstance(arg, str) or "\x00" in arg for arg in argv):
            raise ValueError("Commands must be a nonempty sequence of strings")
        if not math.isfinite(timeout) or timeout <= 0 or not 1 <= max_output_bytes <= 4 * 1024 * 1024:
            raise ValueError("Timeout must be positive and output limit must be between 1 byte and 4 MiB")
        if not isinstance(stdin, bytes) or len(stdin) > 8 * 1024 * 1024:
            raise ValueError("Command stdin must be bytes no larger than 8 MiB")
        sandbox, current = await self._owned(handle)
        if current is None or current.state != "running":
            raise SandboxError("Sandbox is not running")
        request = json.dumps(
            {
                "argv": list(argv),
                "timeout": timeout,
                "max_output_bytes": max_output_bytes,
                "stdin": base64.b64encode(stdin).decode("ascii"),
            }
        ).encode()
        token = secrets.token_hex(16)
        request_path, reply_path = f"{self._staging}/agno-exec-{token}.req", f"{self._staging}/agno-exec-{token}.res"
        # The runner reads its request on stdin and writes the reply to a file, so neither the
        # request size nor the reply size depends on what the exec endpoint will carry.
        command = f"python -I -c {shlex.quote(_RUNNER)} < {shlex.quote(request_path)} > {shlex.quote(reply_path)}"
        try:
            await _thread(sandbox.fs.upload_file, request, request_path, timeout=_REQUEST_SECONDS)
        except Exception as error:
            # Nothing has run yet, so the sandbox is left as it is.
            raise SandboxError(f"Sandbox command staging failed: {type(error).__name__}: {error}"[:500]) from error
        try:
            outcome = await _thread(sandbox.process.exec, command, timeout=math.ceil(timeout) + 15)
        except asyncio.CancelledError as cancelled:
            # A dropped call does not stop the remote command; stop compute to bound it.
            failure = await self._halt(handle) if stop_on_failure else None
            if failure is not None:
                raise cancelled from failure
            raise
        except Exception as error:
            raise await self._uncertain(
                handle, f"Sandbox command transport failed: {type(error).__name__}: {error}", stop_on_failure
            ) from error
        try:
            if outcome.exit_code != 0:
                raise await self._uncertain(
                    handle,
                    "Sandbox command transport failed: " + str(outcome.result or "")[-500:],
                    stop_on_failure,
                )
            try:
                body = await _thread(self._download, sandbox, reply_path, 6 * max_output_bytes + 4096)
            except Exception as error:
                raise await self._uncertain(
                    handle, f"Sandbox command reply failed: {type(error).__name__}: {error}", stop_on_failure
                ) from error
            try:
                result = ExecResult(**json.loads(body))
            except (TypeError, ValueError) as error:
                raise await self._uncertain(
                    handle, "Sandbox returned an invalid command result", stop_on_failure
                ) from error
        finally:
            # The command has finished, so nothing can still need its staged files. Removal
            # is best effort: it must not replace the outcome.
            for path in (request_path, reply_path):
                with suppress(Exception):
                    await _thread(sandbox.fs.delete_file, path)
        if stop_on_failure and (result.timed_out or result.output_limited):
            await self.astop(handle)
        return result

    async def arpc(self, handle: SandboxHandle, operation: str, payload: bytes) -> ExecResult:
        """Runtime start/poll through the in-sandbox runtime, never stopping compute on a lost reply."""
        if operation not in ("start", "poll") or not isinstance(payload, bytes) or len(payload) > 1024 * 1024:
            raise ValueError("Runtime RPC requires start/poll and a payload no larger than 1 MiB")
        try:
            wait = float(json.loads(payload).get("wait", 0) or 0)
        except (ValueError, AttributeError):
            wait = 0.0
        return await self._aexec(
            handle,
            ["python", "-I", "-m", "agno.sandbox.runtime", operation],
            timeout=15 + min(max(wait, 0.0), 30.0),
            max_output_bytes=4 * 1024 * 1024,
            stdin=payload,
            stop_on_failure=False,
        )

    async def astop(self, handle: SandboxHandle) -> None:
        sandbox, current = await self._owned(handle)
        if current is None or current.state in ("stopped", "stopping", "destroying"):
            return
        try:
            await _thread(sandbox.stop, timeout=_STOP_SECONDS)
        except Exception as error:
            raise SandboxError(f"Daytona stop failed: {type(error).__name__}: {error}"[:500]) from error

    async def adestroy(self, handle: SandboxHandle) -> None:
        sandbox, current = await self._owned(handle)
        if current is None:
            return
        failure: Optional[Exception] = None
        try:
            await _thread(sandbox.delete, timeout=_STOP_SECONDS, wait=False)
        except Exception as error:
            # A lost reply may still have deleted it, so only a later lookup decides.
            failure = error
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._DESTROY_SECONDS
        while await self._fetch(handle.provider_ref) is not None:
            if loop.time() >= deadline:
                raise SandboxError("Daytona sandbox removal not confirmed; it is still present") from failure
            await asyncio.sleep(self._DESTROY_POLL_SECONDS)
        # Seen, deleted and observed gone: only now is a create for this identity allowed again.
        self._release(handle.name)
