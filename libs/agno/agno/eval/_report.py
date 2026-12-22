"""Only explicitly supplied JSON metadata belongs in a report."""

from __future__ import annotations

import inspect
import json
import re
from typing import Any, Callable, Union

Metadata = Union[dict[str, Any], Callable[[], Any]]

_SECRET = re.compile(r"password|secret|token|api[-_]?key|authorization|connection_string|database_url|db_url", re.I)


def safe_data(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: safe_data(v) for k, v in value.items() if not _SECRET.search(str(k))}
    if isinstance(value, (list, tuple)):
        return [safe_data(item) for item in value]
    if isinstance(value, str):
        return re.sub(
            r"\w[\w+.-]*://[^/\s]*@\S+|(?:api[-_]?key|password|token)\s*[=:]\s*\S+|sk-[\w-]{10,}",
            "[redacted]",
            value,
            flags=re.I,
        )
    return value


async def resolve_metadata(metadata: Metadata | None) -> dict[str, Any]:
    value = metadata() if callable(metadata) else metadata
    if inspect.isawaitable(value):
        value = await value
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("metadata must be a JSON object")
    return json.loads(json.dumps(safe_data(value), allow_nan=False))
