"""PhotonClient: the connection to one Photon project."""

from __future__ import annotations

from os import getenv

from agno.tools.photon._api import Api, TokenProvider

__all__ = ["PhotonClient", "TokenProvider"]


class PhotonClient:
    """The connection to one Photon project.

    Create one and pass it as ``client=`` to ``PhotonTools``, ``PhotonResponder``,
    ``PhotonEventStream``, and the AgentOS ``Photon`` interface so they share one pair of HTTP
    clients and one cache of senders and spaces. Close it when the application stops.

    The public surface is the constructor, ``project_id``, ``close``, and ``aclose``. The
    ``_api`` attribute is the engine those classes share; it is not part of the public API.
    """

    def __init__(
        self,
        project_id: str | None = None,
        *,
        auth: str | TokenProvider | None = None,
        agent_user_id: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        """Create a client.

        Args:
            project_id: Photon project id. Defaults to ``PHOTON_PROJECT_ID``.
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
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.project_id: str = resolved_project
        self._api = Api(
            resolved_project,
            resolved_auth,
            agent_user_id or getenv("PHOTON_AGENT_USER_ID"),
            (base_url or getenv("PHOTON_API_URL") or "").rstrip("/") or None,
            timeout_seconds,
        )

    def close(self) -> None:
        """Close the sync HTTP client."""
        self._api.close()

    async def aclose(self) -> None:
        """Close the async HTTP client."""
        await self._api.aclose()
