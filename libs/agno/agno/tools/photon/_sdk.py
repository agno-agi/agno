"""The boundary with Photon's SDK, photonhq-api: the entry point for an API date, the input model and
method of each operation, the JSON form of its results, and the stable tool error for anything a step raises."""

from __future__ import annotations

import importlib
import pkgutil
import re
from collections.abc import Mapping
from types import ModuleType
from typing import Any

import httpx
from pydantic import ValidationError

try:
    import photon_api
    from photon_api import ApiError, ApiVersionError, HttpApiVersionErrorOrigin, PhotonError, ResponseValidationError
except ImportError:
    raise ImportError("`photonhq-api` not installed. Please install using `pip install 'agno[photon]'`")

from agno.tools.photon._results import PhotonToolError

_VERSION_ERRORS = ("INVALID_API_VERSION", "RETIRED_API_VERSION")
_ENTRY_POINT = re.compile(r"v(\d{4})_(\d{2})_(\d{2})")


def entry_point(api_version: str) -> ModuleType:
    """The photonhq-api entry point for an API date, such as ``photon_api.v2026_07_01`` for ``2026-07-01``.

    Its clients send that date as ``Photon-Version`` on every request and validate inputs with that
    date's models. Raises ``ValueError`` when the installed photonhq-api has no entry point for the date.
    """
    name = f"{photon_api.__name__}.v{api_version.replace('-', '_')}"
    try:
        importlib.import_module(f"{name}.rpc_generated")
    except ModuleNotFoundError as error:
        if error.name != name:
            raise
        dates = sorted(
            "-".join(match.groups())
            for module in pkgutil.iter_modules(photon_api.__path__)
            if (match := _ENTRY_POINT.fullmatch(module.name))
        )
        raise ValueError(
            f"The installed photonhq-api has no entry point for Photon API date {api_version}; it has "
            f"{', '.join(dates) or 'none'}. Pass one of those dates, or install a photonhq-api release "
            f"that has {api_version}."
        ) from None
    return importlib.import_module(name)


def input_model(sdk: ModuleType, operation: str) -> Any:
    name = "".join(part.capitalize() for part in operation.rsplit(".", 1)[-1].split("_")) + "Input"
    return getattr(sdk.rpc_generated, name)


def sdk_method(projects: Any, operation: str) -> Any:
    target = projects
    for name in operation.split("."):
        target = getattr(target, name)
    return target


def dump(result: Any) -> Any:
    if result is None or isinstance(result, bytes):
        return result
    return result.model_dump(mode="json", by_alias=True)


def supported_versions(problem: Any) -> tuple[str, ...] | None:
    """The API dates listed by a problem document that refuses the requested date, if it lists them."""
    if not isinstance(problem, Mapping) or problem.get("code") not in _VERSION_ERRORS:
        return None
    dates = problem.get("supportedVersions")
    if not isinstance(dates, list) or not dates or not all(isinstance(value, str) for value in dates):
        return None
    return tuple(dates)


def to_tool_error(error: Exception) -> PhotonToolError:
    """Map any failure of a step to the stable error shape the tools return."""
    if isinstance(error, PhotonToolError):
        return error
    if isinstance(error, ApiVersionError) and isinstance(error.origin, HttpApiVersionErrorOrigin):
        error = error.origin.error
    if isinstance(error, ApiError):
        body = error.body if isinstance(error.body, dict) else {}
        code = body.get("code") or f"HTTP_{error.status}"
        message = body.get("detail") or body.get("title") or str(error)
        issues = [issue.get("message") for issue in body.get("issues") or [] if isinstance(issue, dict)]
        if any(issues):
            message = f"{message}: " + "; ".join(issue for issue in issues if issue)
        remediation = body.get("remediation")
        hint = remediation.get("action") if isinstance(remediation, Mapping) else None
        dates = supported_versions(body)
        if dates:
            hint = (
                f"{hint + ' ' if hint else ''}Photon supports the API dates {', '.join(dates)}. "
                "Pass one as PhotonClient(api_version=...) or PHOTON_API_VERSION."
            )
        return PhotonToolError(code, message, hint=hint, status=error.status, request_id=error.request_id)
    if isinstance(error, ResponseValidationError):
        # A 2xx whose body the SDK cannot read: the request may well have succeeded, so retrying blindly
        # could repeat it. Not a transport failure.
        return PhotonToolError("RESPONSE_INVALID", str(error), request_id=error.request_id)
    if isinstance(error, PhotonError):
        return PhotonToolError("TRANSPORT_ERROR", str(error), request_id=error.request_id)
    if isinstance(error, ValidationError):
        return PhotonToolError(
            "INVALID_INPUT", f"The arguments do not match the Photon API: {error.errors()[0]['msg']}"
        )
    if isinstance(error, httpx.HTTPError):
        return PhotonToolError("ATTACHMENT_FETCH_FAILED", "Could not download the attachment URL.")
    return PhotonToolError("CLIENT_ERROR", f"{type(error).__name__}: {error}")
