"""Set up the Slack app behind a managed interface: create it from the manifest, install it over OAuth, check a token."""

from __future__ import annotations

import asyncio
import hmac
import ipaddress
import json
import re
import secrets
import time
import unicodedata
from importlib.resources import files
from os import getenv
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode, urlsplit

import httpx
from fastapi import HTTPException

from agno.os.interfaces.managed import MANAGED_INTERFACE_ID_RE, SLACK_OAUTH_CALLBACK_PATH, InterfaceCredentialStore
from agno.utils.log import log_debug

_REQUEST_TIMEOUT_SECONDS = 15.0
_OAUTH_STATE_TTL_SECONDS = 900
_MAX_NAME_LENGTH = 35
# What the bot needs to see channel messages that do not mention it
_CHANNEL_MESSAGE_EVENTS = ("message.channels", "message.groups", "message.mpim")


class SlackProvisioningError(HTTPException):
    """A step of the Slack setup failed. The detail can be shown to the caller: it never holds a secret."""


def resolve_public_url() -> str:
    """The public URL of this AgentOS, from AGENTOS_URL. Raises SlackProvisioningError when Slack cannot use it."""
    url = (getenv("AGENTOS_URL") or "").strip()
    if not url:
        raise SlackProvisioningError(400, "Set AGENTOS_URL to the public https:// URL of this AgentOS")
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
        parts.port  # Raises ValueError when it is not a port number
    except ValueError:
        raise SlackProvisioningError(400, "AGENTOS_URL is not a valid URL") from None
    if parts.scheme != "https" or not host:
        raise SlackProvisioningError(400, "AGENTOS_URL must be an https:// URL, because Slack calls no other")
    if "@" in parts.netloc or parts.query or parts.fragment:
        raise SlackProvisioningError(400, "AGENTOS_URL must not have credentials, a query or a fragment")
    try:
        public = ipaddress.ip_address(host).is_global
    except ValueError:
        public = "." in host and not host.endswith((".localhost", ".local", ".internal"))
    if not public:
        raise SlackProvisioningError(400, "AGENTOS_URL must be a public address: Slack cannot reach a local one")
    return f"https://{parts.netloc.lower()}{parts.path.rstrip('/')}"


def build_slack_manifest(
    public_url: str, interface_id: str, app_name: str, include_channel_messages: bool = False
) -> Dict[str, Any]:
    """The Slack app manifest of an interface: the one shipped with agno, with the name and the URLs filled in.

    Args:
        public_url: The public https:// URL of this AgentOS
        interface_id: The interface the app is for
        app_name: The name of the app and its bot, fitted to what Slack accepts
        include_channel_messages: Also receive channel messages that do not mention the bot
    """
    if not MANAGED_INTERFACE_ID_RE.fullmatch(interface_id):
        raise SlackProvisioningError(400, "Invalid interface ID")
    manifest = json.loads(files("agno.os.interfaces.slack").joinpath("manifest.json").read_text(encoding="utf-8"))
    name = app_name.strip()[:_MAX_NAME_LENGTH].strip() or "Agno Agent"
    manifest["display_information"]["name"] = name
    # Slack refuses a bot name with accents, other punctuation or its own name in it
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    bot_name = " ".join(re.sub(r"slack|[^a-z0-9 ._-]", "", ascii_name, flags=re.IGNORECASE).split())
    manifest["features"]["bot_user"]["display_name"] = bot_name or "Agno Agent"
    manifest["oauth_config"]["redirect_urls"] = [f"{public_url}{SLACK_OAUTH_CALLBACK_PATH}"]
    settings = manifest["settings"]
    settings["interactivity"]["request_url"] = f"{public_url}/hooks/slack/{interface_id}/interactions"
    events = settings["event_subscriptions"]
    events["request_url"] = f"{public_url}/hooks/slack/{interface_id}/events"
    if include_channel_messages:
        events["bot_events"] = sorted({*events["bot_events"], *_CHANNEL_MESSAGE_EVENTS})
    return manifest


def build_create_app_url(manifest: Dict[str, Any]) -> str:
    """A link that opens Slack's app creation page with the manifest filled in, for a setup by hand."""
    manifest_json = quote(json.dumps(manifest, separators=(",", ":")), safe="")
    return f"https://api.slack.com/apps?new_app=1&manifest_json={manifest_json}"


def build_slack_authorize_url(client_id: str, scopes: List[str], redirect_uri: str, state: str) -> str:
    query = {"client_id": client_id, "scope": ",".join(scopes), "redirect_uri": redirect_uri, "state": state}
    return f"https://slack.com/oauth/v2/authorize?{urlencode(query)}"


async def provision_slack_app(
    credential_store: InterfaceCredentialStore,
    interface_id: str,
    public_url: str,
    app_name: str,
    configuration_token: Optional[str] = None,
    include_channel_messages: bool = False,
    http_client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, str]:
    """Create the Slack app of an interface, or update the one it has, and return the link that installs it.

    A connected interface keeps answering with its current bot token until the new install is done.

    Args:
        credential_store: Where the credentials of the app are stored
        interface_id: The interface the app is for
        public_url: The public https:// URL of this AgentOS
        app_name: The name of the app and its bot
        configuration_token: A Slack app configuration token. It is used for this call only, and never stored.
            Only an interface that has its app already can go without: it gets a new link for the app as it is
        include_channel_messages: Also receive channel messages that do not mention the bot
        http_client: The client for the Slack calls (defaults to a new one for each call)
    """
    # Checked before anything is created at Slack: without stored credentials the new app would be lost
    credential_store.require_encryption_ready()
    manifest = build_slack_manifest(public_url, interface_id, app_name, include_channel_messages)
    token = (configuration_token or "").strip()
    app = await asyncio.to_thread(credential_store.load_credentials, interface_id)
    if app is not None and not app.get("client_id"):
        raise SlackProvisioningError(409, "This interface was connected by hand. Disconnect it to set up a new app")
    if app is None:
        if not token:
            raise SlackProvisioningError(400, "Slack app configuration token is required")
        created = await _create_app(token, manifest, http_client)
        app = await asyncio.to_thread(credential_store.save_credentials, interface_id, created)
    elif token:
        update = {"app_id": app["app_id"], "manifest": json.dumps(manifest)}
        await _call_slack("apps.manifest.update", http_client, token=token, json=update)

    [redirect_uri] = manifest["oauth_config"]["redirect_urls"]
    state = f"{interface_id}.{secrets.token_hex(32)}"
    pending = {
        "state": state,
        "generation": app["generation"],
        "redirect_uri": redirect_uri,
        "expires_at": int(time.time()) + _OAUTH_STATE_TTL_SECONDS,
    }
    await asyncio.to_thread(credential_store.save_oauth_state, interface_id, pending)
    scopes = manifest["oauth_config"]["scopes"]["bot"]
    return {
        "app_id": app["app_id"],
        "authorize_url": build_slack_authorize_url(app["client_id"], scopes, redirect_uri, state),
    }


async def complete_slack_oauth(
    credential_store: InterfaceCredentialStore,
    code: str,
    state: str,
    http_client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """Finish the install Slack redirects back from: trade the code for the bot token and store it.

    The state names the interface and works once. Returns the workspace the app was installed in, not the token.
    """
    interface_id, _, nonce = state.rpartition(".")
    if not code or not MANAGED_INTERFACE_ID_RE.fullmatch(interface_id) or not re.fullmatch(r"[0-9a-f]{64}", nonce):
        raise SlackProvisioningError(
            400, "This install was not started from AgentOS. Start the setup there, or paste the app's tokens there"
        )
    pending = await asyncio.to_thread(credential_store.load_oauth_state, interface_id)
    if (
        pending is None
        or not hmac.compare_digest(state, pending["state"])
        or time.time() > pending["expires_at"]
        or not await asyncio.to_thread(credential_store.consume_oauth_state, interface_id)
    ):
        raise SlackProvisioningError(400, "This install link has expired or was already used. Start the setup again")

    app = await _load_unchanged(credential_store, interface_id, pending["generation"])
    exchange = {
        "client_id": app["client_id"],
        "client_secret": app["client_secret"],
        "code": code,
        "redirect_uri": pending["redirect_uri"],
    }
    data = await _call_slack("oauth.v2.access", http_client, data=exchange)
    _refuse_enterprise_install(data)
    team = data.get("team") or {}
    workspace = {
        "workspace_id": team.get("id"),
        "workspace_name": team.get("name"),
        "bot_user_id": data.get("bot_user_id"),
    }
    if not data.get("access_token") or not workspace["workspace_id"]:
        raise SlackProvisioningError(502, "Slack did not return the bot token and workspace of the install")
    # The interface may have been disconnected or set up again while Slack answered
    await _load_unchanged(credential_store, interface_id, pending["generation"])
    connected = {**app, **workspace, "bot_token": data["access_token"]}
    await asyncio.to_thread(credential_store.save_credentials, interface_id, connected)
    return workspace


async def verify_slack_bot_token(bot_token: str, http_client: Optional[httpx.AsyncClient] = None) -> Dict[str, Any]:
    """Which workspace, bot and app a bot token is for. Raises SlackProvisioningError when it is not a valid one."""
    data = await _call_slack("auth.test", http_client, token=bot_token)
    _refuse_enterprise_install(data)
    if not data.get("bot_id"):
        raise SlackProvisioningError(400, "This is not a bot token. Paste the Bot User OAuth Token of the app")
    app_id = None
    try:
        bot = await _call_slack("bots.info", http_client, token=bot_token, params={"bot": data["bot_id"]})
        app_id = (bot.get("bot") or {}).get("app_id")
    except SlackProvisioningError as e:
        # Needs the users:read scope, and the interface also works without the app ID
        log_debug(f"Slack app ID not available: {e.detail}")
    return {
        "app_id": app_id,
        "workspace_id": data.get("team_id"),
        "workspace_name": data.get("team"),
        "bot_user_id": data.get("user_id"),
    }


def _refuse_enterprise_install(data: Dict[str, Any]) -> None:
    if data.get("is_enterprise_install"):
        raise SlackProvisioningError(
            400, "Install the app in one workspace: installs for a whole organization do not work"
        )


async def _create_app(token: str, manifest: Dict[str, Any], http_client: Optional[httpx.AsyncClient]) -> Dict[str, Any]:
    """Create a Slack app and return the ID and secrets it cannot be used without."""
    data = await _call_slack("apps.manifest.create", http_client, token=token, json={"manifest": json.dumps(manifest)})
    credentials = data.get("credentials") or {}
    app = {"app_id": data.get("app_id")}
    app.update({name: credentials.get(name) for name in ("client_id", "client_secret", "signing_secret")})
    missing = [name for name, value in app.items() if not value]
    if missing:
        raise SlackProvisioningError(502, f"Slack created an app without returning its {', '.join(missing)}")
    return app


async def _load_unchanged(store: InterfaceCredentialStore, interface_id: str, generation: str) -> Dict[str, Any]:
    """The credentials a setup started from. Raises when they were disconnected or replaced in the meantime."""
    creds = await asyncio.to_thread(store.load_credentials, interface_id)
    if creds is None or creds["generation"] != generation:
        raise SlackProvisioningError(400, "This Slack setup was disconnected or replaced. Start it again")
    return creds


async def _call_slack(
    method: str, http_client: Optional[httpx.AsyncClient], token: Optional[str] = None, **request: Any
) -> Dict[str, Any]:
    """Call a Slack Web API method, with GET when it takes params and POST otherwise.

    An error names Slack's error code and little else, because the request and the response hold secrets.
    """
    if http_client is None:
        async with httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_SECONDS) as client:
            return await _call_slack(method, client, token, **request)
    send = http_client.get if "params" in request else http_client.post
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        response = await send(f"https://slack.com/api/{method}", headers=headers, **request)
    except UnicodeEncodeError:
        raise SlackProvisioningError(400, "The Slack token holds characters no token has") from None
    except httpx.HTTPError as e:
        raise SlackProvisioningError(502, f"Slack could not be reached: {type(e).__name__}") from None
    if response.status_code == 429:
        seconds = response.headers.get("Retry-After", "")
        wait = f"in {seconds} seconds" if seconds.isdecimal() else "in a minute"
        raise SlackProvisioningError(429, f"Slack limits how often this can be done. Try again {wait}")
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise SlackProvisioningError(502, f"Slack {method} failed with HTTP {response.status_code}")
    if response.status_code == 200 and data.get("ok") is True:
        return data
    error = data.get("error")
    code = error if isinstance(error, str) and re.fullmatch(r"[a-z0-9_]{1,64}", error) else "unknown_error"
    detail = f"Slack {method} failed: {code}"
    if code == "invalid_manifest" and data.get("errors"):
        # What Slack refused in the manifest, which holds no secrets
        problems = [f"{e.get('pointer')} {e.get('message')}" for e in data["errors"] if isinstance(e, dict)]
        detail = f"{detail}. {'; '.join(problems)}"[:500]
    raise SlackProvisioningError(502 if response.status_code >= 500 else 400, detail)
