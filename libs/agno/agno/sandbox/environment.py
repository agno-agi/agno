"""Application-owned credentials for one sandbox conversation."""

import hashlib
import json
import os
import re
import stat
from dataclasses import fields, is_dataclass
from pathlib import Path, PurePath
from typing import Any, Callable, Dict, Iterator, Mapping, Optional, Sequence, Union

from pydantic import BaseModel

from agno.sandbox.base import SandboxError

# The application can supply integration credentials, never change the harness,
# its sign-in, the runtime, or the commands used to prepare repositories.
_RESERVED_PREFIXES = (
    "AGNO_",
    "ANTHROPIC_",
    "CLAUDE_",
    "OPENAI_",
    "CODEX_",
    "AWS_",
    "AZURE_",
    "GOOGLE_",
    "GCP_",
    "BEDROCK_",
    "AGENTCORE_",
    "DOCKER_",
    "OTEL_",
    "GEMINI_",
    "CLOUD_ML_",
    "VERTEX_",
    "GIT_",
    "SSH_",
    "LD_",
    "DYLD_",
    "PYTHON",
    "XDG_",
    "BASH_",
    "NODE_",
)
_RESERVED = {
    "HOME",
    "PATH",
    "PWD",
    "OLDPWD",
    "SHELL",
    "ENV",
    "USER",
    "LOGNAME",
    "TMPDIR",
    "IFS",
    "CDPATH",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "GH_CONFIG_DIR",
    "GH_HOST",
    "GH_DEBUG",
    "SHELLOPTS",
}


class SandboxEnv:
    """A trusted Python provider of integration secrets. Return None for a key to unset it.

    Steps with the same session name and agent share a conversation within a workflow
    session. Direct calls still use their explicit session_id. Changing credentials
    (including rotation) requires a new session. Providers take no run or model input.
    """

    __slots__ = ("_session", "_provider")

    def __init__(self, session: str, provider: Callable[[], Mapping[str, Optional[str]]]):
        if not isinstance(session, str) or not re.fullmatch(r"[\w.-]{1,64}", session) or not callable(provider):
            raise ValueError("SandboxEnv requires a stable session name and a Python provider")
        self._session = session
        self._provider = provider

    @property
    def session(self) -> str:
        return self._session

    def _resolve(self, inherited: Mapping[str, str]) -> "_SessionEnv":
        values = dict(inherited)
        try:
            overrides = dict(self._provider())
        except Exception:
            raise ValueError("Sandbox environment provider failed") from None
        if not overrides:
            raise ValueError("Sandbox environment provider returned no overrides")
        for key, value in overrides.items():
            if (
                not isinstance(key, str)
                or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key)
                or key.upper().startswith(_RESERVED_PREFIXES)
                or key.upper() in _RESERVED
            ):
                raise ValueError("Invalid or protected sandbox environment variable")
            if value is None:
                values.pop(key, None)
            elif not isinstance(value, str) or any(char in value for char in "\0\r\n"):
                raise ValueError("Sandbox environment values must be single-line strings or None")
            elif value and len(value) < 4:
                raise ValueError(
                    "SandboxEnv credentials need at least four characters. Put short flags in sandbox.env."
                )
            else:
                values[key] = value
        return _SessionEnv(self.session, values, overrides)


class _SessionEnv(Mapping[str, str]):
    """The provider receives only the effective environment. Keep policy data on the host."""

    def __init__(self, session: str, values: Dict[str, str], overrides: Mapping[str, Optional[str]]):
        self._values = values
        self.unset = sorted(key for key, value in overrides.items() if value is None)
        self.secret_keys = sorted(key for key, value in overrides.items() if value)
        self.secrets = tuple(sorted({v for v in overrides.values() if v}, key=len, reverse=True))
        self.digest = hashlib.sha256(json.dumps([session, values, overrides], sort_keys=True).encode()).hexdigest()

    def __getitem__(self, key: str) -> str:
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return "<sandbox environment>"


class _SensitiveOutput(SandboxError):
    """Protocol data containing a credential cannot be safely published or used for approval."""


def _has_secret(value: Any, secrets: Sequence[str]) -> bool:
    if not secrets:
        return False
    if isinstance(value, PurePath):
        value = str(value)
    if isinstance(value, str):
        return any(secret in value for secret in secrets)
    if isinstance(value, bytes):
        return any(secret.encode() in value for secret in secrets)
    if isinstance(value, dict):
        return any(_has_secret(k, secrets) or _has_secret(v, secrets) for k, v in value.items())
    if isinstance(value, (tuple, list, set, frozenset)):
        return any(_has_secret(v, secrets) for v in value)
    if isinstance(value, BaseModel):
        return _has_secret(value.model_dump(mode="python"), secrets)
    if is_dataclass(value) and not isinstance(value, type):
        return any(_has_secret(getattr(value, field.name), secrets) for field in fields(value))
    return False


def _file_has_secret(path: Union[str, Path], secrets: Sequence[str]) -> bool:
    """Check an explicit local attachment without following symlinks or reading a FIFO."""
    needles = [secret.encode() for secret in secrets]
    if not needles:
        return False
    overlap = max(map(len, needles)) - 1
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("Sandbox local attachments must be regular files")
        tail = b""
        while chunk := stream.read(64 * 1024):
            block = tail + chunk
            if any(needle in block for needle in needles):
                return True
            tail = block[-overlap:] if overlap else b""
    return False


def _secret_spellings(secrets: Sequence[str]) -> set[str]:
    """Literal and JSON string representations used by the harness and native transcripts."""
    return {
        spelling
        for value in secrets
        if value
        for spelling in (value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1])
    }


def _redact(text: str, secrets: Sequence[str]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    return text


def _safe_event(event: Dict[str, Any], secrets: Sequence[str]) -> Optional[Dict[str, Any]]:
    if not secrets:
        return event
    # Text and reasoning deltas can split a credential at any byte. The host
    # publishes the assembled answer once it has been checked and committed.
    if event.get("event") in ("RunContent", "ReasoningContentDelta"):
        return None
    if _has_secret(event, secrets):
        # In particular, never change the command a user is being asked to approve.
        raise _SensitiveOutput("Sandbox event contains a credential; stopped before publishing it")
    return event


def _safe_result(result: Dict[str, Any], secrets: Sequence[str]) -> Dict[str, Any]:
    if not secrets:
        return result
    result = dict(result)
    if isinstance(result.get("error"), str):
        result["error"] = _redact(result["error"], secrets)
    if isinstance(result.get("run"), dict):
        run = result["run"] = dict(result["run"])
        if isinstance(run.get("content"), str):
            run["content"] = _redact(run["content"], secrets)
        if run.get("messages"):
            run["messages"] = [
                {**msg, "content": _redact(msg["content"], secrets)}
                if msg.get("role") == "assistant" and isinstance(msg.get("content"), str)
                else msg
                for msg in run["messages"]
            ]
        if run.get("events"):
            events = []
            for event in run["events"]:
                if event.get("event") in ("RunCompleted", "RunError") and isinstance(event.get("content"), str):
                    event = {**event, "content": _redact(event["content"], secrets)}
                if _safe_event(event, secrets) is not None:
                    events.append(event)
            run["events"] = events
    if _has_secret(result, secrets):
        # Rewriting IDs, structured data or native history can corrupt a lease,
        # alter tool arguments or make a checkpoint resume a different conversation.
        raise _SensitiveOutput("Sandbox result contains a credential; stopped before saving it")
    return result
