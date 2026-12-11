import asyncio
from typing import Dict, Sequence, Union

from slack_bolt.request.async_request import AsyncBoltRequest
from slack_sdk.socket_mode.aiohttp import SocketModeClient
from slack_sdk.socket_mode.async_client import AsyncBaseSocketModeClient
from slack_sdk.socket_mode.request import SocketModeRequest
from slack_sdk.socket_mode.response import SocketModeResponse

from agno.os.interfaces.slack.context import SlackContext
from agno.os.interfaces.slack.router import _build_bolt_app, _dispatchable
from agno.utils.log import log_error, log_warning


async def run_socket_mode(app_token: str, ctx: SlackContext) -> None:
    """Acknowledge socket deliveries, then hand them to the shared application."""
    if ctx.bolt_app is None:
        ctx.bolt_app = _build_bolt_app(ctx)
    accepting = True

    async def _dispatch(client: AsyncBaseSocketModeClient, req: SocketModeRequest) -> None:
        await client.send_socket_mode_response(SocketModeResponse(envelope_id=req.envelope_id))
        if req.type not in ("events_api", "interactive"):
            return
        payload = req.payload
        if (
            not _dispatchable(payload)
            or ("event" in payload and not isinstance(payload["event"], dict))
            or (
                payload.get("type") == "block_actions"
                and (
                    not isinstance(payload.get("actions"), list)
                    or not payload["actions"]
                    or not all(isinstance(action, dict) for action in payload["actions"])
                )
            )
        ):
            log_warning("Ignoring Slack Socket Mode request with a malformed payload")
            return
        headers: Dict[str, Union[str, Sequence[str]]] = {}
        if req.retry_attempt is not None:
            headers["x-slack-retry-num"] = str(req.retry_attempt)
        if req.retry_reason is not None:
            headers["x-slack-retry-reason"] = req.retry_reason
        response = await ctx.bolt_app.async_dispatch(
            AsyncBoltRequest(mode="socket_mode", body=payload, headers=headers, context={"app": ctx.app})
        )
        if response.status not in (200, 404):
            log_error(f"Slack Socket Mode dispatch failed with status {response.status}")

    async def _listener(client: AsyncBaseSocketModeClient, req: SocketModeRequest) -> None:
        if accepting:
            # Register before the first await, including work waiting to send its ack.
            await ctx.runs.spawn(_dispatch(client, req))

    client = SocketModeClient(app_token=app_token, web_client=ctx.web())
    try:
        client.socket_mode_request_listeners.append(_listener)
        # connect retries API errors; preflight makes invalid app credentials visible to the caller.
        client.wss_uri = await client.issue_new_wss_url()
        await client.connect()
        await asyncio.Event().wait()
    finally:
        accepting = False
        try:
            await client.close()
        finally:
            # SDK close cancels but does not join these tasks, and disconnect can raise first.
            tasks = [
                task
                for task in (client.message_processor, client.current_session_monitor, client.message_receiver)
                if task is not None
            ]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await client.aiohttp_client_session.close()
