"""Resolve caller metadata and allowlist identifiers from evaluation resources."""

from __future__ import annotations

import inspect
import json
import re
from typing import Any, Callable, Union

from agno.exceptions import redact_secrets

Metadata = Union[dict[str, Any], Callable[[], Any]]

# "token" only at the end, so settings such as max_tokens survive.
_SECRET = re.compile(
    r"password|secret|token$|api[-_]?key|authorization|connection_string|database_url|db_url|credential|dsn|conninfo|private_key",
    re.I,
)


def safe_data(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: safe_data(v) for k, v in value.items() if not _SECRET.search(str(k))}
    if isinstance(value, (list, tuple)):
        return [safe_data(item) for item in value]
    if isinstance(value, str):
        return redact_secrets(value)
    return value


async def resolve_metadata(metadata: Metadata | None) -> dict[str, Any]:
    value = metadata() if callable(metadata) else metadata
    if inspect.isawaitable(value):
        value = await value
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("metadata must be a JSON object")
    return safe_data(json.loads(json.dumps(value, allow_nan=False)))


def resource_id(resource: Any) -> str | None:
    value = resource if isinstance(resource, str) else getattr(resource, "id", None)
    return safe_data(value) if isinstance(value, str) and value else None


def knowledge_info(source: Any) -> dict[str, Any]:
    # A vector-only collection can be searched without a name or an ID
    # suitable for AgentOS. Optional report metadata must not fail the eval.
    try:
        knowledge_id = resource_id(source)
    except ValueError:
        knowledge_id = None
    vector_db = getattr(source, "vector_db", None)
    embedder = getattr(vector_db, "embedder", None)
    return {
        key: value
        for key, value in (
            ("knowledge_id", knowledge_id or resource_id(getattr(source, "knowledge_id", None))),
            ("embedding_model", resource_id(embedder)),
        )
        if value
    }
