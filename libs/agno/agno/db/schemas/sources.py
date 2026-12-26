"""Validation for configured Company readers; credentials are names, never values."""

import re
from typing import Any, Dict
from urllib.parse import urlsplit


def same_github_repository(left: str, right: str) -> bool:
    return left.lower() == right.lower()


def validate_source_fields(fields: Dict[str, Any]) -> None:
    unknown = set(fields) - {"goal_id", "type", "reference", "credential_ref", "config"}
    if unknown:
        raise ValueError(f"Unsupported source fields: {sorted(unknown)}")
    if "type" in fields and fields["type"] not in {"git", "github", "markdown", "website", "slack"}:
        raise ValueError("Source type must be git, github, markdown, website or slack")
    if fields.get("type") == "slack":
        from agno.company.slack_source import validate_slack_source_fields

        return validate_slack_source_fields(fields)
    if "reference" in fields:
        reference = fields["reference"]
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError("reference must be a non-empty string")
        url = urlsplit(reference)
        if url.username or url.password or url.query or url.fragment:
            raise ValueError("Source references cannot contain credentials, query strings or fragments")
        if fields.get("type") == "website" and url.scheme not in {"http", "https"}:
            raise ValueError("Website sources require an HTTP or HTTPS URL")
        if fields.get("type") == "website":
            from agno.knowledge.reader.utils.public_fetch import public_url

            public_url(reference)
    credential = fields.get("credential_ref")
    if credential is not None and (
        not isinstance(credential, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", credential)
    ):
        raise ValueError("credential_ref must name an environment variable")
    if fields.get("type") == "github":
        from agno.company.github_source import validate_github_source

        return validate_github_source(fields)
    config = fields.get("config")
    if config is not None:
        if not isinstance(config, dict) or set(config) - (
            {"paths", "branch"} if fields.get("type") == "git" else {"paths"}
        ):
            raise ValueError("Source config supports paths and a git branch; credentials belong in the environment")
        paths = config.get("paths", [])
        if not isinstance(paths, list) or not all(isinstance(path, str) and path.strip() for path in paths):
            raise ValueError("paths must be a list of non-empty relative file paths")

    if fields.get("type") == "git":
        from agno.sandbox.repository import Repository

        reference = fields.get("reference", "")
        branch = (config or {}).get("branch", "main")
        # A URL must satisfy Repository's exact GitHub HTTPS rule. Local paths remain read-only.
        local_absolute = reference.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", reference)
        if not local_absolute and (urlsplit(reference).scheme or reference.startswith("git@")):
            Repository(reference, branch)
        elif config is not None and "branch" in config:
            Repository("https://github.com/validation/repository", branch)


class SourceChanged(ValueError):
    """A concurrent edit or a duplicate Source prevents the requested edit."""


def source_revision(source: Dict[str, Any]) -> str:
    """Sources saved before editing was supported have the original evidence hashes."""
    return ((source.get("config") or {}).get("metadata") or {}).get("revision", "")


def source_record(row: Any) -> Dict[str, Any]:
    """Expose read activity separately from the reader settings and provenance."""
    source = dict(row)
    config = dict(source.get("config") or {})
    metadata = dict(config.pop("metadata", None) or {})
    source["last_read_at"] = metadata.pop("last_read_at", None)
    if source["last_read_at"] is not None:
        # A Source without a config must still round-trip as null after its first read.
        null_config = metadata.pop("null_config", False)
        if metadata:
            config["metadata"] = metadata
        source["config"] = None if null_config and not config else config
    return source


def source_update_fields(row: Any, fields: Dict[str, Any]) -> Dict[str, Any]:
    """Validate a partial update and clear read activity when the reader changes."""
    existing = source_record(row)
    candidate = {**{key: existing[key] for key in ("type", "reference", "credential_ref", "config")}, **fields}
    if "config" not in fields and isinstance(candidate.get("config"), dict):
        candidate["config"] = {key: value for key, value in candidate["config"].items() if key != "metadata"}
    # Unchanged legacy references need not satisfy a newly introduced URL rule.
    if "reference" not in fields and candidate["type"] == existing["type"]:
        candidate.pop("reference", None)
    validate_source_fields(candidate)
    if existing["last_read_at"] is not None:
        if any(value != existing[key] for key, value in fields.items()):
            return {"config": existing["config"], **fields}
        return {key: value for key, value in fields.items() if key != "config"}
    return fields
