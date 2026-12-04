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
   keys. The same state goes into a cookie on the browser.
3. Agno redirects back to ``CALLBACK_PATH`` with ``assertion`` and ``state``, or with
   ``error`` and ``state`` when the person did not sign in.
4. The callback checks the state against the cookie, checks the assertion, claims the
   pending authorization, and shows an approve page that names the email.
5. Approve mints the authorization code for that email. Deny returns ``access_denied``.

Who can sign in follows the JWT auth the AgentOS already has:

- With verification keys (``JWT_VERIFICATION_KEY``, ``JWT_JWKS_FILE``, the keys of
  ``AgentOS(authorization=...)``, or ``verification_keys=``), ``key`` carries their
  thumbprints. Agno signs only for an AgentOS registered with one of those keys, in an
  organization the person belongs to, and the assertion must verify with one of the keys
  held here. The callback makes no call to Agno.
- Without verification keys, Agno signs for the AgentOS registered at this address in one
  of the person's organizations. The assertion's ``os_id`` names that registration, and the
  signature must verify with the key Agno publishes for it at
  ``{api_url}/operating-systems/{os_id}/jwks.json``. Anyone with an Agno account can
  register this address, so anyone can sign in, as their own verified email.

In both modes the assertion must be an RS256 JWT whose ``aud`` is exactly this AgentOS's
callback URL, ``iss`` is ``agent-os-api``, ``nonce`` is the state and ``email_verified`` is
true, that lives no longer than ``MAX_ASSERTION_LIFETIME``, and whose ``email`` is a plain
address that can be a user id here.
"""

import base64
import hashlib
import html
import secrets
import time
import uuid
from os import getenv
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Union
from urllib.parse import urlencode, urlsplit

from agno.os.mcp_auth_builtin import (
    _NOT_FOUND_HTML,
    _RESTART_HTML,
    DEFAULT_ACCESS_TOKEN_TTL,
    DEFAULT_AUTH_CODE_TTL,
    DEFAULT_MAX_CLIENTS,
    DEFAULT_REFRESH_TOKEN_TTL,
    DEFAULT_TRANSACTION_TTL,
    _AgentOSAuthorizationServer,
    _constant_time_equals,
    _Identified,
    _is_loopback_host,
    _normalize_email,
)
from agno.utils.log import log_info, log_warning

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.routing import Route

    from agno.os.middleware.jwt import JWTValidator

# Where Agno sends the browser back after sign-in, on this AgentOS's public origin.
CALLBACK_PATH = "/mcp-auth/agno/callback"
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
# How soon the key set may be read again for a key id it does not hold. Anyone can start a
# sign-in, so without this each made-up key id would be a request to Agno.
KEY_SET_MIN_REFETCH = 10.0
# How many key sets are held at once, least recently used dropped first. The os id that
# picks a key set comes from an assertion not yet verified, so each made-up id adds one.
KEY_SETS_HELD = 16
# The sign-in page takes at most this many key thumbprints.
MAX_SIGN_IN_KEYS = 8

_STATE_COOKIE = "agno_mcp_sign_in"
# The key a pending authorization keeps the verified email under once the person is back.
_VERIFIED_EMAIL = "verified_email"


class _SignInRefused(Exception):
    """The assertion, or the request that carried it, is not a sign-in this AgentOS accepts."""


class _KeySetUnavailable(Exception):
    """Agno's key set for this AgentOS could not be read."""


def _https_url(value: str, name: str) -> str:
    """``value`` without a trailing slash, when it is https, or http on this machine.

    The key set is the trust root for every sign-in, so it is never read over plain HTTP
    from another host.
    """
    parts = urlsplit(value)
    if parts.hostname and (parts.scheme == "https" or (parts.scheme == "http" and _is_loopback_host(parts.hostname))):
        return value.rstrip("/")
    raise ValueError(f"{name} must be an https URL (http only on localhost), got {value!r}.")


def _thumbprint(public_key: Any) -> str:
    """The key's name on the sign-in page, the unpadded base64url of the SHA-256 of its DER
    ``SubjectPublicKeyInfo``. Agno computes the same value for the keys it holds."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    der = public_key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.urlsafe_b64encode(hashlib.sha256(der).digest()).rstrip(b"=").decode()


def _rsa_public_keys(validator: "JWTValidator") -> Dict[str, Any]:
    """The RSA public keys a JWT validator holds, by thumbprint. It leaves out HMAC secrets
    and keys of other types, because Agno signs sign-in assertions with RS256."""
    from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey
    from jwt.algorithms import RSAAlgorithm

    candidates = [jwk.key for jwk in validator.jwks_keys.values()]
    for text in validator.verification_keys:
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
    at most once every ``KEY_SET_MIN_REFETCH`` seconds, so a key Agno adds when it rotates
    is picked up without waiting for the set to age out.
    """

    def __init__(self, url: str) -> None:
        self.url = url
        self._keys: Dict[str, Any] = {}
        self._read_at: Optional[float] = None

    async def get(self, kid: str) -> Optional[Any]:
        """The RSA public key with id ``kid``, or None when Agno does not publish one.

        Raises ``_KeySetUnavailable`` when the set has to be read and cannot be.
        """
        age = None if self._read_at is None else time.monotonic() - self._read_at
        if age is None or age >= KEY_SET_MAX_AGE or (kid not in self._keys and age >= KEY_SET_MIN_REFETCH):
            await self._read()
        return self._keys.get(kid)

    async def _read(self) -> None:
        import httpx
        import jwt

        try:
            async with httpx.AsyncClient(timeout=KEY_SET_TIMEOUT) as client:
                response = await client.get(self.url)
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
    secret. Everything after sign-in (the approve page, codes, tokens, refresh rotation,
    signing keys) is the same as ``AgentOSBuiltinAuth``.

    Tokens this server has issued keep working while Agno is down. This AgentOS verifies
    them with its own signing key, and renewing them needs only its database. Agno is
    needed only to sign in.

    The AgentOS checks sign-in once. A person removed from the Agno organization keeps
    access until their refresh token expires (``refresh_token_ttl``, renewed on every use)
    or the signing key is rotated.

    Who can sign in follows the AgentOS's JWT auth. With verification keys, only members
    of the organization that registered this AgentOS with one of those keys. Without them,
    anyone whose Agno organization registers this address.

    Args:
        url: The deployment's public origin, the value of ``AGENTOS_URL``. Agno sends the
            browser back to ``<url>/mcp-auth/agno/callback``, so it must be exact.
        verification_keys: JWT verification keys to trust, added to ``JWT_VERIFICATION_KEY``,
            ``JWT_JWKS_FILE`` and, once AgentOS resolves this provider, the keys of
            ``AgentOS(authorization=...)``.
        sign_in_url: The page on Agno where the person signs in. Defaults to
            ``AGNO_SIGN_IN_URL``, then ``https://os.agno.com/connect/mcp``.
        api_url: Agno's API. Defaults to ``AGNO_OS_API_URL``, then
            ``https://os-api.agno.com/api/v1``. Without verification keys, an AgentOS's
            key set is read from ``{api_url}/operating-systems/{os_id}/jwks.json``.
        db, scopes, access_token_ttl, refresh_token_ttl, auth_code_ttl,
        signing_key_material, server_name, max_clients, enable_cimd: As on
            ``AgentOSBuiltinAuth``.
    """

    def __init__(
        self,
        *,
        url: str,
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
        from agno.os.middleware.jwt import JWTValidator

        sign_in_url = _https_url(sign_in_url or getenv("AGNO_SIGN_IN_URL") or DEFAULT_SIGN_IN_URL, "sign_in_url")
        api_url = _https_url(api_url or getenv("AGNO_OS_API_URL") or DEFAULT_API_URL, "api_url")
        super().__init__(
            url=url,
            db=db,
            scopes=scopes,
            access_token_ttl=access_token_ttl,
            refresh_token_ttl=refresh_token_ttl,
            auth_code_ttl=auth_code_ttl,
            signing_key_material=signing_key_material,
            server_name=server_name,
            max_clients=max_clients,
            enable_cimd=enable_cimd,
        )
        self._sign_in_url = sign_in_url
        self._api_url = api_url
        self._callback_url = f"{str(self.base_url).rstrip('/')}{CALLBACK_PATH}"
        # The AgentOS's JWT auth loads its keys with this same validator, from these keys and
        # the JWT_* variables. validate=False only lets it hold no key at all.
        self._given_keys = JWTValidator(verification_keys=verification_keys, validate=False)
        # The RSA public keys trusted to sign an assertion, by thumbprint. Empty means
        # Agno's published key sets decide, held in ``_key_sets`` by os id.
        self._trusted_keys = self._keys_from(self._given_keys)
        self._key_sets: Dict[str, _AgnoKeySet] = {}

    @staticmethod
    def _keys_from(*validators: "JWTValidator") -> Dict[str, Any]:
        """The RSA public keys the validators hold together, by thumbprint.

        JWT auth whose keys are all HMAC secrets or EC keys could verify no sign-in, so this
        raises ValueError for it rather than refuse every sign-in later.
        """
        keys: Dict[str, Any] = {}
        for validator in validators:
            keys.update(_rsa_public_keys(validator))
        if not keys and any(v.verification_keys or v.jwks_keys for v in validators):
            raise ValueError(
                "AgentOSAuth: the JWT verification keys of this AgentOS include no RSA public key, and Agno "
                "signs MCP sign-ins with RS256, so no sign-in could be verified. Add this AgentOS's public "
                "key from Agno to JWT_VERIFICATION_KEY or JWT_JWKS_FILE."
            )
        if len(keys) > MAX_SIGN_IN_KEYS:
            raise ValueError(
                f"AgentOSAuth: the sign-in page takes at most {MAX_SIGN_IN_KEYS} verification keys, "
                f"and this AgentOS has {len(keys)} RSA public keys."
            )
        return keys

    def bind_agentos(self, jwt_validator: "Optional[JWTValidator]", security_key: Optional[str]) -> None:
        """Take the AgentOS's JWT verification keys and check sign-in against its auth.

        AgentOS calls this when it resolves ``mcp_auth``, with the validator its JWT auth
        uses (None without JWT auth) and its ``OS_SECURITY_KEY``. Calling it again replaces
        what an earlier call gave.

        Raises ValueError when the AgentOS has a security key and no verification keys. Its
        REST API would then take only the shared key, while anyone whose Agno organization
        registers this address could sign in to MCP.
        """
        validators = [self._given_keys] + ([jwt_validator] if jwt_validator is not None else [])
        self._trusted_keys = self._keys_from(*validators)
        if self._trusted_keys:
            return
        if security_key:
            raise ValueError(
                "AgentOSAuth: OS_SECURITY_KEY is set but JWT auth is off, so MCP sign-in on Agno would not be "
                "limited to your organization while the REST API takes only the shared key. Turn on JWT auth "
                "(JWT_VERIFICATION_KEY, JWT_JWKS_FILE or AgentOS(authorization=...)) with this AgentOS's key "
                "from Agno."
            )
        if not _is_loopback_host(urlsplit(self._callback_url).hostname):
            log_warning(
                "AgentOSAuth: JWT auth is off, so any Agno account that registers this AgentOS's address "
                "can connect to MCP. Turn on JWT auth with this AgentOS's key from Agno to limit sign-in "
                "to your organization."
            )

    @classmethod
    def from_env(cls, db: Any = None, server_name: Optional[str] = None) -> "AgentOSAuth":
        """Build from the deployment environment: ``AGENTOS_URL`` (the public origin), plus
        ``AGNO_SIGN_IN_URL``, ``AGNO_OS_API_URL``, ``AGENTOS_MCP_SIGNING_KEY`` and the
        ``JWT_*`` verification keys when they are set.

        The db is optional here: pass ``AgentOSAuth.from_env()`` straight to
        ``AgentOS(db=..., mcp_auth=...)`` and it binds to the AgentOS db.
        """
        url = getenv("AGENTOS_URL")
        if not url:
            raise ValueError(
                "AgentOSAuth.from_env() requires AGENTOS_URL: the deployment's public origin "
                "(e.g. https://my-os.up.railway.app). Agno sends the browser back there after sign-in. "
                "(Pass url=... to construct it directly instead.)"
            )
        return cls(url=url, db=db, signing_key_material=getenv("AGENTOS_MCP_SIGNING_KEY"), server_name=server_name)

    def get_routes(self, mcp_path: Optional[str] = None) -> "List[Route]":
        from starlette.routing import Route

        routes = super().get_routes(mcp_path)
        routes.append(Route(CALLBACK_PATH, endpoint=self._sign_in_callback, methods=["GET"]))
        return routes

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
            _STATE_COOKIE,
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
        params = request.query_params
        if "error" in params:
            error = params.get("error", "")[:64]
            log_warning(f"MCP sign-in on Agno did not complete: {error!r}")
            return self._message_page(
                "<h1>Sign-in on Agno did not complete.</h1>"
                f"<p>Agno answered <code>{html.escape(error)}</code>.</p>{_RESTART_HTML}",
                400,
            )
        # The answer must come back to the browser that left for sign-in.
        state = params.get("state", "")
        cookie_state = request.cookies.get(_STATE_COOKIE, "")
        if not state or not cookie_state or not _constant_time_equals(state, cookie_state):
            return self._refused("the state does not match the one this browser left with")
        txn_id = state.split(".", 1)[0]
        payload = await self._run(self._load_transaction_sync, txn_id)
        if payload is None or _VERIFIED_EMAIL in payload:
            return self._message_page(_NOT_FOUND_HTML + _RESTART_HTML, 404)

        try:
            email = await self._verify_assertion(params.get("assertion", ""), state)
        except _KeySetUnavailable as e:
            log_warning(f"MCP sign-in could not read Agno's key set at {e}")
            return self._message_page(
                "<h1>Could not reach Agno to confirm your sign-in.</h1>Try again in a minute. " + _RESTART_HTML,
                503,
            )
        except _SignInRefused as e:
            return self._refused(str(e))

        # Claim the pending authorization, so one assertion is used once. The verified
        # email goes under a new id that only this browser's approve page holds: the old
        # id was in the consent URL, and whoever knows it must not be able to approve.
        consumed = await self._run(self._consume_transaction_sync, txn_id)
        if consumed is None:
            return self._message_page(_NOT_FOUND_HTML + _RESTART_HTML, 404)
        approve_txn = secrets.token_urlsafe(32)
        await self._run(
            self._store_transaction_sync, approve_txn, consumed["client_id"], {**consumed, _VERIFIED_EMAIL: email}
        )
        log_info(f"MCP sign-in on Agno confirmed {email} for client {consumed['client_id']}")

        client_name = await self._display_name(consumed["client_id"])
        signed_in_html = f"<p>Signed in as <strong>{html.escape(email)}</strong></p>"
        secure_cookie = self._deployment_is_https()
        response = self._render_page(approve_txn, consumed, client_name, signed_in_html, None, secure_cookie)
        response.delete_cookie(_STATE_COOKIE, path=CALLBACK_PATH, secure=secure_cookie, httponly=True, samesite="lax")
        return response

    async def _verify_assertion(self, assertion: str, state: str) -> str:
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
        keys = list(self._trusted_keys.values()) or [await self._published_key(kid, unverified.get("os_id"))]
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
        email = _normalize_email(claims["email"])
        if email is None:
            raise _SignInRefused("the assertion's email cannot be a user id")
        return email

    async def _published_key(self, kid: Any, os_id: Any) -> Any:
        """The key Agno publishes as ``kid`` for the AgentOS ``os_id``, with no verification
        keys here. Both come from the assertion before it is verified."""
        if not isinstance(kid, str) or not kid:
            raise _SignInRefused("the assertion names no signing key")
        try:
            # Canonical form, so the id cannot reshape the key set URL.
            os_id = str(uuid.UUID(os_id))
        except (TypeError, ValueError, AttributeError):
            raise _SignInRefused("the assertion's os_id is not a UUID") from None
        key_set = self._key_sets.pop(os_id, None) or _AgnoKeySet(f"{self._api_url}/operating-systems/{os_id}/jwks.json")
        self._key_sets[os_id] = key_set  # now the most recently used
        while len(self._key_sets) > KEY_SETS_HELD:
            del self._key_sets[next(iter(self._key_sets))]
        key = await key_set.get(kid)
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
