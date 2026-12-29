from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from fastapi.routing import APIRouter

from agno.agent import Agent, RemoteAgent
from agno.os.interfaces.base import BaseInterface
from agno.os.interfaces.photon.router import attach_routes, load_webhook_secret
from agno.team import RemoteTeam, Team
from agno.tools.photon import CursorStore, PhotonClient, PhotonEventStream, PhotonResponder, Reach
from agno.tools.photon.responder import DEFAULT_ERROR_MESSAGE
from agno.tools.photon.stream import (
    DEFAULT_BATCH_MAX_WAIT_SECONDS,
    DEFAULT_BATCH_WINDOW_SECONDS,
    DEFAULT_MAX_CONCURRENT_SPACES,
)
from agno.utils.log import log_error, log_warning
from agno.workflow import Workflow

_CLOSE_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class EventStreamTransport:
    """Connect out to Photon's event stream when AgentOS starts. Works without a public URL.

    Pass a persistent ``cursor_store`` to resume after a restart without missing events.
    """

    cursor_store: CursorStore | None = None
    batch_window_seconds: float = DEFAULT_BATCH_WINDOW_SECONDS
    batch_max_wait_seconds: float = DEFAULT_BATCH_MAX_WAIT_SECONDS
    max_concurrent_spaces: int = DEFAULT_MAX_CONCURRENT_SPACES


@dataclass(frozen=True)
class WebhookTransport:
    """Mount ``POST {prefix}/webhook`` for signed events from the client's project.

    The route answers 204 before the entity runs, in a background task, so work in flight is lost
    if the process exits. Photon does not deliver the event again after the 204, so a reply Photon
    cannot take yet is retried in the process. Use the event stream when restart recovery matters.
    ``secret`` is the signing secret (``whsec_...``) and defaults to ``PHOTON_WEBHOOK_SECRET``.
    """

    secret: str | None = None


Transport = EventStreamTransport | WebhookTransport


class Photon(BaseInterface):
    """Answer messages people send to your Photon lines (iMessage, SMS, WhatsApp, email, Telegram).

    Remote Agents and Teams reply with their final answer. Local entities can also reply with
    ``PhotonTools``.
    """

    type = "photon"

    # Only the webhook transport mounts a route, and that route verifies Photon's signature itself, so
    # a webhook interface sets this to True in __init__ and AgentOS leaves its prefix out of the central
    # auth layer. The event stream mounts no route and keeps the default.
    authenticates_own_requests = False

    router: APIRouter

    def __init__(
        self,
        agent: Agent | RemoteAgent | None = None,
        team: Team | RemoteTeam | None = None,
        workflow: Workflow | None = None,
        *,
        client: PhotonClient | None = None,
        transport: Transport = EventStreamTransport(),
        error_message: str | None = DEFAULT_ERROR_MESSAGE,
        typing_indicator: bool = False,
        read_receipts: bool = False,
        reach: Reach = "conversation",
        prefix: str = "/photon",
        tags: list[str] | None = None,
    ) -> None:
        """Create the interface.

        Args:
            agent: The agent that answers. Pass exactly one of agent, team, or workflow.
            team: The team that answers.
            workflow: The workflow that answers.
            client: The project connection to share with ``PhotonTools``. Defaults to one built from
                the environment, which the interface closes on shutdown.
            transport: ``EventStreamTransport()`` (default) or ``WebhookTransport()``.
            error_message: Sent when a run fails. ``None`` sends nothing.
            typing_indicator: Show a typing indicator during the run.
            read_receipts: Mark the conversation being answered read before the run starts. See ``PhotonResponder``.
            reach: What ``PhotonTools`` may act on during a run: ``"conversation"`` (default), the
                conversation being answered, or ``"project"``. See ``PhotonResponder``.
            prefix: Route prefix.
            tags: OpenAPI tags.
        """
        entity = agent or team or workflow
        if entity is None or sum(x is not None for x in (agent, team, workflow)) != 1:
            raise ValueError("Photon requires exactly one of agent, team, or workflow")
        self.agent, self.team, self.workflow = agent, team, workflow
        self._owns_client = client is None
        self.client = client if client is not None else PhotonClient()
        self.transport = transport
        self.prefix = prefix
        self.tags = tags or ["Photon"]
        self.responder = PhotonResponder(
            entity,
            self.client,
            error_message=error_message,
            typing_indicator=typing_indicator,
            read_receipts=read_receipts,
            reach=reach,
        )
        self._webhook_secret: str | None = None
        self._stream: PhotonEventStream | None = None
        if isinstance(transport, WebhookTransport):
            self._webhook_secret = load_webhook_secret(transport.secret)
            self.authenticates_own_requests = True
        else:
            self._stream = PhotonEventStream(
                self.client,
                cursor_store=transport.cursor_store,
                max_concurrent_spaces=transport.max_concurrent_spaces,
            )
        self._task: asyncio.Task[None] | None = None
        self._subscribed: asyncio.Future[None] | None = None

    def get_router(self, use_async: bool = True, **kwargs: object) -> APIRouter:
        router = APIRouter(prefix=self.prefix, tags=self.tags)  # type: ignore[arg-type]
        if self._webhook_secret is not None:
            # Look the responder up per delivery, like the event stream does at startup, so a responder
            # replaced after construction (for example wrapped with a sender filter) still answers.
            router = attach_routes(
                router,
                secret=self._webhook_secret,
                project_id=self.client.project_id,
                api_version=self.client.api_version,
                handle=lambda event: self.responder.handle(event),
            )
        self.router = router
        return router

    async def astart(self) -> None:
        """Start the event stream and return once it has subscribed. Raises if it cannot."""
        stream, transport = self._stream, self.transport
        if stream is None or not isinstance(transport, EventStreamTransport):
            return
        if self._task is None:
            future: asyncio.Future[None] = asyncio.get_running_loop().create_future()

            def on_subscribed() -> None:
                if not future.done():
                    future.set_result(None)

            self._subscribed = future
            self._task = asyncio.create_task(self._listen(stream, transport, on_subscribed, future))
        task, subscribed = self._task, self._subscribed
        assert subscribed is not None
        try:
            await asyncio.shield(subscribed)
        except asyncio.CancelledError:
            if not subscribed.done():
                await self.aclose()
            raise
        if task.done() or stream.failure is not None:
            raise RuntimeError("Photon event stream stopped. Close the interface before starting it again.")

    async def _listen(
        self,
        stream: PhotonEventStream,
        transport: EventStreamTransport,
        on_subscribed: Callable[[], None],
        subscribed: asyncio.Future[None],
    ) -> None:
        try:
            await stream.listen_batches(
                self.responder.handle_batch,
                window_seconds=transport.batch_window_seconds,
                max_wait_seconds=transport.batch_max_wait_seconds,
                on_subscribed=on_subscribed,
            )
        except asyncio.CancelledError:
            subscribed.cancel()
            raise
        except Exception as error:
            if not subscribed.done():
                subscribed.set_exception(error)
            log_error(f"Photon event stream stopped: {error}")
        else:
            if not subscribed.done():
                subscribed.set_exception(ConnectionError("Photon event stream closed before subscribing"))

    async def aclose(self) -> None:
        """Stop the event stream, waiting for work in progress, and close an owned client."""
        task, stream = self._task, self._stream
        try:
            if stream is not None and task is not None:
                if self._subscribed is not None and not self._subscribed.done():
                    self._subscribed.cancel()
                    task.cancel()
                try:
                    await asyncio.wait_for(stream.close(), timeout=_CLOSE_TIMEOUT_SECONDS)
                except TimeoutError:
                    log_warning("Photon event stream shutdown timed out; cancelling the listener")
                    task.cancel()
                except asyncio.CancelledError:
                    task.cancel()
                    raise
                finally:
                    await asyncio.gather(task, return_exceptions=True)
        finally:
            self._task = None
            self._subscribed = None
            if self._owns_client:
                try:
                    await self.client.aclose()
                finally:
                    self.client.close()
