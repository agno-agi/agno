"""PhotonClient: the connection to one Photon project."""

from __future__ import annotations

import re
from datetime import date
from os import getenv

from agno.tools.photon._api import Api, TokenProvider

__all__ = ["PhotonClient", "TokenProvider"]

_API_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _api_version(value: str | None) -> str:
    """The API date from the argument or ``PHOTON_API_VERSION``. Nothing chooses one for the developer."""
    resolved = value or getenv("PHOTON_API_VERSION")
    if not resolved:
        raise ValueError(
            "Photon API date not set. Choose the date your code is written against: pass "
            'PhotonClient(api_version="2026-07-01") or set PHOTON_API_VERSION=2026-07-01.'
        )
    try:
        parsed = date.fromisoformat(resolved) if _API_DATE.fullmatch(resolved) else None
    except ValueError:
        parsed = None
    if parsed is None:
        raise ValueError(f"Invalid Photon API date {resolved!r}: expected YYYY-MM-DD, such as 2026-07-01.")
    return resolved


class PhotonClient:
    """The connection to one Photon project, on the API date you choose.

    Create one and pass it as ``client=`` to ``PhotonTools``, ``PhotonResponder``,
    ``PhotonEventStream``, and the AgentOS ``Photon`` interface so they share one pair of HTTP
    clients and one cache of senders and spaces. Close it when the application stops.

    The public surface is the constructor, ``project_id``, ``api_version``, ``close``, and
    ``aclose``. The ``_api`` attribute is the engine those classes share; it is not part of the
    public API.
    """

    def __init__(
        self,
        project_id: str | None = None,
        *,
        api_version: str | None = None,
        auth: str | TokenProvider | None = None,
        agent_user_id: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        """Create a client.

        Args:
            project_id: Photon project id. Defaults to ``PHOTON_PROJECT_ID``.
            api_version: The Photon API date the code is written against, such as ``2026-07-01``.
                Defaults to ``PHOTON_API_VERSION``; one of the two is required, and the installed
                photonhq-api must have an entry point for it. Every HTTP request sends it as
                ``Photon-Version``, the event stream subscribes with it, and events on another date
                are refused.
            auth: A project API key (``pho_sk_...``), or a function returning a bearer token,
                called before every request so it can refresh. Defaults to ``PHOTON_API_KEY``.
            agent_user_id: The agent user that sends. Defaults to ``PHOTON_AGENT_USER_ID``, then to
                the project's agent user in each space.
            base_url: API base URL. Defaults to ``PHOTON_API_URL``, then ``https://api.photon.codes``.
            timeout_seconds: Per-request timeout.
        """
        resolved_project = project_id or getenv("PHOTON_PROJECT_ID")
        if not resolved_project:
            raise ValueError(
                "PHOTON_PROJECT_ID not set. Pass project_id or set the PHOTON_PROJECT_ID environment variable."
            )
        resolved_auth = auth or getenv("PHOTON_API_KEY")
        if not resolved_auth:
            raise ValueError("PHOTON_API_KEY not set. Pass auth or set the PHOTON_API_KEY environment variable.")
        resolved_version = _api_version(api_version)
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.project_id: str = resolved_project
        self._api = Api(
            resolved_project,
            resolved_version,
            resolved_auth,
            agent_user_id or getenv("PHOTON_AGENT_USER_ID"),
            (base_url or getenv("PHOTON_API_URL") or "").rstrip("/") or None,
            timeout_seconds,
        )

    @property
    def api_version(self) -> str:
        """The Photon API date this client sends and expects events on."""
        return self._api.api_version

    def close(self) -> None:
        """Close the sync HTTP client."""
        self._api.close()

    async def aclose(self) -> None:
        """Close the async HTTP client."""
        await self._api.aclose()
