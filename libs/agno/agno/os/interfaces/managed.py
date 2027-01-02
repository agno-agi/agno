"""Interfaces created at runtime and stored in the database, such as a Slack app connected from the AgentOS UI.

A managed interface is a published catalog component (its platform, target and preferences) whose credentials are
encrypted in the auth token table. InterfaceRuntime serves all of them from the same fixed routes and compares the
stored versions on every request, so a change made on one replica reaches the others without a restart.
"""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, List, Literal, Mapping, Optional, Set, Tuple

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from agno.agent import Agent
from agno.db.base import BaseDb, ComponentType
from agno.exceptions import ComponentRehydrationError
from agno.factory import BaseFactory
from agno.os.utils import get_agent_by_id, get_team_by_id, get_workflow_by_id
from agno.registry._reserved import RESERVED_MANAGER_IDS
from agno.utils.encryption import _validate_fernet_key, decrypt_dict, encrypt_dict, get_encryption_key, is_encrypted
from agno.utils.log import log_error, log_warning

if TYPE_CHECKING:
    from agno.os.app import AgentOS

InterfaceStatus = Literal["connected", "pending_oauth", "disconnected", "disabled", "error"]

_ID_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}"
MANAGED_INTERFACE_ID_RE = re.compile(_ID_PATTERN)
SLACK_OAUTH_CALLBACK_PATH = "/hooks/slack/oauth/callback"
_SLACK_WEBHOOK_PATH_RE = re.compile(rf"/hooks/slack/{_ID_PATTERN}/(events|interactions)")
# The public routes as patterns for AuthMiddleware, which matches paths without their method. Its `*` also spans
# slashes, so nothing that needs a login may be served under /hooks/slack
MANAGED_INTERFACE_PUBLIC_PATHS = ("/hooks/slack/*/events", "/hooks/slack/*/interactions", SLACK_OAUTH_CALLBACK_PATH)

MAX_SLACK_WEBHOOK_BODY_BYTES = 1_048_576
SLACK_TIMESTAMP_MAX_SKEW_SECONDS = 300

# The provider names of the auth token rows; the interface ID is their service
_CREDENTIALS = "interface"
_OAUTH_STATE = "interface_oauth_state"


def is_managed_interface_public_route(method: str, path: str) -> bool:
    """Whether a route checks its caller itself, by Slack signature or OAuth state, and so needs no AgentOS login.

    The path must match exactly: one with a trailing slash, a doubled slash or a dot segment is not such a route.
    """
    method = method.upper()
    if method == "POST":
        return _SLACK_WEBHOOK_PATH_RE.fullmatch(path) is not None
    return method == "GET" and path == SLACK_OAUTH_CALLBACK_PATH


def stores_managed_interfaces(db: BaseDb) -> bool:
    """Whether a database has what an interface is stored in: the component catalog and the auth token table."""
    needed = ("get_component", "upsert_auth_token")
    return all(getattr(type(db), method, None) is not getattr(BaseDb, method) for method in needed)


class SlackInterfacePreferences(BaseModel):
    """The Slack(...) settings an interface may store. Credentials and who may use the bot are not among them."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    reply_to_mentions_only: bool = True
    reply_to_thread_after_mention: bool = False
    streaming: bool = True
    generated_views: bool = True
    loading_text: str = "Thinking..."
    loading_messages: Optional[List[str]] = None
    task_display_mode: Literal["plan", "timeline"] = "plan"
    suggested_prompts: Optional[List[Dict[str, str]]] = None
    buffer_size: int = Field(default=100, ge=1, le=10000)
    max_file_size: int = Field(default=1_073_741_824, ge=1)
    markdown: bool = True
    unfurl_links: bool = True
    unfurl_media: bool = True
    respond_to_other_apps: bool = False

    @property
    def needs_channel_messages(self) -> bool:
        """Whether the Slack app must also send channel messages that do not mention the bot."""
        return self.reply_to_thread_after_mention or not self.reply_to_mentions_only


class InterfaceConfig(BaseModel):
    """The stored config of a managed interface. It is not encrypted, so it must never hold a credential."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    platform: Literal["slack"]
    agent_id: Optional[str] = None
    team_id: Optional[str] = None
    workflow_id: Optional[str] = None
    enabled: bool = True
    preferences: SlackInterfacePreferences = Field(default_factory=SlackInterfacePreferences)

    @field_validator("agent_id", "team_id", "workflow_id")
    @classmethod
    def _strip_target_id(cls, value: Optional[str]) -> Optional[str]:
        return (value or "").strip() or None

    @model_validator(mode="after")
    def _check_target(self) -> InterfaceConfig:
        if sum(target is not None for target in (self.agent_id, self.team_id, self.workflow_id)) != 1:
            raise ValueError("Set exactly one of agent_id, team_id or workflow_id")
        if self.target_id in RESERVED_MANAGER_IDS:
            raise ValueError(f"'{self.target_id}' is built into AgentOS and cannot be the target of an interface")
        return self

    @property
    def target_type(self) -> Literal["agent", "team", "workflow"]:
        return "agent" if self.agent_id else "team" if self.team_id else "workflow"

    @property
    def target_id(self) -> str:
        return self.agent_id or self.team_id or self.workflow_id or ""


def describe_config_error(error: ValidationError) -> str:
    """The problems in a config without the rejected values: one may be a credential pasted into the wrong field."""
    return "; ".join(": ".join([*(str(part) for part in e["loc"]), e["msg"]]) for e in error.errors())


class CredentialStoreError(RuntimeError):
    """Interface credentials could not be read or written. The message never holds a secret."""


class EncryptionNotConfiguredError(CredentialStoreError):
    """No usable encryption key, so credentials can be neither stored nor read."""


class InterfaceCredentialStore:
    """The credentials and the pending OAuth state of managed interfaces, encrypted in the auth token table.

    Reads fail closed: a row that is not encrypted or cannot be decrypted raises CredentialStoreError. The methods
    are sync; call them through asyncio.to_thread on the event loop.
    """

    def __init__(self, db: BaseDb):
        self.db = db

    def require_encryption_ready(self) -> str:
        """The key credentials are encrypted with. Raises EncryptionNotConfiguredError when there is none to use."""
        key = get_encryption_key() or ""
        try:
            _validate_fernet_key(key)
        except ImportError as e:
            raise EncryptionNotConfiguredError(str(e)) from e
        except ValueError:
            raise EncryptionNotConfiguredError(
                "Interface credentials are stored encrypted, and AGNO_ENCRYPTION_KEY is not set to a valid key. "
                "Create one with agno.utils.encryption.generate_encryption_key()"
            ) from None
        return key

    def save_credentials(self, interface_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Store the credentials of an interface and return them as stored.

        Each save gets a new generation, which is how a running interface sees that its credentials changed.
        """
        data = {**payload, "generation": secrets.token_urlsafe(16)}
        self._write(_CREDENTIALS, interface_id, data)
        return data

    def load_credentials(self, interface_id: str) -> Optional[Dict[str, Any]]:
        return self._read(_CREDENTIALS, interface_id)

    def save_oauth_state(self, interface_id: str, payload: Dict[str, Any]) -> None:
        """Store the one pending OAuth state of an interface, replacing an earlier one."""
        self._write(_OAUTH_STATE, interface_id, payload)

    def load_oauth_state(self, interface_id: str) -> Optional[Dict[str, Any]]:
        return self._read(_OAUTH_STATE, interface_id)

    def consume_oauth_state(self, interface_id: str) -> bool:
        """Delete the pending state. Only the caller that gets True may go on: of two concurrent callbacks, one does."""
        return bool(self.db.delete_auth_token(_OAUTH_STATE, None, interface_id))

    def disconnect(self, interface_id: str) -> None:
        """Delete the credentials, and the pending OAuth state so that an open install link no longer works."""
        for provider in (_OAUTH_STATE, _CREDENTIALS):
            # False means there was nothing to delete, or that it failed
            if self.db.delete_auth_token(provider, None, interface_id):
                continue
            if self.db.get_auth_token(provider, None, interface_id) is not None:
                raise CredentialStoreError("Interface credentials could not be deleted from the database")

    def _write(self, provider: str, interface_id: str, data: Dict[str, Any]) -> None:
        token: Dict[str, Any] = {
            "provider": provider,
            "user_id": None,
            "service": interface_id,
            "token_data": encrypt_dict(data, key=self.require_encryption_ready()),
            "granted_scopes": [],
        }
        # The database adapters report a failed write by returning None rather than by raising
        if self.db.upsert_auth_token(token) is None:
            raise CredentialStoreError("Interface credentials could not be saved to the database")

    def _read(self, provider: str, interface_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.get_auth_token(provider, None, interface_id)
        if row is None:
            return None
        token_data = row.get("token_data")
        # decrypt_dict returns a plain dict as it is, so an unencrypted row has to be refused here
        if not isinstance(token_data, dict) or not is_encrypted(token_data):
            raise CredentialStoreError("Interface credentials are not encrypted")
        try:
            return decrypt_dict(token_data, key=self.require_encryption_ready())
        except ValueError as e:
            raise CredentialStoreError(f"Interface credentials could not be decrypted: {e}") from e


@dataclass
class _StoredInterface:
    """An interface as the database holds it now."""

    config: InterfaceConfig
    config_version: int
    creds: Dict[str, Any] = field(repr=False)


@dataclass
class _ActiveInterface:
    """A served interface, with the versions it was built from: when one of them changes it is built again."""

    versions: Tuple[int, str, str]
    instance: Any
    handler: Callable[[Request], Awaitable[Response]]


def _is_connected(creds: Dict[str, Any]) -> bool:
    # Slack(token=None) reads SLACK_TOKEN from the environment, so incomplete credentials must never reach it
    return bool(creds.get("bot_token")) and bool(creds.get("signing_secret"))


def _invalid_signature() -> Response:
    return JSONResponse(status_code=403, content={"detail": "Invalid signature"})


def _has_fresh_slack_headers(headers: Mapping[str, str]) -> bool:
    """Whether there is a signature to check and it is recent, asked before anything is read."""
    try:
        sent_at = int(headers.get("x-slack-request-timestamp", ""))
    except ValueError:
        return False
    fresh = abs(int(time.time()) - sent_at) <= SLACK_TIMESTAMP_MAX_SKEW_SECONDS
    return fresh and bool(headers.get("x-slack-signature"))


async def _read_capped_body(request: Request) -> Optional[bytes]:
    """The request body, or None when it is over the limit. A chunked request declares no length to refuse it by."""
    declared = request.headers.get("content-length", "")
    if declared.isdecimal() and int(declared) > MAX_SLACK_WEBHOOK_BODY_BYTES:
        return None
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_SLACK_WEBHOOK_BODY_BYTES:
            return None
    return bytes(body)


def _url_verification_challenge(body: bytes) -> Optional[str]:
    """The challenge Slack sends to check an events URL, or None for any other request."""
    if b"url_verification" not in body:
        return None
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(payload, dict) or payload.get("type") != "url_verification":
        return None
    challenge = payload.get("challenge")
    return challenge if isinstance(challenge, str) else None


def _with_body(request: Request, body: bytes) -> Request:
    """The same request with its body readable again, for the handler that verifies and parses it."""

    async def receive() -> Dict[str, Any]:
        return {"type": "http.request", "body": body, "more_body": False}

    return Request(request.scope, receive)


class InterfaceRuntime:
    """Serves the managed interfaces of an AgentOS.

    An interface is built on its first request and kept until its config, credentials or target change. Everything
    runs on the AgentOS event loop; database reads go to a thread.
    """

    def __init__(self, agent_os: AgentOS, db: BaseDb):
        self.agent_os = agent_os
        self.db = db
        self.credentials = InterfaceCredentialStore(db)
        self._active: Dict[str, _ActiveInterface] = {}
        # Why an interface could not be served, and the versions it was tried with
        self._failures: Dict[str, Tuple[Optional[Tuple[int, str, str]], str]] = {}
        self._locks: Dict[str, asyncio.Lock] = {}
        self._closing: Set[asyncio.Task[None]] = set()

    async def aclose(self) -> None:
        """Stop every interface and wait for the runs in flight, which get a limited time to finish."""
        for interface_id in list(self._active):
            self.stop_interface(interface_id)
        self._locks.clear()
        await asyncio.gather(*self._closing, return_exceptions=True)

    def stop_interface(self, interface_id: str) -> None:
        """Stop serving an interface. Its runs in flight get a limited time to finish, in the background."""
        active = self._active.pop(interface_id, None)
        if active is not None:
            self._close(active.instance)

    async def handle_slack_webhook(self, interface_id: str, request: Request) -> Response:
        """Answer a request on the events or interactions URL of a Slack interface.

        Until the signature is verified every refusal is the same 403, so a caller without the signing secret
        cannot learn which interfaces exist or what state they are in.
        """
        if not MANAGED_INTERFACE_ID_RE.fullmatch(interface_id) or not _has_fresh_slack_headers(request.headers):
            return _invalid_signature()
        body = await _read_capped_body(request)
        if body is None:
            return JSONResponse(status_code=413, content={"detail": "Request body too large"})
        # Slack may check the URL before the signing secret is stored, so this answer needs no signature. It repeats
        # what was sent and reads nothing
        challenge = _url_verification_challenge(body)
        if challenge is not None:
            return JSONResponse(content={"challenge": challenge})

        try:
            stored = await asyncio.to_thread(self._read_stored, interface_id)
            if stored is None:
                self.stop_interface(interface_id)
                return _invalid_signature()
            from agno.os.interfaces.slack.router import is_signed_slack_request
        except (CredentialStoreError, ImportError, ValueError) as e:
            self._fail(interface_id, str(e))
            return _invalid_signature()

        # Verified here as well as by the handler, so an unsigned request never makes the target load
        if not is_signed_slack_request(body, request.headers, stored.creds["signing_secret"]):
            return _invalid_signature()
        if not stored.config.enabled:
            # Slack repeats a refused event for minutes, and could get it answered once the interface is enabled again
            self.stop_interface(interface_id)
            return JSONResponse(content={"status": "ok"})

        active = await self._serve(interface_id, stored)
        if active is None:
            return JSONResponse(status_code=503, content={"detail": "Interface target unavailable"})
        return await active.handler(_with_body(request, body))

    def read_config(self, row: Dict[str, Any]) -> InterfaceConfig:
        """The published config of an interface's component row. Raises ValueError when there is no valid one."""
        version = row.get("current_version")
        stored = self.db.get_config(row["component_id"], version=version) if version is not None else None
        if stored is None:
            raise ValueError("Interface has no published config")
        try:
            return InterfaceConfig.model_validate(stored.get("config"))
        except ValidationError as e:
            raise ValueError(f"Stored interface config is invalid: {describe_config_error(e)}") from None

    def inspect(
        self, row: Dict[str, Any]
    ) -> Tuple[Optional[InterfaceConfig], Optional[Dict[str, Any]], InterfaceStatus, Optional[str]]:
        """The config and credentials of an interface's component row, its status, and what is wrong with it."""
        config: Optional[InterfaceConfig] = None
        creds: Optional[Dict[str, Any]] = None
        try:
            config = self.read_config(row)
            creds = self.credentials.load_credentials(row["component_id"])
            if not config.enabled:
                return config, creds, "disabled", None
            if creds is None:
                return config, None, "disconnected", None
            if not _is_connected(creds):
                return config, creds, "pending_oauth", None
            # Another server may have connected it, and this one cannot answer without the slack extra
            import agno.os.interfaces.slack.router  # noqa: F401

            versions = (row["current_version"], creds["generation"], self.require_target(config))
        except (CredentialStoreError, ImportError, ValueError) as e:
            return config, creds, "error", str(e)
        # Loading the target can also fail, which shows on the first message. A later edit may have fixed it
        failed_with, error = self._failures.get(row["component_id"], (None, None))
        return (config, creds, "error", error) if failed_with == versions else (config, creds, "connected", None)

    def require_target(self, config: InterfaceConfig) -> str:
        """Check that an interface can serve its target, without loading it. Raises ValueError when it cannot.

        Returns a revision that changes when the target has to be loaded again. Links pin the versions of members
        and steps, so the version of a team or workflow covers them.
        """
        entity = self._code_target(config)
        if entity is not None:
            return f"code:{id(entity)}"
        row = self._published_row(config)
        # A component deleted and created again has the same ID, and starts again at version 1
        return f"db:{row['created_at']}:{row['current_version']}"

    def resolve_target(self, config: InterfaceConfig) -> Any:
        """The agent, team or workflow an interface serves.

        A component defined in code wins over a stored one, and of a stored one only the published version is served.
        """
        entity = self._code_target(config)
        if entity is not None:
            return entity
        version = self._published_row(config)["current_version"]
        label = f"{config.target_type.capitalize()} '{config.target_id}'"
        lookups: Dict[str, Callable[..., Any]] = {
            "agent": get_agent_by_id,
            "team": get_team_by_id,
            "workflow": get_workflow_by_id,
        }
        try:
            entity = lookups[config.target_type](
                config.target_id, db=self.db, registry=self.agent_os.registry, version=version
            )
        except ComponentRehydrationError as e:
            raise ValueError(f"{label} could not be loaded: {e}") from e
        if entity is None:
            raise ValueError(f"{label} could not be loaded")
        if isinstance(entity, Agent) and (entity.filesystem or entity.tools):
            # An agent rebuilt from the database gets the AgentOS isolation policy like a configured one
            from agno.agent import _init as agent_init

            agent_init.apply_filesystem_user_isolation(entity, self.agent_os._user_isolation_enabled())
        return entity

    def _code_target(self, config: InterfaceConfig) -> Any:
        for entity in getattr(self.agent_os, f"{config.target_type}s", None) or []:
            if getattr(entity, "id", None) == config.target_id:
                if isinstance(entity, BaseFactory):
                    raise ValueError(
                        f"'{config.target_id}' is a factory, which needs a request to build from, so an interface "
                        "cannot serve it"
                    )
                return entity
        return None

    def _published_row(self, config: InterfaceConfig) -> Dict[str, Any]:
        """The component row of a stored target. Raises ValueError when it has no published version."""
        row = self.db.get_component(config.target_id)
        if row is None or row.get("component_type") != config.target_type:
            raise ValueError(f"{config.target_type.capitalize()} '{config.target_id}' was not found")
        if row.get("current_version") is None:
            raise ValueError(f"{config.target_type.capitalize()} '{config.target_id}' has no published version")
        return row

    def _read_stored(self, interface_id: str) -> Optional[_StoredInterface]:
        """An interface and its credentials, or None when it does not exist or is not connected."""
        row = self.db.get_component(interface_id, component_type=ComponentType.INTERFACE)
        if row is None:
            return None
        config = self.read_config(row)
        creds = self.credentials.load_credentials(interface_id)
        if creds is None or not _is_connected(creds):
            return None
        return _StoredInterface(config, row["current_version"], creds)

    async def _serve(self, interface_id: str, stored: _StoredInterface) -> Optional[_ActiveInterface]:
        """The running interface, built again when something it was built from changed. None when it cannot run."""
        # Concurrent first events must share one instance: each has its own memory of the events it answered
        async with self._locks.setdefault(interface_id, asyncio.Lock()):
            versions: Optional[Tuple[int, str, str]] = None
            try:
                target_revision = await asyncio.to_thread(self.require_target, stored.config)
                versions = (stored.config_version, stored.creds["generation"], target_revision)
                # Looked up after the wait, during which it may have been stopped
                active = self._active.get(interface_id)
                if active is None or active.versions != versions:
                    active = await self._build(stored, versions, replaced=active)
                    self._active[interface_id] = active
            except (ImportError, ValueError) as e:
                self._fail(interface_id, str(e), versions)
                return None
            self._failures.pop(interface_id, None)
            return active

    async def _build(
        self, stored: _StoredInterface, versions: Tuple[int, str, str], replaced: Optional[_ActiveInterface]
    ) -> _ActiveInterface:
        from agno.os.interfaces.slack import Slack
        from agno.os.interfaces.slack.router import create_slack_request_handler

        config, creds = stored.config, stored.creds
        options = config.preferences.model_dump()
        options[config.target_type] = await asyncio.to_thread(self.resolve_target, config)
        if self.agent_os.user_directory is not None:
            # Each sender runs as their own user of the directory, whose role decides what they may run
            options.update(authorize_senders=True, resolve_user_identity=True)
        instance = Slack(token=creds["bot_token"], signing_secret=creds["signing_secret"], **options)
        if replaced is not None:
            ctx, old = instance.ctx, replaced.instance.ctx
            # An event Slack sends again after the change is still a duplicate
            ctx.dedupe = old.dedupe
            if (ctx.entity_type, ctx.entity_id) == (old.entity_type, old.entity_id):
                # Runs in flight go on, and a Stop or an approval still finds them
                ctx.runs = old.runs
            else:
                self._close(replaced.instance)
        return _ActiveInterface(versions, instance, create_slack_request_handler(instance.ctx))

    def _fail(self, interface_id: str, error: str, versions: Optional[Tuple[int, str, str]] = None) -> None:
        """Stop serving an interface and keep the reason for its status."""
        self.stop_interface(interface_id)
        if self._failures.get(interface_id) != (versions, error):
            # Logged when it changes, not on every request
            log_warning(f"Managed interface '{interface_id}' is not served: {error}")
            self._failures[interface_id] = (versions, error)

    def _close(self, instance: Any) -> None:
        """Close an instance in the background: its runs get time to finish, which Slack's ack cannot wait for."""

        async def close() -> None:
            try:
                await instance.aclose()
            except Exception as e:
                log_error(f"Closing a managed interface failed: {type(e).__name__}: {e}")

        task = asyncio.create_task(close())
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)
