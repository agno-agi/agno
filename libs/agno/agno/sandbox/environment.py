"""Application-owned credentials for one sandbox conversation."""

import hashlib
import json
import re
from typing import Any, Callable, Dict, Iterator, Mapping, Optional, Sequence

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

    __slots__ = ("session", "_provider")

    def __init__(self, session: str, provider: Callable[[], Mapping[str, Optional[str]]]):
        if not isinstance(session, str) or not re.fullmatch(r"[\w.-]{1,64}", session) or not callable(provider):
            raise ValueError("SandboxEnv requires a stable session name and a Python provider")
        self.session = session
        self._provider = provider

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
            else:
                values[key] = value
        return _SessionEnv(self.session, values, overrides)


class _SessionEnv(Mapping[str, str]):
    """The provider receives only the effective environment. Keep policy data on the host."""

    def __init__(self, session: str, values: Dict[str, str], overrides: Mapping[str, Optional[str]]):
        self._values = values
        self.unset = sorted(key for key, value in overrides.items() if value is None)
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


def _redact(value: Any, secrets: Sequence[str]) -> Any:
    """Scrub literal echoes before runtime output becomes an event or stored result."""
    if not secrets:
        return value
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "[redacted]")
    elif isinstance(value, dict):
        return {_redact(k, secrets): _redact(v, secrets) for k, v in value.items()}
    elif isinstance(value, list):
        return [_redact(v, secrets) for v in value]
    return value
