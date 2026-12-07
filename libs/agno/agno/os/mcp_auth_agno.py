"""MCP sign-in through Agno for the AgentOS MCP endpoint.

``AgentOSAuth`` makes the AgentOS its own OAuth 2.1 authorization server, as
``AgentOSBuiltinAuth`` does, with one step changed. The built-in page asks for a connect
secret and an email that nothing checks. ``AgentOSAuth`` sends the person to sign in on
Agno (os.agno.com) instead. Agno sends the browser back with a short-lived assertion that
names the person's verified email. The AgentOS checks the assertion, asks the person to
approve the client, and from then on issues its own tokens exactly as the built-in server
does, with the verified email as the user id.

The steps:

1. ``/authorize`` stores a pending authorization and redirects to the consent page.
2. The consent page redirects to ``sign_in_url`` with ``redirect_uri`` (this AgentOS's
   ``CALLBACK_PATH``), a ``state``, and ``key`` when the AgentOS has JWT verification
   keys. The same state goes into a cookie on the browser, one cookie for each pending
   authorization.
3. Agno redirects back to ``CALLBACK_PATH`` with ``assertion`` and ``state``, or with
   ``error`` and ``state`` when the person did not sign in.
4. The callback checks the state against the cookie. For an ``error`` it closes the
   pending authorization and returns ``access_denied`` to the client. Otherwise it checks
   the assertion, claims the pending authorization, and shows an approve page that names
   the email.
5. Approve mints the authorization code for that email. Deny returns ``access_denied``.

Who can sign in follows the JWT auth the AgentOS already has:

- With RSA keys, ``key`` carries the thumbprints of the keys trusted for sign-in.
  Explicit sign-in keys must also be trusted by every installed Agno JWT verifier.
  Agno signs for an AgentOS registered with a matching key in the person's organization.
  The callback verifies locally.
- Without verification keys, Agno signs for the AgentOS registered at this address in one
  of the person's organizations. The assertion's ``os_id`` names that registration, and the
  signature must verify with the key Agno publishes for it at
  ``{api_url}/operating-systems/{os_id}/jwks.json``.

In both modes the assertion must be an RS256 JWT whose ``aud`` is exactly this AgentOS's
callback URL, ``iss`` is ``agent-os-api``, ``nonce`` is the state and ``email_verified`` is
true, that lives no longer than ``MAX_ASSERTION_LIFETIME``, and whose ``email`` is a plain
address that can be a user id here.
"""

import asyncio
import base64
import hashlib
import html
import json
import re
import secrets
import time
import uuid
from functools import partial
from os import getenv
from typing import TYPE_CHECKING, Any, Awaitable, Callable, Dict, Iterable, List, Optional, Sequence, Union
from urllib.parse import urlencode, urlsplit

from agno.os.mcp_auth import JWTBearerTokenVerifier
from agno.os.mcp_auth_builtin import (
    _NOT_FOUND_HTML,
    _RESTART_HTML,
    DEFAULT_ACCESS_TOKEN_TTL,
    DEFAULT_AUTH_CODE_TTL,
    DEFAULT_GRANT_SCOPES,
    DEFAULT_MAX_CLIENTS,
    DEFAULT_REFRESH_TOKEN_TTL,
    DEFAULT_TRANSACTION_TTL,
    MAX_EMAIL_LENGTH,
    MIN_SIGNING_KEY_LENGTH,
    _AgentOSAuthorizationServer,
    _constant_time_equals,
    _hash,
    _Identified,
    _is_loopback_host,
    construct_redirect_uri,
)
from agno.os.middleware.jwt import MCP_SIGN_IN_CALLBACK_PATH, is_reserved_principal
from agno.utils.log import log_info, log_warning

if TYPE_CHECKING:
    from fastapi import FastAPI
    from fastmcp.server.auth import AccessToken
    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.routing import Route
    from starlette.types import ASGIApp, Receive, Scope, Send

# Shared with the API bearer validator.
CALLBACK_PATH = MCP_SIGN_IN_CALLBACK_PATH
DEFAULT_SIGN_IN_URL = "https://os.agno.com/connect/mcp"
DEFAULT_API_URL = "https://os-api.agno.com/api/v1"
ASSERTION_ISSUER = "agent-os-api"
# Agno issues a sign-in assertion for a minute. One that claims a longer life is refused.
MAX_ASSERTION_LIFETIME = 5 * 60
# How far apart the clocks of Agno and this AgentOS may be when ``iat`` and ``exp`` are checked.
ASSERTION_CLOCK_LEEWAY = 30
# How long a key set fetch may take before the sign-in is refused as "Agno unreachable".
KEY_SET_TIMEOUT = 5.0
# How long the key set is reused. A key Agno stops publishing stops verifying within this.
KEY_SET_MAX_AGE = 5 * 60
# Throttle attempts even when Agno is unavailable.
KEY_SET_MIN_REFETCH = 10.0
# Evict empty sets before the least recently used set.
KEY_SETS_HELD = 16
# Allow a short burst of first reads, then replenish one slot every twelve seconds.
KEY_DISCOVERY_BURST = 5
KEY_DISCOVERY_INTERVAL = 60.0 / KEY_DISCOVERY_BURST
# The sign-in page takes at most this many key thumbprints.
MAX_SIGN_IN_KEYS = 8

_STATE_COOKIE = "agno_mcp_sign_in"
# The key a pending authorization keeps the verified email under once the person is back.
_VERIFIED_EMAIL = "verified_email"


# A verified mailbox can contain punctuation while its user ID must remain a single path segment.
_LOCAL_PART = r"""[^@\s()<>\[\]:;,"\\/]+"""
_DOMAIN_LABEL = r"[^\W_](?:(?:[^\W_]|-)*[^\W_])?"
_VERIFIED_ADDRESS = re.compile(rf"{_LOCAL_PART}@{_DOMAIN_LABEL}(?:\.{_DOMAIN_LABEL})+")


class _SignInRefused(Exception):
    """The assertion, or the request that carried it, is not a sign-in this AgentOS accepts."""


class _DiscoveryBusy(Exception):
    """All waiting slots for new key sets are occupied."""


class _KeySetUnavailable(Exception):
    """Agno's key set for this AgentOS could not be read."""


def _https_url(value: str, name: str) -> str:
    """``value`` without a trailing slash, when it is https, or http on this machine.

    The key set is the trust root for every sign-in, so it is never read over plain HTTP
    from another host.
    """
    from pydantic import AnyHttpUrl

    try:
        AnyHttpUrl(value)
        parts = urlsplit(value)
    except ValueError:
        raise ValueError(f"Configure a valid URL for {name}.") from None
    if parts.hostname and (parts.scheme == "https" or (parts.scheme == "http" and _is_loopback_host(parts.hostname))):
        return value.rstrip("/")
    raise ValueError(f"{name} must be an https URL (http only on localhost), check the deployment settings.")


def _state_cookie(txn_id: str) -> str:
    """The name of the cookie that holds the state for one pending authorization.

    Each pending authorization has its own, so two sign-ins started in the same browser do
    not overwrite each other's state.
    """
    return f"{_STATE_COOKIE}_{_hash(txn_id)[:16]}"


def _thumbprint(public_key: Any) -> str:
    """The key's name on the sign-in page, the unpadded base64url of the SHA-256 of its DER
    ``SubjectPublicKeyInfo``. Agno computes the same value for the keys it holds."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    der = public_key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode()


def _rsa_public_keys(verification_keys: Sequence[str], jwks: Iterable[Any] = ()) -> Dict[str, Any]:
    """The RSA public keys a JWT validator holds, by thumbprint. It leaves out HMAC secrets
    and keys of other types, because Agno signs sign-in assertions with RS256."""
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey
    from jwt.algorithms import RSAAlgorithm

    candidates = [jwk.key for jwk in jwks if jwk.public_key_use in (None, "sig")]
    for text in verification_keys:
        try:
            # The same parser PyJWT applies to a key string when it verifies RS256.
            candidates.append(RSAAlgorithm(RSAAlgorithm.SHA256).prepare_key(text))
        except Exception:  # an HMAC secret, or a key of another type
            continue
    keys: Dict[str, Any] = {}
    for key in candidates:
        if isinstance(key, RSAPrivateKey):
            key = key.public_key()
        if isinstance(key, RSAPublicKey):
            keys[_thumbprint(key)] = key
    return keys


class _AgnoKeySet:
    """Agno's public keys for one AgentOS, read over HTTP and reused for ``KEY_SET_MAX_AGE``.

    An assertion signed with a key id the set does not hold makes it read the set again,
    so a key Agno adds when it rotates is picked up without waiting for the set to age
    out. The set is read at most once every ``KEY_SET_MIN_REFETCH`` seconds, whether the
    last read worked or not, and by one sign-in at a time.
    """

    def __init__(self, url: str) -> None:
        self.url = url
        self._keys: Dict[str, Any] = {}
        # When the set was last read, and when a read was last tried (it may have failed).
        self._read_at: Optional[float] = None
        self._tried_at: Optional[float] = None
        # Made on first use, inside the running event loop.
        self._lock: Optional[asyncio.Lock] = None
        # Callbacks inside ``get``: the one reading, and those waiting behind it.
        self._queued = 0

    @property
    def has_keys(self) -> bool:
        """Whether a read has found Agno publishing at least one key at this URL."""
        return bool(self._keys)

    @property
    def reading(self) -> bool:
        return self._lock is not None and self._lock.locked()

    def _holds_current(self, kid: str) -> bool:
        age = None if self._read_at is None else time.monotonic() - self._read_at
        return age is not None and age < KEY_SET_MAX_AGE and kid in self._keys

    async def get(self, kid: str, admit_discovery: Callable[[], Awaitable[None]]) -> Optional[Any]:
        """The RSA public key with id ``kid``, or None when Agno does not publish one.

        Raises ``_KeySetUnavailable`` when the set has to be read and cannot be, or could
        not be less than ``KEY_SET_MIN_REFETCH`` seconds ago, and ``_DiscoveryBusy`` when
        too many callbacks already wait for this set's first read.
        """
        if self._holds_current(kid):
            return self._keys[kid]
        if self._lock is None:
            self._lock = asyncio.Lock()
        # A first read may wait for a discovery slot, and every callback behind it waits as
        # long. The slot limit counts only the one that asks, so the queue here has its own.
        if not self.has_keys and self._queued >= KEY_DISCOVERY_BURST:
            raise _DiscoveryBusy()
        self._queued += 1
        try:
            async with self._lock:
                # Another sign-in may have read the set while this one waited.
                if not self._holds_current(kid):
                    now = time.monotonic()
                    if self._tried_at is None or now - self._tried_at >= KEY_SET_MIN_REFETCH:
                        if not self.has_keys:
                            await admit_discovery()
                        self._tried_at = time.monotonic()
                        await self._read()
        finally:
            self._queued -= 1
        if self._read_at is None or time.monotonic() - self._read_at >= KEY_SET_MAX_AGE:
            raise _KeySetUnavailable(f"{self.url}: the last read failed, and it is too soon to read again")
        return self._keys.get(kid)

    async def _read(self) -> None:
        import httpx
        import jwt

        try:
            async with httpx.AsyncClient(timeout=KEY_SET_TIMEOUT) as client:
                response = await client.get(self.url)
            if response.status_code == 404:
                self._keys = {}
                self._read_at = time.monotonic()
                return
            response.raise_for_status()
            key_set = jwt.PyJWKSet.from_dict(response.json())
        except Exception as e:  # unreachable, too slow, an error status, or not a key set
            raise _KeySetUnavailable(f"{self.url}: {type(e).__name__}: {e}") from e
        self._keys = {
            jwk.key_id: jwk.key
            for jwk in key_set.keys
            if jwk.key_id and jwk.key_type == "RSA" and jwk.public_key_use in ("sig", None)
        }
        self._read_at = time.monotonic()


class AgentOSAuth(_AgentOSAuthorizationServer):
    """The AgentOS's own MCP authorization server, with sign-in on Agno.

    A person who connects Claude or ChatGPT signs in on Agno and comes back with their
    verified email, which becomes their user id on this AgentOS. There is no connect
    secret. The AgentOS handles consent, code exchange, and token rotation locally.

    Tokens ``AgentOSBuiltinAuth`` issued do not work here, even on the same database and
    signing key: their email was typed, not proven. A deployment that moves from the
    connect secret to sign-in on Agno has each person connect again.

    Tokens this server has issued keep working while Agno is down. This AgentOS verifies
    them with its own signing key, and renewing them needs only its database. Agno is
    needed only to sign in.

    Each successful refresh starts a new refresh_token_ttl window (30 days by default).
    Access tokens are capped at the shorter of access_token_ttl and refresh_token_ttl.
    With a local user directory, disabling a user blocks their MCP requests immediately.
    Removing them from their Agno organization alone does not end an existing connection.

    With JWT auth off, any Agno account that has this address registered can connect under
    its own email. Turning on JWT auth limits sign-in to the organization that owns the
    AgentOS, and ends the connections made while it was off: tokens issued then stop
    working, and each person signs in again. The same happens when JWT auth is turned off.

    Install the provider on an AgentOS and run its app lifespan to enable sign-in.

    Args:
        scopes: Permissions shared by every connector user. With AgentOS authorization
            enabled the default is empty, so local roles can decide access by identity.
            With authorization off the default is the built-in connector grant.
        url: The deployment's public origin. Defaults to ``AGENTOS_URL``. Agno sends the
            browser back to ``<url>/mcp-auth/agno/callback``, so it must be exact.
        verification_keys: Optional RSA keys for Agno sign-in. When REST also verifies
            JWTs, only keys trusted by both settings can establish a sign-in identity.
        sign_in_url: The page on Agno where the person signs in. Defaults to
            ``AGNO_SIGN_IN_URL``, then ``https://os.agno.com/connect/mcp``.
        api_url: Agno's API. Defaults to ``AGNO_OS_API_URL``, then
            ``https://os-api.agno.com/api/v1``. Without verification keys, an AgentOS's
            key set is read from ``{api_url}/operating-systems/{os_id}/jwks.json``.
        db, access_token_ttl, refresh_token_ttl, auth_code_ttl,
        signing_key_material, server_name, max_clients, enable_cimd: As on
            ``AgentOSBuiltinAuth``.
    """

    def __init__(
        self,
        *,
        url: Optional[str] = None,
        verification_keys: Optional[List[str]] = None,
        sign_in_url: Optional[str] = None,
        api_url: Optional[str] = None,
        db: Any = None,
        scopes: Optional[List[str]] = None,
        access_token_ttl: int = DEFAULT_ACCESS_TOKEN_TTL,
        refresh_token_ttl: int = DEFAULT_REFRESH_TOKEN_TTL,
        auth_code_ttl: int = DEFAULT_AUTH_CODE_TTL,
        signing_key_material: Optional[str] = None,
        server_name: Optional[str] = None,
        max_clients: int = DEFAULT_MAX_CLIENTS,
        enable_cimd: bool = True,
    ):
        self._settings_error: Optional[str] = None
        self._unavailable: Optional[str] = "Waiting for AgentOS to finish starting."
        try:
            url = _https_url(url or getenv("AGENTOS_URL") or "", "AGENTOS_URL")
            origin = urlsplit(url)
            if origin.path or origin.query or origin.fragment or origin.username is not None:
                raise ValueError("AGENTOS_URL must be a public origin without a path, credentials, query or fragment.")
            self._sign_in_url = _https_url(
                sign_in_url or getenv("AGNO_SIGN_IN_URL") or DEFAULT_SIGN_IN_URL, "sign_in_url"
            )
            self._api_url = _https_url(api_url or getenv("AGNO_OS_API_URL") or DEFAULT_API_URL, "api_url")
            if signing_key_material is not None and len(signing_key_material) < MIN_SIGNING_KEY_LENGTH:
                raise ValueError(f"AGENTOS_MCP_SIGNING_KEY needs at least {MIN_SIGNING_KEY_LENGTH} characters.")
        except ValueError as exc:
            self._settings_error = str(exc)
            # FastMCP requires a valid origin to construct its routes, even when they only serve a 503.
            url = "https://unconfigured.invalid"
            signing_key_material = None
        super().__init__(
            url=url,
            db=None,
            scopes=scopes,
            access_token_ttl=min(access_token_ttl, refresh_token_ttl),
            refresh_token_ttl=refresh_token_ttl,
            auth_code_ttl=auth_code_ttl,
            signing_key_material=signing_key_material,
            server_name=server_name,
            max_clients=max_clients,
            enable_cimd=enable_cimd,
        )
        self._callback_url = f"{str(self.base_url).rstrip('/')}{CALLBACK_PATH}"
        self._has_configured_scopes = scopes is not None
        self._verification_keys = verification_keys or []
        self._trusted_keys: Dict[str, Any] = {}
        self._key_sets: Dict[str, _AgnoKeySet] = {}
        self._jwt_bearer = JWTBearerTokenVerifier(None)
        self._discovery_lock = asyncio.Lock()
        self._waiting_peers: List[str] = []
        self._next_discovery = 0.0
        if db is not None:
            self._bind_store(db)

    def _bind_store(self, db: Any) -> None:
        if self.is_db_bound() or self._settings_error:
            return
        if db is None:
            self._settings_error = "AgentOSAuth needs a database. Configure PostgresDb or SqliteDb for MCP sign-in."
            return
        try:
            self.bind_db(db)
        except ValueError as exc:
            self._settings_error = str(exc)

    def _bind_to_app(self, app: "FastAPI", oauth_paths: Sequence[str]) -> None:
        from agno.os.middleware.jwt import AuthMiddleware

        self._unavailable = self._settings_error
        if app.middleware_stack is None:
            app.middleware_stack = app.build_middleware_stack()
        layer: Any = app.middleware_stack
        layers = []
        while layer is not None:
            if isinstance(layer, AuthMiddleware):
                layers.append(layer)
            layer = getattr(layer, "app", None)
        installed = sum(isinstance(mw.cls, type) and issubclass(mw.cls, AuthMiddleware) for mw in app.user_middleware)
        visible = len(layers) >= installed
        self._jwt_bearer._bind_middleware(layers if visible else [], getattr(app.state, "agent_os_id", None))
        if not visible:
            self._unavailable = "Cannot determine the effective JWT middleware for MCP sign-in."
        if self._unavailable:
            return

        key_sets = [_rsa_public_keys(self._verification_keys)] if self._verification_keys else []
        authorization = bool(getattr(app.state, "authorization_enabled", False))
        for layer in layers:
            authorization = authorization or bool(layer.authorization)
            validator = layer.validator
            if validator is not None:
                if not validator.validate or not validator.algorithm.startswith(("RS", "PS")):
                    self._unavailable = "MCP sign-in requires REST to verify JWTs with an RSA key."
                    return
                key_sets.append(_rsa_public_keys(validator.verification_keys, validator.jwks_keys.values()))
            if (validator is not None or layer.security_key) and not all(
                layer._is_route_excluded(path) for path in oauth_paths
            ):
                self._unavailable = "Exempt the MCP OAuth routes from authentication using mcp_auth_exempt_paths()."
                return

        # Only keys trusted by every configured verifier may establish a sign-in identity.
        keys = key_sets[0].copy() if key_sets else {}
        for other in key_sets[1:]:
            keys = {name: key for name, key in keys.items() if name in other}
        if not keys and (key_sets or any(layer.security_key for layer in layers)):
            self._unavailable = "Configure an RSA verification key trusted by the AgentOS to enable MCP sign-in."
        elif len(keys) > MAX_SIGN_IN_KEYS:
            self._unavailable = f"MCP sign-in supports at most {MAX_SIGN_IN_KEYS} RSA verification keys."
        if not self._has_configured_scopes:
            self._grant_scopes = [] if authorization else list(DEFAULT_GRANT_SCOPES)
            if self._cimd_manager is not None:
                self._cimd_manager.default_scope = " ".join(self._grant_scopes)
        with self._ready_lock:
            self._trusted_keys = keys
            self._issuers_ready = False

    def _key_namespace(self) -> str:
        """Its own signing keys, and separate ones for each way people may sign in.

        A token ``AgentOSBuiltinAuth`` issued for a typed email never verifies here. Nor
        does one issued while sign-in was open to any registration of this address, once
        verification keys limit it to the organization that owns the AgentOS.
        """
        trust = sorted(self._trusted_keys) if self._trusted_keys else self._api_url
        policy = [str(self.base_url).rstrip("/"), trust, sorted(set(self._grant_scopes))]
        return "|agno-sign-in:v2|" + _hash(json.dumps(policy, separators=(",", ":")))

    @classmethod
    def from_env(
        cls, db: Any = None, server_name: Optional[str] = None, *, scopes: Optional[List[str]] = None
    ) -> "AgentOSAuth":
        """Build from the deployment environment: ``AGENTOS_URL`` (the public origin), plus
        ``AGNO_SIGN_IN_URL``, ``AGNO_OS_API_URL``, ``AGENTOS_MCP_SIGNING_KEY`` and the
        ``JWT_*`` verification keys when they are set.

        ``AgentOSAuth()`` reads the same variables except the signing key, which it takes
        only as ``signing_key_material=``.

        The db is optional here: pass ``AgentOSAuth.from_env()`` straight to
        ``AgentOS(db=..., mcp_auth=...)`` and it binds to the AgentOS db.
        """
        return cls(
            db=db, signing_key_material=getenv("AGENTOS_MCP_SIGNING_KEY"), server_name=server_name, scopes=scopes
        )

    def get_routes(self, mcp_path: Optional[str] = None) -> "List[Route]":
        from starlette.routing import Route

        routes = super().get_routes(mcp_path)
        routes.append(Route(CALLBACK_PATH, endpoint=self._sign_in_callback, methods=["GET"]))
        for route in routes:
            route.app = partial(self._serve_oauth_route, route.app)
        return routes

    async def _serve_oauth_route(self, endpoint: "ASGIApp", scope: "Scope", receive: "Receive", send: "Send") -> None:
        if self._unavailable:
            response = self._unavailable_response()
            await response(scope, receive, send)
            return
        await endpoint(scope, receive, send)

    def _unavailable_response(self) -> "Response":
        return self._message_page("<h1>MCP sign-in unavailable.</h1>Contact the AgentOS administrator.", 503)

    async def load_access_token(self, token: str) -> Optional["AccessToken"]:
        if self._unavailable:
            return None
        return await super().load_access_token(token)

    # ==================== Sign-in on Agno ====================

    async def _begin_identification(self, request: "Request", txn_id: str, payload: Dict[str, Any]) -> Any:
        """Send the browser to sign in on Agno, with a state this browser also keeps."""
        from starlette.responses import RedirectResponse

        if _VERIFIED_EMAIL in payload:
            # Signed in already: only the approve page the callback served can go on.
            return self._message_page(_NOT_FOUND_HTML + _RESTART_HTML, 404)
        # The state ties Agno's answer to this pending authorization and to this browser.
        state = f"{txn_id}.{secrets.token_urlsafe(16)}"
        params = {"redirect_uri": self._callback_url, "state": state}
        if self._trusted_keys:
            # Agno signs only for an AgentOS registered with one of these keys.
            params["key"] = ",".join(self._trusted_keys)
        query = urlencode(params)
        separator = "&" if urlsplit(self._sign_in_url).query else "?"
        response = RedirectResponse(
            f"{self._sign_in_url}{separator}{query}", status_code=302, headers=self._consent_headers()
        )
        response.set_cookie(
            _state_cookie(txn_id),
            state,
            max_age=DEFAULT_TRANSACTION_TTL,
            httponly=True,
            samesite="lax",
            secure=self._deployment_is_https(),
            path=CALLBACK_PATH,
        )
        return response

    async def _sign_in_callback(self, request: "Request") -> Any:
        """Check what Agno sent back and show the approve page for the verified email."""
        from starlette.responses import RedirectResponse

        params = request.query_params
        # The answer must come back to the browser that left for sign-in.
        state = params.get("state", "")
        txn_id = state.split(".", 1)[0]
        cookie_name = _state_cookie(txn_id)
        cookie_state = request.cookies.get(cookie_name, "")
        if not state or not cookie_state or not _constant_time_equals(state, cookie_state):
            return self._refused("the state does not match the one this browser left with")
        payload = await self._run(self._load_transaction_sync, txn_id)
        if payload is None or _VERIFIED_EMAIL in payload:
            return self._message_page(_NOT_FOUND_HTML + _RESTART_HTML, 404)
        secure_cookie = self._deployment_is_https()

        if "error" in params:
            # Only the originating browser can cancel a pending sign-in.
            if params["error"] == "access_denied":
                log_info("MCP sign-in cancelled")
            else:
                log_warning(f"MCP sign-in on Agno did not complete: {params['error'][:64]!r}")
            closed = await self._run(self._consume_transaction_sync, txn_id)
            if closed is None:
                return self._message_page(_NOT_FOUND_HTML + _RESTART_HTML, 404)
            denied = RedirectResponse(
                construct_redirect_uri(closed["redirect_uri"], error="access_denied", state=closed.get("state")),
                status_code=302,
                headers=self._consent_headers(),
            )
            denied.delete_cookie(cookie_name, path=CALLBACK_PATH, secure=secure_cookie, httponly=True, samesite="lax")
            return denied

        try:
            peer = request.client.host if request.client else ""
            email = await self._verify_assertion(params.get("assertion", ""), state, peer)
        except _DiscoveryBusy:
            response = self._message_page("<h1>Sign-in is busy.</h1>Retry shortly.", 429)
            response.headers["Retry-After"] = str(max(1, int(KEY_DISCOVERY_INTERVAL)))
            return response
        except _KeySetUnavailable as e:
            log_warning(f"MCP sign-in could not read Agno's key set at {e}")
            return self._message_page(
                "<h1>Could not reach Agno to confirm your sign-in.</h1>Try again in a minute. " + _RESTART_HTML,
                503,
            )
        except _SignInRefused as e:
            await self._run(self._consume_transaction_sync, txn_id)
            return self._refused(str(e))

        # Rotate the transaction ID so the original consent link cannot approve this identity.
        consumed = await self._run(self._consume_transaction_sync, txn_id)
        if consumed is None:
            return self._message_page(_NOT_FOUND_HTML + _RESTART_HTML, 404)
        approve_txn = secrets.token_urlsafe(32)
        await self._run(
            self._store_transaction_sync,
            approve_txn,
            consumed["client_id"],
            {**consumed, _VERIFIED_EMAIL: email},
        )
        log_info(f"MCP sign-in on Agno confirmed {email} for client {consumed['client_id']}")

        client_name = await self._display_name(consumed["client_id"])
        signed_in_html = f"<p>Signed in as <strong>{html.escape(email)}</strong></p>"
        response = self._render_page(
            approve_txn, consumed, client_name, "", None, secure_cookie, subtitle_html=signed_in_html
        )
        response.delete_cookie(cookie_name, path=CALLBACK_PATH, secure=secure_cookie, httponly=True, samesite="lax")
        return response

    async def _verify_assertion(self, assertion: str, state: str, peer: str) -> str:
        """The verified email ``assertion`` names, as a user id.

        Raises ``_SignInRefused`` when it is not a sign-in for this AgentOS and this state,
        and ``_KeySetUnavailable`` when Agno's key set cannot be read.
        """
        import jwt

        try:
            kid = jwt.get_unverified_header(assertion).get("kid")
            unverified = jwt.decode(assertion, options={"verify_signature": False})
        except Exception as e:
            raise _SignInRefused("the assertion is not a JWT") from e
        keys = list(self._trusted_keys.values()) or [await self._published_key(kid, unverified.get("os_id"), peer)]
        claims: Optional[Dict[str, Any]] = None
        for key in keys:
            try:
                claims = jwt.decode(
                    assertion,
                    key,
                    algorithms=["RS256"],
                    audience=self._callback_url,
                    issuer=ASSERTION_ISSUER,
                    leeway=ASSERTION_CLOCK_LEEWAY,
                    options={"require": ["iss", "aud", "iat", "exp", "nonce", "email"], "strict_aud": True},
                )
                break
            except jwt.InvalidSignatureError:
                continue  # another trusted key may have signed it
            except Exception as e:  # PyJWT's own errors, and a TypeError for a claim of the wrong type
                raise _SignInRefused(f"the assertion did not verify: {type(e).__name__}: {e}") from e
        if claims is None:
            raise _SignInRefused("the assertion is not signed with a key this AgentOS trusts")
        nonce = claims["nonce"]
        if not isinstance(nonce, str) or not _constant_time_equals(nonce, state):
            raise _SignInRefused("the assertion was issued for another sign-in")
        if claims.get("email_verified") is not True:
            raise _SignInRefused("the email is not verified")
        if int(claims["exp"]) - int(claims["iat"]) > MAX_ASSERTION_LIFETIME:
            raise _SignInRefused("the assertion lives longer than a sign-in assertion may")
        email = claims["email"]
        if (
            not isinstance(email, str)
            or len(email) > MAX_EMAIL_LENGTH
            or not email.isprintable()
            or is_reserved_principal(email)
            or not _VERIFIED_ADDRESS.fullmatch(email)
        ):
            raise _SignInRefused("the assertion's email cannot be a user id")
        return email

    async def _admit_discovery(self, peer: str) -> None:
        """Pace first reads with a FIFO wait and leave room for other browsers."""
        if len(self._waiting_peers) >= KEY_DISCOVERY_BURST or self._waiting_peers.count(peer) >= 2:
            raise _DiscoveryBusy()
        self._waiting_peers.append(peer)
        try:
            async with self._discovery_lock:
                delay = self._next_discovery - (KEY_DISCOVERY_BURST - 1) * KEY_DISCOVERY_INTERVAL - time.monotonic()
                if delay > 0:
                    await asyncio.sleep(delay)
                self._next_discovery = max(self._next_discovery, time.monotonic()) + KEY_DISCOVERY_INTERVAL
        finally:
            self._waiting_peers.remove(peer)

    async def _published_key(self, kid: Any, os_id: Any, peer: str) -> Any:
        """The key Agno publishes as ``kid`` for the AgentOS ``os_id``, with no verification
        keys here. Both come from the assertion before it is verified."""
        if not isinstance(kid, str) or not kid:
            raise _SignInRefused("the assertion names no signing key")
        try:
            # Canonical form, so the id cannot reshape the key set URL.
            os_id = str(uuid.UUID(os_id))
        except (TypeError, ValueError, AttributeError):
            raise _SignInRefused("the assertion's os_id is not a UUID") from None
        key_set = self._key_sets.pop(os_id, None)
        if key_set is None:
            key_set = _AgnoKeySet(f"{self._api_url}/operating-systems/{os_id}/jwks.json")
        self._key_sets[os_id] = key_set  # now the most recently used
        try:
            key = await key_set.get(kid, partial(self._admit_discovery, peer))
        finally:
            while len(self._key_sets) > KEY_SETS_HELD:
                # Keep known keys when evicting an unverified OS ID.
                idle = [held for held, kept in self._key_sets.items() if not kept.reading]
                if not idle:
                    break
                oldest = next((held for held in idle if not self._key_sets[held].has_keys), idle[0])
                del self._key_sets[oldest]
        if key is None:
            raise _SignInRefused(f"the assertion is signed with a key Agno does not publish: {kid[:64]!r}")
        return key

    def _refused(self, reason: str) -> Any:
        log_warning(f"MCP sign-in refused: {reason}")
        return self._message_page("<h1>Sign-in could not be confirmed.</h1>" + _RESTART_HTML, 400)

    # ==================== Approve ====================

    async def _identify(
        self, request: "Request", form: Any, txn_id: str, payload: Dict[str, Any]
    ) -> Union[_Identified, "Response"]:
        """The email Agno verified when the person came back. A typed ``email`` or
        ``secret`` field is ignored: only an authorization that went through sign-in can
        be approved."""
        email = payload.get(_VERIFIED_EMAIL)
        if not email:
            log_warning(f"MCP approval refused for client {payload['client_id']}: the person has not signed in on Agno")
            return self._message_page(_NOT_FOUND_HTML + _RESTART_HTML, 404)
        return _Identified(txn_id=txn_id, email=email)
