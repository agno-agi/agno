"""Linux runtime protocol. Execute in the sandbox image, never on an AgentOS API host.

The compute provider authenticates transport. This process has no control-plane
credentials. Its journal reports execution finished, not durable run completion.
"""

from __future__ import annotations

import argparse
import asyncio
import fcntl
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from agno.sandbox.base import SandboxError
from agno.sandbox.protocol import NATIVE_SESSION_KEYS
from agno.sandbox.protocol import validate_request as _validate

_VERSION = 1
# The bearer token the host must present to this container's server. The server reads it
# once and drops it from its environment; workers are spawned without it.
_TOKEN_ENV = "AGNO_SANDBOX_RUNTIME_TOKEN"
_MAX_REQUEST = 1024 * 1024
_MAX_FRAME = 256 * 1024
_MAX_RESULT = 1024 * 1024

# A long run's payload is dominated by tool results, not by its answer. Trim them
# instead of discarding the whole run when the encoded result is over the limit.
_TRUNCATION_MARKER = "\n\n[tool result truncated by the sandbox runtime]"
_MIN_TOOL_RESULT_CHARS = 2_000
_MAX_JOURNAL = 16 * 1024 * 1024
_TERMINAL_EVENTS = {"RunCompleted", "RunError", "RunCancelled"}


def _encode(value: Any) -> bytes:
    return json.dumps(value, allow_nan=False, separators=(",", ":")).encode()


def _trim_tool_results(run: Dict[str, Any], cap: int) -> int:
    """Shorten every tool result and tool message longer than ``cap`` characters."""
    trimmed = 0
    tools = run.get("tools")
    if isinstance(tools, list):
        for tool in tools:
            if isinstance(tool, dict):
                text = tool.get("result")
                if isinstance(text, str) and len(text) > cap:
                    tool["result"] = text[:cap] + _TRUNCATION_MARKER
                    trimmed += 1
    messages = run.get("messages")
    if isinstance(messages, list):
        for message in messages:
            if isinstance(message, dict) and message.get("role") == "tool":
                text = message.get("content")
                if isinstance(text, str) and len(text) > cap:
                    message["content"] = text[:cap] + _TRUNCATION_MARKER
                    trimmed += 1
    return trimmed


def _fit_result(result: Dict[str, Any], limit: int = _MAX_RESULT) -> Dict[str, Any]:
    """Trim oversized tool results so a long run still returns its answer.

    Only tool results and tool messages over the current cap are shortened; the run's
    answer and every other field are left as they are. The cap halves until the encoded
    result fits or reaches its floor, so a run that cannot be trimmed still fails loudly.
    """
    run = result.get("run")
    if not isinstance(run, dict):
        return result
    cap = limit // 8
    total = 0
    while len(_encode(result)) > limit and cap >= _MIN_TOOL_RESULT_CHARS:
        trimmed = _trim_tool_results(run, cap)
        if not trimmed:
            break
        total += trimmed
        cap //= 2
    if total:
        result["truncated_tool_results"] = total
    return result


def _atomic(path: Path, data: bytes) -> None:
    temporary = path.with_suffix(".tmp")
    with temporary.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _job(root: Path, execution_id: str) -> Path:
    if not isinstance(execution_id, str) or not execution_id or len(execution_id) > 256:
        raise ValueError("Invalid runtime execution identity")
    return root / "jobs" / hashlib.sha256(execution_id.encode()).hexdigest()


class NativeStateMissing(SandboxError):
    """The sandbox does not hold the native conversation the caller expects. The model never
    ran; the caller treats this as a failed restore, not a failed turn."""


def _check_native_session_id(agent: Any, request: Dict[str, Any]) -> None:
    """Refuse to run when the caller expects an existing native conversation and the local
    database does not record exactly that one. This is the only check that catches a lost
    database: with no session row the adapter would treat the turn as a new conversation."""
    expected = request.get("native_session_id")
    if expected is None:
        return
    session = agent.get_session(request["session_id"], user_id=request.get("user_id"))
    found = (session.session_data or {}).get(NATIVE_SESSION_KEYS[request["sdk"]]) if session is not None else None
    _require_native(expected, found)


def _require_native(expected: str, found: Optional[str]) -> None:
    if found != expected:
        raise NativeStateMissing(
            "Sandbox native state does not match the session: expected "
            + ("the native conversation " + expected)
            + (", found " + found if found else ", found none")
        )


@contextmanager
def _lock(path: Path) -> Iterator[None]:
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SandboxError("Runtime session already has a writer") from error
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def _process_start(pid: int) -> str | None:
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return None if fields[0] == "Z" else fields[19]
    except (FileNotFoundError, IndexError):
        return None


_CGROUP = Path("/sys/fs/cgroup")


def _memory_events() -> Optional[Dict[str, int]]:
    """This sandbox's own out-of-memory counters, from its cgroup v2 ``memory.events``.

    ``oom_kill`` counts the processes the kernel killed in the sandbox for memory, whichever
    memory ran out: the sandbox's own limit or the host's. ``oom`` counts the times the
    sandbox's own limit left an allocation nothing to use. None where they cannot be read.
    """
    try:
        events = {}
        for line in (_CGROUP / "memory.events").read_text().splitlines():
            key, _, value = line.partition(" ")
            events[key] = value
        return {"oom_kill": int(events["oom_kill"]), "oom": int(events["oom"])}
    except (OSError, ValueError, KeyError):
        return None


def _memory_note(before: Optional[Dict[str, int]]) -> str:
    """One or two sentences saying the kernel killed processes for memory since ``before``, else nothing.

    A process the kernel kills only reports "exit code -9" or disappears, which does not say
    that memory was the cause. The sandbox's limit is named only when the sandbox itself
    reached it: the kernel also kills a sandbox's processes when the host runs out of memory,
    and raising the sandbox's limit makes that worse.
    """
    after = _memory_events()
    if before is None or after is None or after["oom_kill"] <= before["oom_kill"]:
        return ""
    count = after["oom_kill"] - before["oom_kill"]
    killed = f"the kernel killed {count} process{'es' if count != 1 else ''}"
    if after["oom"] <= before["oom"]:
        return (
            f"During this turn {killed} in the sandbox (out of memory). The sandbox had not reached "
            "its own memory limit, so memory ran out outside it, on the host that runs it."
        )
    try:
        limit = f"its {int((_CGROUP / 'memory.max').read_text()) // (1024 * 1024)} MB memory limit"
    except (OSError, ValueError):
        limit = "its memory limit"
    return (
        f"The sandbox reached {limit} during this turn and {killed} (out of memory). Files on the "
        "sandbox's in-memory filesystems count toward that limit."
    )


def _with_memory_note(error: str, before: Optional[Dict[str, int]]) -> str:
    """A failed turn's error, followed by the memory note when there is one."""
    note = _memory_note(before)
    return f"{error.rstrip('. ')}. {note}" if note else error


def _start(root: Path, request: Dict[str, Any]) -> Dict[str, Any]:
    _validate(request)
    if _process_start(os.getpid()) is None:
        raise SandboxError("Sandbox runtime requires Linux process identity tracking")
    (root / "jobs").mkdir(parents=True, exist_ok=True)
    directory = _job(root, request["execution_id"])
    payload = _encode(request)
    with _lock(root / "dispatch.lock"):
        identity_path = root / "identity.json"
        identity = _encode({key: request[key] for key in ("agent_id", "session_id")})
        if identity_path.exists() and identity_path.read_bytes() != identity:
            raise SandboxError("A runtime computer belongs to exactly one agent/session")
        if not identity_path.exists():
            _atomic(identity_path, identity)
        if directory.exists():
            if (directory / "request.json").read_bytes() != payload:
                raise SandboxError("Execution identity already exists with different input")
            return {"version": _VERSION, "execution_id": request["execution_id"], "accepted": True}
        directory.mkdir(mode=0o700)
        _atomic(directory / "request.json", payload)
        _atomic(directory / "status.json", _encode({"phase": "starting", "created_at": time.time()}))
        try:
            subprocess.Popen(
                [sys.executable, "-I", "-m", "agno.sandbox.runtime", "worker", str(directory)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
                env=_worker_env(),
            )
        except Exception as error:
            _atomic(directory / "result.json", _encode({"type": "execution_error", "error": str(error)}))
            raise
    return {"version": _VERSION, "execution_id": request["execution_id"], "accepted": True}


def _worker_env() -> Dict[str, str]:
    """The worker's environment: everything the container has, minus the control token."""
    return {key: value for key, value in os.environ.items() if key != _TOKEN_ENV}


# An oversize event's text is never cut below this many characters. Run, session and agent ids
# are shorter, so the host still finds the identity it checks on every event.
_MIN_EVENT_TEXT = 1024


def _frame(event: Dict[str, Any]) -> bytes:
    return _encode({"type": "event", "event": event}) + b"\n"


def _shorten(value: Any, keep: int) -> Any:
    """``value`` with every string longer than ``keep`` characters cut in the middle.

    The start and the end are kept, because a command's output often ends with its error, and
    a line between them says how much was cut and why.
    """
    if isinstance(value, str) and len(value) > keep:
        head = keep // 2
        return (
            f"{value[:head]}\n[... {len(value) - keep} of {len(value)} characters cut here: this event was "
            f"larger than the sandbox runtime allows for one event ...]\n{value[len(value) - (keep - head) :]}"
        )
    if isinstance(value, dict):
        return {key: _shorten(item, keep) for key, item in value.items()}
    if isinstance(value, list):
        return [_shorten(item, keep) for item in value]
    return value


def _shorten_event(event: Dict[str, Any], keep: int) -> Dict[str, Any]:
    """``event`` shortened, with a permission request it carries left whole.

    A paused event holds every tool call of the turn so far, so earlier output can put it over
    the limit. It also holds the action a person is asked to confirm: in the request, in its
    requirement and in the waiting tool call. The host checks that action against the digest
    taken of it here, so a cut there would make the request impossible to confirm.
    """
    request = event.get("external_agent_request")
    if not isinstance(request, dict):
        return _shorten(event, keep)
    waiting = request.get("tool_call_id")
    shortened: Dict[str, Any] = {}
    for key, value in event.items():
        if key in ("external_agent_request", "requirements"):
            shortened[key] = value
        elif key == "tools" and isinstance(value, list):
            shortened[key] = [
                tool if isinstance(tool, dict) and tool.get("tool_call_id") == waiting else _shorten(tool, keep)
                for tool in value
            ]
        else:
            shortened[key] = _shorten(value, keep)
    return shortened


def _fit(event: Dict[str, Any]) -> bytes:
    """The event's journal frame, with its long text shortened when the frame is over its limit.

    One event carries whatever the harness produced in one step, such as a command's whole
    output, and that has no bound. Refusing the event would end a turn whose work is otherwise
    fine, so its long strings are cut instead, further each time until the frame fits. An event
    that is still too large with every string at ``_MIN_EVENT_TEXT`` is returned as it is, for
    the caller to refuse.
    """
    payload = _frame(event)
    keep = _MAX_FRAME // 4
    while len(payload) > _MAX_FRAME and keep >= _MIN_EVENT_TEXT:
        shortened = _frame(_shorten_event(event, keep))
        if len(shortened) <= _MAX_FRAME:
            return shortened
        keep //= 2
    return payload


def _append(directory: Path, event: Dict[str, Any]) -> None:
    payload = _fit(event)
    if len(payload) > _MAX_FRAME:
        raise SandboxError("Runtime event exceeds its frame limit")
    path = directory / "events.jsonl"
    with path.open("ab") as stream:
        if stream.tell() + len(payload) > _MAX_JOURNAL:
            raise SandboxError("Runtime event journal exceeds its limit")
        stream.write(payload)
        stream.flush()


async def _fixture(directory: Path, request: Dict[str, Any]) -> Dict[str, Any]:
    # A stand-in native conversation: its id lives in the checkpointed native root, like an SDK's.
    native = directory.parent.parent / "native"
    native.mkdir(exist_ok=True)
    marker = native / "fixture-session"
    found = marker.read_text() if marker.exists() else None
    if request.get("native_session_id") is not None:
        _require_native(request["native_session_id"], found)
    if found is None:
        found = hashlib.sha256(request["session_id"].encode() + os.urandom(16)).hexdigest()[:32]
        marker.write_text(found)
    workspace = Path(os.environ.get("AGNO_SANDBOX_WORKSPACE", "/workspace"))
    workspace.mkdir(exist_ok=True)
    if request.get("media"):
        from agno.agents._media import stage_media
        from agno.sandbox.media import decode_media

        stage_media(workspace, request["run_id"], decode_media(request["media"]))
    with (workspace / "fixture-effects.txt").open("a") as stream:
        stream.write(request["run_id"] + "\n")
    # What the agent's tools would see: the names of our own variables in this environment.
    (workspace / "fixture-env.txt").write_text("\n".join(sorted(k for k in os.environ if k.startswith("AGNO_SANDBOX"))))
    config = request.get("config", {})
    delay, steps = float(config.get("delay", 0)), int(config.get("steps", 1))
    identity = {"run_id": request["run_id"], "session_id": request["session_id"], "agent_id": request["agent_id"]}
    # With steps, the turn streams: one event per step spaced over the delay, then the final
    # content. With the default of one step it is a single event after the delay.
    for step in range(1, steps):
        await asyncio.sleep(delay / steps)
        _append(directory, {"event": "RunContent", "content": f"step {step} of {steps}", **identity})
    await asyncio.sleep(delay / steps)
    _append(directory, {"event": "RunContent", "content": request["input"], **identity})
    return {
        "type": "execution_finished",
        "run": {
            "run_id": request["run_id"],
            "session_id": request["session_id"],
            "agent_id": request["agent_id"],
            "user_id": request.get("user_id"),
            "status": "COMPLETED",
            "content": request["input"],
        },
        "session": {
            "session_id": request["session_id"],
            "user_id": request.get("user_id"),
            "session_data": {"fixture": True, NATIVE_SESSION_KEYS["fixture"]: found},
        },
    }


def _agent(request: Dict[str, Any], native: Path) -> Any:
    from agno.db.sqlite import SqliteDb

    # This local database is native runtime state, not the authoritative service
    # database. It has no network credentials and is checkpointed after SDK drain.
    db = SqliteDb(db_file=str(native / "history.db"))
    config = dict(request.get("config", {}))
    config.pop("_native_hitl", None)
    nested_hitl = config.pop("_nested_native_hitl", False)
    config.pop("repository", None)
    config.pop("repositories", None)
    note = request.get("_sandbox_note")
    prompt_copy: Optional[str] = None
    if note and request["sdk"] == "claude":
        prompt = config.get("system_prompt")
        if prompt is None or isinstance(prompt, str):
            config["system_prompt"] = (prompt + "\n\n" if prompt else "") + note
        elif isinstance(prompt, dict) and prompt.get("type") == "preset":
            config["system_prompt"] = {
                **prompt,
                "append": (prompt["append"] + "\n\n" if prompt.get("append") else "") + note,
            }
        elif isinstance(prompt, dict) and prompt.get("type") == "custom" and isinstance(prompt.get("prompt"), str):
            config["system_prompt"] = {**prompt, "prompt": prompt["prompt"] + "\n\n" + note}
        elif isinstance(prompt, dict) and prompt.get("type") == "file" and isinstance(prompt.get("path"), str):
            # The note is added to a copy of the file, removed when the turn ends. It stays a file: the SDK
            # passes inline text as one command-line argument, which a long prompt overflows. A relative path
            # is read from the directory Claude is started in, as Claude reads it.
            location = Path(prompt["path"])
            if not location.is_absolute():
                location = Path(request.get("_sandbox_cwd") or "/workspace") / location
            try:
                text = location.read_text()
            except (OSError, UnicodeDecodeError):
                print(
                    f"sandbox note left out: system prompt file {prompt['path']} cannot be read here",
                    file=sys.stderr,
                    flush=True,
                )
            else:
                # A file of this turn's own, never the configured one, and not saved with the session.
                handle, combined = tempfile.mkstemp(prefix="agno-system-prompt-", suffix=".md")
                with os.fdopen(handle, "w") as stream:
                    stream.write((text + "\n\n" if text else "") + note)
                config["system_prompt"] = {"type": "file", "path": combined}
                prompt_copy = combined
    elif note:
        config["instructions"] = (config["instructions"] + "\n\n" if config.get("instructions") else "") + note
    config.update(
        id=request["agent_id"],
        cwd=request.get("_sandbox_cwd") or "/workspace",
        db=db,
        retries=0,
        keep_uploads=True,
        require_native_resume=True,
        strict_persistence=True,
        store_events=True,
    )
    try:
        if request["sdk"] == "claude":
            from agno.agents.claude import ClaudeAgent

            agent: Any = ClaudeAgent(**config)
        else:
            from agno.agents.codex import CodexAgent

            agent = CodexAgent(**config)
    except BaseException:
        if prompt_copy is not None:
            Path(prompt_copy).unlink(missing_ok=True)
        raise
    agent._nested_native_hitl = nested_hitl
    agent._sandbox_prompt_copy = prompt_copy
    return agent


def _release(agent: Any) -> None:
    """Close the agent's local database and remove the prompt copy made for this turn."""
    try:
        agent.db.db_engine.dispose()
    finally:
        copy = getattr(agent, "_sandbox_prompt_copy", None)
        if copy:
            Path(copy).unlink(missing_ok=True)


async def _prepare_codex(native: Path) -> None:
    # The Codex CLI refuses to start when CODEX_HOME names a missing directory.
    home = native / "codex"
    if home.is_symlink() or (home.exists() and not home.is_dir()):
        raise SandboxError("CODEX_HOME must be a directory; remove the file at native/codex")
    home.mkdir(exist_ok=True)


def _codex_login_needed(native: Path, api_key: str) -> bool:
    """Whether Codex needs logging in with the configured key.

    The Codex app server reads a stored login, not OPENAI_API_KEY. Checkpoints never
    contain auth.json, so a restored computer always logs in. A stored ChatGPT login
    is the user's choice and is kept; a stored API key different from the configured
    one, or an unreadable file, is replaced.
    """
    try:
        stored = json.loads((native / "codex" / "auth.json").read_text())
    except (OSError, ValueError):
        return True
    if not isinstance(stored, dict):
        return True
    if stored.get("tokens"):
        return False
    return stored.get("OPENAI_API_KEY") != api_key


async def _login_codex(agent: Any, api_key: str) -> None:
    """Log Codex in with the configured key."""
    try:
        await agent.alogin_api_key(api_key)
    except Exception as error:
        # The run error is journaled, so it must never carry the key.
        message = str(error).replace(api_key, "[redacted]")
        raise SandboxError("Codex login failed: " + message[:500]) from None


def _listed_repositories(request: Dict[str, Any]) -> list:
    """The repositories the agent has ready: one travels as ``repository``, several as ``repositories``."""
    config = request.get("config", {})
    if config.get("repository") is not None:
        return [config["repository"]]
    return list(config.get("repositories") or [])


async def _execute(directory: Path, request: Dict[str, Any], waits: Optional[set] = None) -> Dict[str, Any]:
    from agno.sandbox.repository import (
        RepositoryPreparationError,
        _aprepare,
        agent_note,
        git_sign_in,
        validate_repository_override,
    )

    native = directory.parent.parent / "native"
    workspace = Path(os.environ.get("AGNO_SANDBOX_WORKSPACE", "/workspace"))
    repositories = _listed_repositories(request)
    override = validate_repository_override(request.get("metadata"), repositories[0] if repositories else None)
    try:
        state = await _aprepare(
            repositories, workspace, native, resume=request.get("native_session_id") is not None, override=override
        )
    except asyncio.CancelledError:
        # Preparation drains its filesystem work before cancellation propagates. No
        # harness has started, so the worker's execution deadline is safe to retry.
        raise RepositoryPreparationError("Repository preparation interrupted before model execution") from None
    request = {**request, "_sandbox_cwd": state["cwd"], "_sandbox_note": agent_note(state, str(workspace))}
    await asyncio.to_thread(git_sign_in, native)
    result = (
        await _execute_harness(directory, request, waits)
        if waits is not None
        else await _execute_harness(directory, request)
    )
    prepared = [entry for entry in state["repositories"] if entry.get("commit") and entry.get("url")]
    if prepared:
        # The commit the first ready repository was cloned at.
        result["repository"] = {key: prepared[0][key] for key in ("url", "branch", "commit") if key in prepared[0]}
    failed = [
        {"url": entry["url"], "error": entry["error"]}
        for entry in state["repositories"]
        if entry.get("error") and entry.get("url")
    ]
    if failed:
        result["repositories_not_cloned"] = failed
    return result


def _report_workspace(result: Dict[str, Any]) -> None:
    """Add every repository in the workspace as the turn left it, cloned for the agent or by it.

    It runs after the turn and outside the turn's time limit, with a few seconds of its own. The answer
    is in hand by then: whatever this meets, the result is returned as it is.
    """
    from agno.sandbox.repository import _workspace_repositories

    if result.get("type") != "execution_finished":
        return
    try:
        found = _workspace_repositories(Path(os.environ.get("AGNO_SANDBOX_WORKSPACE", "/workspace")))
    except Exception:
        return
    if found:
        result["repositories"] = found


async def _execute_harness(directory: Path, request: Dict[str, Any], waits: Optional[set] = None) -> Dict[str, Any]:
    if request["sdk"] == "fixture":
        return await _fixture(directory, request)
    from agno.run.agent import RunOutput
    from agno.sandbox.media import decode_media

    native = directory.parent.parent / "native"
    native.mkdir(exist_ok=True)
    os.environ["HOME"] = str(native)
    os.environ["CODEX_HOME"] = str(native / "codex")
    if request["sdk"] == "codex":
        await _prepare_codex(native)

    agent = _agent(request, native)
    run = None
    try:
        # Before anything reaches the model: the state on disk must be the state the caller
        # restored. A mismatch is a restore problem and is reported as one.
        _check_native_session_id(agent, request)
        api_key = os.environ.get("OPENAI_API_KEY")
        if request["sdk"] == "codex" and api_key and _codex_login_needed(native, api_key):
            await _login_codex(agent, api_key)
        async for event in agent.arun(
            request["input"],
            run_id=request["run_id"],
            session_id=request["session_id"],
            user_id=request.get("user_id"),
            stream=True,
            stream_events=True,
            yield_run_output=True,
            **decode_media(request.get("media", [])),
        ):
            if isinstance(event, RunOutput):
                run = event
            elif event.event not in _TERMINAL_EVENTS:
                if waits is not None:
                    if event.event == "RunPaused" and getattr(event, "external_agent_request", None):
                        waits.add(event.external_agent_request["tool_call_id"])
                    elif event.event == "RunContinued":
                        waits.discard(getattr(event, "external_agent_request_id", None))
                _append(directory, event.to_dict())
        if run is None:
            raise SandboxError("SDK runtime did not produce an execution result")
        session = agent.get_session(request["session_id"], user_id=request.get("user_id"))
        if session is None:
            raise SandboxError("SDK runtime did not retain native session metadata")
        persisted = agent.db.get_run(request["run_id"])
        if (
            persisted is None
            or RunOutput.from_dict(persisted.to_dict()).to_dict() != RunOutput.from_dict(run.to_dict()).to_dict()
        ):
            raise SandboxError("SDK runtime did not durably retain its exact execution result")
        return {"type": "execution_finished", "run": run.to_dict(), "session": session.to_dict(include_runs=False)}
    finally:
        _release(agent)


def _worker(directory: Path) -> None:
    request = json.loads((directory / "request.json").read_bytes())
    root = directory.parent.parent
    # Read before the turn, so a kill is only reported for the turn it happened in.
    memory_events = _memory_events()
    try:
        _validate(request)
        with _lock(root / "execution.lock"):
            _atomic(
                directory / "status.json",
                _encode(
                    {
                        "phase": "running",
                        "pid": os.getpid(),
                        "start": _process_start(os.getpid()),
                        "memory_events": memory_events,
                    }
                ),
            )

            async def bounded_execute() -> Dict[str, Any]:
                if not request.get("config", {}).get("_native_hitl", False):
                    return await asyncio.wait_for(_execute(directory, request), request.get("execution_timeout", 900))
                from agno.agents._hitl import wait_for_execution

                waits: set = set()
                task = asyncio.create_task(_execute(directory, request, waits))
                try:
                    finished = await wait_for_execution(
                        task,
                        request.get("execution_timeout", 900),
                        request["config"].get("hitl_timeout", 900),
                        lambda: bool(waits),
                    )
                    if not finished:
                        raise TimeoutError("Runtime active or confirmation-wait budget exceeded")
                    return task.result()
                finally:
                    task.cancel()
                    with suppress(asyncio.CancelledError):
                        await task

            result = asyncio.run(bounded_execute())
            _report_workspace(result)
            if (result.get("run") or {}).get("status") == "ERROR":
                # A harness whose command was killed ends its own run with that error. The run is
                # already stored as it is, so the reason travels beside it for the host to add.
                note = _memory_note(memory_events)
                if note:
                    result["memory_note"] = note
            result = _fit_result(result)
            payload = _encode(result)
            if len(payload) > _MAX_RESULT:
                raise SandboxError(f"Runtime execution result exceeds its limit ({len(payload)} bytes > {_MAX_RESULT})")
            _atomic(directory / "result.json", payload)
    except Exception as error:
        result = {
            "type": "execution_error",
            "error": _with_memory_note((str(error) or type(error).__name__)[:2000], memory_events),
        }
        from agno.sandbox.repository import RepositoryPreparationError

        if isinstance(error, RepositoryPreparationError):
            result["reason"] = "repository_preparation_failed"
        if isinstance(error, NativeStateMissing):
            # Machine-readable, so a coordinator retries the restore instead of the turn.
            result["reason"] = "native_state_missing"
        _atomic(directory / "result.json", _encode(result))


def _capabilities(request: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "version": _VERSION,
        "execution_id": request.get("execution_id"),
        "capabilities": ["native_hitl_v1"],
    }


def _resolve(root: Path, request: Dict[str, Any]) -> Dict[str, Any]:
    """Deliver one confirm or reject to the native request waiting in this runtime's execution.

    The decision is recorded on the runtime's paused run, which the waiting execution reads.
    """
    from agno.agents._hitl import record_decision
    from agno.agents.base import run_coroutine_sync

    directory = _job(root, request["execution_id"])
    original = json.loads((directory / "request.json").read_bytes())
    if any(request.get(key) != original.get(key) for key in ("run_id", "session_id", "agent_id", "execution_id")):
        raise SandboxError("Native execution identity mismatch")
    tool_call_id = request.get("tool_call_id")
    if not isinstance(tool_call_id, str) or not tool_call_id or len(tool_call_id) > 256:
        raise ValueError("Invalid native request identity")
    answers = request.get("answers")
    if answers is not None:
        if not isinstance(answers, list) or not all(
            isinstance(selected, list) and all(isinstance(value, str) for value in selected) for selected in answers
        ):
            raise ValueError("Native question answers must be lists of selections")
    elif not isinstance(request.get("confirmed"), bool):
        raise ValueError("A native decision must confirm or reject")
    if not isinstance(request.get("digest"), str) or not isinstance(request.get("owner"), str):
        raise ValueError("A native decision must name the request it answers")
    with _lock(directory / "hitl.lock"):
        state = json.loads((directory / "status.json").read_bytes())
        if (
            (directory / "result.json").exists()
            or state.get("phase") != "running"
            or _process_start(state["pid"]) != state.get("start")
        ):
            raise SandboxError("Native execution is no longer available")
        agent = _agent(original, root / "native")
        try:
            accepted = run_coroutine_sync(
                record_decision(
                    agent,
                    original["run_id"],
                    original["session_id"],
                    original.get("user_id"),
                    tool_call_id=tool_call_id,
                    confirmed=request.get("confirmed"),
                    answers=answers,
                    digest=request["digest"],
                    owner=request["owner"],
                )
            )
        except ValueError as error:
            raise SandboxError(str(error)) from error
        finally:
            _release(agent)
        if not accepted:
            raise SandboxError("Native request was already decided differently")
        return {"version": _VERSION, "execution_id": request["execution_id"], "accepted": True}


def _dispatch(root: Path, operation: str, request: Dict[str, Any]) -> Dict[str, Any]:
    if operation == "capabilities":
        return _capabilities(request)
    if operation == "resolve":
        return _resolve(root, request)
    return _start(root, request) if operation == "start" else _poll_wait(root, request)


def _poll(root: Path, execution_id: str, cursor: int) -> Dict[str, Any]:
    if type(cursor) is not int or cursor < 0:
        raise ValueError("Runtime cursor must be a nonnegative integer")
    directory = _job(root, execution_id)
    request = json.loads((directory / "request.json").read_bytes())
    if request["execution_id"] != execution_id:
        raise SandboxError("Runtime execution identity mismatch")
    # Snapshot the immutable finish marker before reading events. If completion
    # races this poll, the next poll drains its final events before exposing it.
    result_path = directory / "result.json"
    result_ready = result_path.exists()
    frames = []
    path = directory / "events.jsonl"
    if path.exists():
        with path.open("rb") as stream:
            if cursor > os.fstat(stream.fileno()).st_size:
                raise ValueError("Runtime cursor exceeds journal length")
            stream.seek(cursor)
            while stream.tell() - cursor < _MAX_FRAME:
                start = stream.tell()
                line = stream.readline(_MAX_FRAME + 1)
                if not line:
                    break
                if len(line) > _MAX_FRAME:
                    raise SandboxError("Runtime event exceeds its frame limit")
                if not line.endswith(b"\n"):
                    stream.seek(start)
                    break
                frames.append(json.loads(line))
            cursor = stream.tell()
            drained = not stream.read(1)
    else:
        if cursor:
            raise ValueError("Runtime journal has no such cursor")
        drained = True
    result = None
    if drained and result_ready:
        if result_path.stat().st_size > _MAX_RESULT:
            raise SandboxError("Runtime execution result exceeds its limit")
        result = json.loads(result_path.read_bytes())
    status = json.loads((directory / "status.json").read_bytes())
    if not result_path.exists():
        if status["phase"] == "running" and _process_start(status["pid"]) != status.get("start"):
            result = {
                "type": "execution_unknown",
                "error": _with_memory_note(
                    "Runtime worker disappeared; reconcile effects before retrying", status.get("memory_events")
                ),
            }
        elif status["phase"] == "starting" and time.time() - status["created_at"] > 30:
            result = {"type": "execution_unknown", "error": "Runtime dispatch outcome is unknown"}
    return {"version": _VERSION, "execution_id": execution_id, "cursor": cursor, "frames": frames, "result": result}


_MAX_WAIT = 30.0


def _poll_wait(root: Path, request: Dict[str, Any]) -> Dict[str, Any]:
    """Poll, holding the request open until there is something to return.

    ``wait`` seconds of long-polling inside the container replaces a tight loop of
    requests from the host: the reply goes out as soon as new journal bytes or the
    result exist, and an idle page costs one request per ``wait`` instead of many.
    """
    wait = request.get("wait", 0)
    if not isinstance(wait, (int, float)) or not math.isfinite(wait) or wait < 0:
        raise ValueError("Runtime poll wait must be a nonnegative number of seconds")
    deadline = time.monotonic() + min(float(wait), _MAX_WAIT)
    while True:
        page = _poll(root, request["execution_id"], request["cursor"])
        if page["frames"] or page["result"] is not None or time.monotonic() >= deadline:
            return page
        time.sleep(0.05)


def _serve(root: Path, port: int, token: Optional[str] = None) -> Any:
    """The runtime as a small HTTP server, run as the container's entrypoint.

    POST /start and POST /poll take the same JSON as the stdin operations and return
    the same JSON; GET /health answers once the server is up. The journal, locks and
    worker are unchanged: this only replaces a process spawn per request with a
    pooled connection, which is what keeps the Docker daemon out of the hot path.

    With a token, every request must carry it as a bearer credential. The provider
    generates one per container and hands it to the coordinator with the handle, so
    a port reachable beyond the host's loopback (a shared daemon, a hosted provider)
    answers only its owner. The agent inside the container can already write the
    journal, so the server grants it nothing new either way.
    """
    import hmac
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    expected = ("Bearer " + token).encode() if token else None

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        # Headers and body go out as two small writes; without TCP_NODELAY the second waits on
        # the peer's delayed ACK, which turns a millisecond poll into a forty millisecond one.
        disable_nagle_algorithm = True

        def log_message(self, *args: Any) -> None:
            return

        def _authorized(self) -> bool:
            if expected is None:
                return True
            presented = (self.headers.get("Authorization") or "").encode()
            if hmac.compare_digest(presented, expected):
                return True
            self._reply(401, {"error": "Runtime request is missing or carries the wrong token"})
            return False

        def _reply(self, status: int, body: Dict[str, Any]) -> None:
            payload = _encode(body)
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            if not self._authorized():
                return
            if self.path == "/health":
                self._reply(200, {"version": _VERSION, "ok": True})
            else:
                self._reply(404, {"error": "Unknown runtime operation"})

        def do_POST(self) -> None:
            if not self._authorized():
                return
            if self.path not in ("/start", "/poll", "/resolve", "/capabilities"):
                self._reply(404, {"error": "Unknown runtime operation"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > _MAX_REQUEST:
                self._reply(413, {"error": "Runtime request exceeds its limit"})
                return
            try:
                request = json.loads(self.rfile.read(length))
                if not isinstance(request, dict):
                    raise ValueError("Runtime request must be a JSON object")
                result = _dispatch(root, self.path.lstrip("/"), request)
            except (ValueError, KeyError, TypeError) as error:
                self._reply(400, {"error": str(error) or type(error).__name__})
            except SandboxError as error:
                self._reply(409, {"error": str(error)})
            except Exception as error:
                self._reply(500, {"error": (str(error) or type(error).__name__)[:2000]})
            else:
                self._reply(200, result)

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def server_bind(self) -> None:
            # The stdlib resolves the bind address's FQDN here, a reverse DNS lookup that can
            # stall for seconds in a container with no resolver. The name is never used.
            import socketserver

            socketserver.TCPServer.server_bind(self)
            self.server_name = "sandbox-runtime"
            self.server_port = self.server_address[1]

    return Server(("0.0.0.0", port), Handler)


def _supervise(port: int) -> None:
    """Keep the runtime server alive as a child; the container's main process.

    The server is the least important process in the container and the turn's worker the
    most. If the server were the main process, its crash would stop the container and kill
    the turn. As a child of this loop it is restarted with backoff, workers are untouched
    (they run detached, reparented to init), and the host sees a short gap that the
    cursor-based reconnect absorbs. SIGTERM, which Docker sends on stop, ends the server
    and this loop; Docker then ends whatever else is running.
    """
    import signal

    stopping = False
    child: Optional[subprocess.Popen[bytes]] = None

    def stop(signum: int, frame: Any) -> None:
        nonlocal stopping
        stopping = True
        if child is not None and child.poll() is None:
            child.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    # The token is handed to the server on stdin, not in its environment, so the serving
    # process never carries it in /proc/<pid>/environ. This process's own exec-time
    # environment still shows it, as does PID 1's; only a separate UID hides those.
    token = os.environ.pop(_TOKEN_ENV, None) or None
    argv = [sys.executable, "-I", "-m", "agno.sandbox.runtime", "serve", "--port", str(port)]
    if token is not None:
        argv.append("--token-stdin")
    delay = 0.2
    while not stopping:
        started = time.monotonic()
        child = subprocess.Popen(
            argv, stdin=subprocess.PIPE if token is not None else subprocess.DEVNULL, env=dict(os.environ)
        )
        if token is not None and child.stdin is not None:
            with suppress(BrokenPipeError, OSError):
                child.stdin.write((token + "\n").encode())
                child.stdin.close()
        code = child.wait()
        if stopping:
            break
        # A server that ran for a while gets a fresh backoff; a crash loop backs off up to 5 s.
        delay = 0.2 if time.monotonic() - started > 10 else min(delay * 2, 5.0)
        print(f"sandbox runtime server exited with {code}; restarting in {delay:.1f}s", file=sys.stderr, flush=True)
        time.sleep(delay)


def _take_token(from_stdin: bool = False) -> Optional[str]:
    """Read the control token: one line on stdin when the supervisor hands it over, otherwise
    the environment, which is then cleared so nothing spawned later inherits it. Never the
    command line, which is visible in ps."""
    if from_stdin:
        token = sys.stdin.readline().strip() or None
    else:
        token = os.environ.pop(_TOKEN_ENV, None) or None
    if token is None:
        # Acceptable only when the port is unreachable beyond the host's loopback.
        print("sandbox runtime server has no token: every reachable caller is accepted", file=sys.stderr, flush=True)
    return token


def main() -> None:
    parser = argparse.ArgumentParser(description="Sandbox runtime protocol")
    parser.add_argument(
        "operation", choices=("start", "poll", "resolve", "capabilities", "worker", "serve", "supervise")
    )
    parser.add_argument("directory", nargs="?")
    parser.add_argument("--port", type=int, default=int(os.environ.get("AGNO_SANDBOX_RUNTIME_PORT", "8765")))
    parser.add_argument("--token-stdin", action="store_true", help="read the control token from the first stdin line")
    args = parser.parse_args()
    root = Path(os.environ.get("AGNO_SANDBOX_RUNTIME_DIR", "/runtime"))
    if args.operation == "worker":
        _worker(Path(args.directory))
        return
    if args.operation == "supervise":
        _supervise(args.port)
        return
    if args.operation == "serve":
        _serve(root, args.port, _take_token(from_stdin=args.token_stdin)).serve_forever()
        return
    request = json.loads(sys.stdin.buffer.read(_MAX_REQUEST + 1))
    result = _dispatch(root, args.operation, request)
    print(_encode(result).decode())


if __name__ == "__main__":
    main()
