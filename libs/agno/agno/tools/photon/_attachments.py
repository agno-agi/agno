"""Validate attachment sources and prepare the exact bytes sent to Photon."""

from __future__ import annotations

import hashlib
import mimetypes
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

import httpx

from agno.tools.photon._results import PhotonToolError

MAX_ATTACHMENT_BYTES = 100 * 1024 * 1024
MAX_REDIRECTS = 10
_MIME_TYPE = re.compile(r"[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+")
_URL = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
Origin = tuple[str, str, int]


def check_size(size: int, source: str) -> None:
    if size > MAX_ATTACHMENT_BYTES:
        raise PhotonToolError("ATTACHMENT_TOO_LARGE", f"{source} is larger than {MAX_ATTACHMENT_BYTES} bytes.")


def _origin(url: httpx.URL) -> Origin:
    return url.scheme, url.host, url.port if url.port is not None else 443


def _refused_url() -> PhotonToolError:
    return PhotonToolError(
        "ATTACHMENT_SOURCE_REFUSED",
        "This attachment URL is outside the permitted HTTPS origins.",
        hint="Configure attachment_origins on PhotonTools with the HTTPS origin.",
    )


@dataclass(frozen=True)
class ReadAttachment:
    path: Path

    def read(self) -> bytes:
        try:
            with self.path.open("rb") as source:
                data = source.read(MAX_ATTACHMENT_BYTES + 1)
        except OSError as error:
            raise PhotonToolError("FILE_NOT_FOUND", "Could not read the attachment file.") from error
        check_size(len(data), "Attachment")
        return data


@dataclass(frozen=True)
class FetchAttachment:
    url: httpx.URL


@dataclass(frozen=True)
class FetchedAttachment:
    data: bytes
    declared_type: str | None


AttachmentSource = ReadAttachment | FetchAttachment


def parse_source(value: str) -> AttachmentSource:
    if _URL.match(value.strip()):
        try:
            return FetchAttachment(httpx.URL(value.strip()))
        except httpx.InvalidURL as error:
            raise _refused_url() from error
    try:
        return ReadAttachment(Path(value).expanduser().resolve())
    except (OSError, RuntimeError, ValueError) as error:
        raise PhotonToolError("FILE_NOT_FOUND", "Could not resolve the attachment file.") from error


class AttachmentPolicy:
    """Which local directories and HTTPS origins an agent may send files from."""

    def __init__(self, roots: Sequence[str | Path], origins: Sequence[str]) -> None:
        self._roots = tuple(Path(root).expanduser().resolve() for root in roots)
        allowed = set()
        for original in origins:
            try:
                url = httpx.URL(original)
            except httpx.InvalidURL as error:
                raise ValueError("attachment_origins must contain HTTPS origins") from error
            if (
                url.scheme != "https"
                or not url.host
                or url.userinfo
                or url.path not in ("", "/")
                or url.query
                or url.fragment
            ):
                raise ValueError(
                    "attachment_origins must contain HTTPS origins, without credentials, paths, or queries"
                )
            allowed.add(_origin(url))
        self.origins = frozenset(allowed)

    def select(self, value: str) -> AttachmentSource:
        """Accept a permitted file. URL sources are checked hop by hop when they are fetched."""
        source = parse_source(value)
        if isinstance(source, ReadAttachment):
            path = source.path
            if not any(path.is_relative_to(root) for root in self._roots):
                raise PhotonToolError(
                    "ATTACHMENT_SOURCE_REFUSED",
                    "This attachment file is outside the permitted directories.",
                    hint="Configure attachment_roots on PhotonTools with the containing directory.",
                )
            if not path.is_file():
                raise PhotonToolError("FILE_NOT_FOUND", "Could not find the attachment file.")
        return source


def check_url(url: httpx.URL, origins: frozenset[Origin]) -> None:
    if url.scheme != "https" or not url.host or url.userinfo or _origin(url) not in origins:
        raise _refused_url()


def response_redirect(response: httpx.Response) -> httpx.URL | None:
    if response.next_request is not None:
        return response.next_request.url
    response.raise_for_status()
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise PhotonToolError("ATTACHMENT_FETCH_FAILED", "An attachment origin must serve unencoded bytes.")
    return None


@dataclass(frozen=True)
class PreparedAttachment:
    data: bytes
    content_type: str
    filename: str
    digest: str

    @classmethod
    def from_source(
        cls, source: AttachmentSource, data: bytes, declared_type: str | None = None
    ) -> "PreparedAttachment":
        filename = (
            unquote(PurePosixPath(source.url.path).name) if isinstance(source, FetchAttachment) else source.path.name
        )
        declared = (declared_type or "").split(";", 1)[0].strip()
        content_type = (
            declared
            if _MIME_TYPE.fullmatch(declared) and declared != "application/octet-stream"
            else mimetypes.guess_type(filename)[0] or "application/octet-stream"
        )
        return cls(data, content_type, filename, hashlib.sha256(data).hexdigest())
