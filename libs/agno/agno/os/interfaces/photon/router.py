"""The webhook transport: the signed ``POST {prefix}/webhook`` route and the in-process retry behind it."""

from __future__ import annotations

import asyncio
from os import getenv
from typing import Awaitable, Callable

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response

from agno.tools.photon import Disposition, PhotonApiVersionMismatch, PhotonEvent, parse_webhook
from agno.tools.photon.delivery import MAX_ATTEMPTS, retry_delays
from agno.utils.log import log_error

try:
    from photon_api import WebhookVerificationError, verify_webhook
except ImportError:
    raise ImportError("`photonhq-api` not installed. Please install using `pip install 'agno[photon]'`")

_RETRY_DELAY_SECONDS = 1.0


def load_webhook_secret(secret: str | None) -> str:
    """The signing secret (``whsec_...``) from the argument or ``PHOTON_WEBHOOK_SECRET``, checked now.

    A secret that does not parse would otherwise answer every delivery with 400.
    """
    resolved = secret or getenv("PHOTON_WEBHOOK_SECRET")
    if not resolved:
        raise ValueError("PHOTON_WEBHOOK_SECRET not set. Pass WebhookTransport(secret=...) or set it.")
    try:
        verify_webhook(b"", {}, secret=resolved)
    except WebhookVerificationError:
        pass  # The secret parsed; an empty delivery is expected not to verify.
    except ValueError as error:
        raise ValueError(f"Invalid Photon webhook signing secret: {error}") from None
    return resolved


Handle = Callable[[PhotonEvent], Awaitable[Disposition]]


async def answer_webhook_event(handle: Handle, event: PhotonEvent) -> None:
    """Answer one delivered event, retrying in the process: Photon does not deliver it again after the 204."""
    for delay in [*retry_delays(_RETRY_DELAY_SECONDS), None]:
        if await handle(event) is not Disposition.RETRY:
            return
        if delay is not None:
            await asyncio.sleep(delay)
    log_error(f"Photon event {event.id} still failed after {MAX_ATTEMPTS} attempts; giving up")


def attach_routes(router: APIRouter, *, secret: str, project_id: str, api_version: str, handle: Handle) -> APIRouter:
    """Mount ``POST /webhook``, which verifies the signature, the API date and the project before answering
    in the background.

    The route answers 401 to a bad signature and 400 to an event it cannot read or an event on another API
    date, which it also logs as an error; Photon retries neither.
    ``handle`` is called for each delivery, so it can look up a responder that was replaced after startup.
    """

    @router.post("/webhook", status_code=204, response_class=Response)
    async def webhook(request: Request, background_tasks: BackgroundTasks) -> Response:
        try:
            event = parse_webhook(
                await request.body(), request.headers, secret, api_version=api_version, expected_project_id=project_id
            )
        except WebhookVerificationError:
            raise HTTPException(status_code=401, detail="Invalid Photon webhook signature") from None
        except PhotonApiVersionMismatch as error:
            # Every delivery from this destination will mismatch until someone changes a date.
            log_error(f"Photon webhook refused: {error}")
            raise HTTPException(status_code=400, detail="Photon event is on another API date") from None
        except ValueError:
            # A 4xx stops Photon from retrying a payload that can never parse.
            raise HTTPException(status_code=400, detail="Malformed Photon event") from None
        background_tasks.add_task(answer_webhook_event, handle, event)
        return Response(status_code=204)

    return router
