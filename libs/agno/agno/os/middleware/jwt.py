"""JWT Middleware for AgentOS - JWT Authentication with optional RBAC."""

import fnmatch
import hmac
import json
import re
from dataclasses import replace
from enum import Enum
from functools import partial
from os import getenv
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Set, Tuple, Union
from urllib.parse import unquote

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from agno.os.auth import (
    INTERNAL_SCHEDULER_USER_ID,
    aprovision_user_with_default_role,
    build_insufficient_permissions_detail,
    internal_http_scopes,
    scheduler_http_scopes,
)
from agno.os.middleware.cors import OriginPolicy
from agno.os.scopes import (
    DENIES_CLAIM,
    AgentOSScope,
    RouteScopeCheck,
    apply_scope_denies,
    get_default_scope_mappings,
    get_required_scopes_for_route,
    get_resource_context_from_path,
    has_required_scopes,
    is_built_in,
    restrict_scope_claims,
    without_renamed_defaults,
)
from agno.os.service_accounts import SERVICE_ACCOUNT_PRINCIPAL_PREFIX, authenticate_service_account_request
from agno.os.service_accounts import TOKEN_PREFIX as SERVICE_ACCOUNT_TOKEN_PREFIX
from agno.utils.log import log_debug, log_warning

if TYPE_CHECKING:
    from jwt import PyJWK

    from agno.os.service_accounts import ServiceAccountVerifier

# Private request.state marker set only by this middleware once it has decided a request's
# auth. The mount short-circuit reads THIS, not the public request.state.authenticated
# flag, so no other middleware can trip it.
_AUTH_COMPLETE_ATTR = "_agno_auth_complete"

# Set only after signature verification AND endpoint permission checks. Unlike the
# completion marker, this is never set by unverified development mode or scheduler/PAT auth.
_VERIFIED_API_JWT = object()

# The control characters: U+0000 to U+001F and U+007F to U+009F.
_CONTROL_CHARACTER = re.compile(r"[\x00-\x1f\x7f-\x9f]")


# The built-in MCP OAuth server gives a connection whose token carries no email the
# identity ``__oauth__:<client_id>``; a connection made with an email is that email.
# A double-underscore sentinel (like ``__scheduler__``), not a bare ``oauth:`` prefix, so
# it can never collide with a real IdP subject -- ``oauth:`` could match a hand-namespaced
# customer sub and 401 it. Single source of truth: the built-in AS mints with this exact
# constant (agno.os.mcp_auth_builtin imports it), so the minting and the reserved-guard
# below cannot drift.
MCP_OAUTH_PRINCIPAL_PREFIX = "__oauth__:"

# Where Agno sends the browser back after MCP sign-in, on the AgentOS's public origin.
# A sign-in assertion names that full URL as its ``aud``, and no API token does.
MCP_SIGN_IN_CALLBACK_PATH = "/mcp-auth/agno/callback"

# Server-assigned identity namespaces a human JWT must never claim as its subject.
# Service accounts live in ``sa:``, the scheduler is ``__scheduler__``, and the built-in
# MCP OAuth server assigns ``__oauth__:`` to a connection that gave no email.
RESERVED_PRINCIPAL_PREFIXES = (SERVICE_ACCOUNT_PRINCIPAL_PREFIX, MCP_OAUTH_PRINCIPAL_PREFIX)


def is_reserved_principal(user_id: Any) -> bool:
    """Whether a JWT subject is trying to claim a system-reserved identity.

    Service-account principals live in the ``sa:`` namespace, the scheduler runs as
    ``__scheduler__``, and MCP-OAuth clients live in ``__oauth__:``; all are first-party
    identities the server assigns, never something a human JWT should present. Copying
    such a ``sub`` into ``request.state.user_id`` would let any JWT holder impersonate
    that principal in run attribution, session-ownership checks, and audit trails.
    Callers reject the token instead.
    """
    return isinstance(user_id, str) and (
        user_id.startswith(RESERVED_PRINCIPAL_PREFIXES) or user_id == INTERNAL_SCHEDULER_USER_ID
    )


def resolve_expected_audience(
    *,
    verify_audience: bool,
    audience: Optional[Union[str, Iterable[str]]],
    os_id: Optional[str],
) -> Optional[Union[str, Iterable[str]]]:
    """The expected JWT audience for ``JWTValidator.validate_token``.

    The configured audience, falling back to the AgentOS id, and only when audience
    verification is enabled. Single source of this rule so every JWT-verifying surface --
    the parent ``AuthMiddleware`` (REST), the MCP ``JWTBearerTokenVerifier``, and the
    WebSocket auth path -- resolves it identically. (The MCP copy once lacked the fallback,
    enforcing ``verify_audience=True`` on REST but not ``/mcp``; keeping it here stops that
    class of drift recurring across the three call sites.)
    """
    if not verify_audience:
        return None
    return audience or os_id


def verification_keys_from_env(algorithm: str) -> List[str]:
    """The verification keys in ``JWT_VERIFICATION_KEY``.

    For an asymmetric algorithm the value may hold several keys separated by commas, so one
    AgentOS can verify tokens from several issuers, each with its own key. PEM and base64 text
    hold no comma. An HMAC secret can, and splitting it would turn one secret into several
    shorter ones that each verify a token, so with an HS algorithm the whole value is one key.
    """
    value = getenv("JWT_VERIFICATION_KEY", "")
    if not value:
        return []
    if (algorithm or "").upper().startswith("HS"):
        return [value]
    return [key.strip() for key in value.split(",") if key.strip()]


def _refuse_mcp_sign_in_assertion(payload: Dict[str, Any]) -> None:
    """Raise ``InvalidAudienceError`` for an MCP sign-in assertion.

    Agno signs a sign-in assertion with the same OS key that verifies this AgentOS's API
    tokens, so for its minute of life it would pass as an API token for its email. Its
    ``aud`` ends with the sign-in callback path, which no API token's does. The check
    holds whether or not audience verification is on.
    """
    import jwt

    audience = payload.get("aud")
    if isinstance(audience, str) and audience.endswith(MCP_SIGN_IN_CALLBACK_PATH):
        raise jwt.InvalidAudienceError("An MCP sign-in assertion is not an API token")


def _route_action(required_scopes: List[str]) -> Optional[str]:
    """The single action a route requires (``read`` / ``run`` / ``write`` / ...),
    or None when the route's required scopes span more than one action.

    Only used to populate ``AuthorizationContext.action`` for providers that decide
    per-resource (managed roles). The default scope provider's ``authorize_route``
    ignores ``ctx.action`` and matches against ``required_scopes`` directly, so this
    can never change the default decision. A resource route in the shipped mappings
    requires exactly one scope, hence one action; returning None for the ambiguous
    case makes ``EngineAuthorizationProvider`` fall back to AND-ing every scope."""
    actions = {s.rsplit(":", 1)[1] for s in required_scopes if ":" in s}
    return next(iter(actions)) if len(actions) == 1 else None


class TokenSource(str, Enum):
    """Enum for JWT token source options."""

    HEADER = "header"
    COOKIE = "cookie"
    BOTH = "both"  # Try header first, then cookie


class JWTValidator:
    """
    JWT token validator that can be used standalone or within JWTMiddleware.

    This class handles:
    - Loading verification keys (static keys or JWKS files)
    - Validating JWT signatures
    - Extracting claims from tokens

    It can be stored on app.state for use by WebSocket handlers or other
    components that need JWT validation outside of the HTTP middleware chain.

    Example:
        # Create validator
        validator = JWTValidator(
            verification_keys=["your-public-key"],
            algorithm="RS256",
        )

        # Validate a token
        try:
            payload = validator.validate(token)
            user_id = payload.get("sub")
            scopes = payload.get("scopes", [])
        except jwt.InvalidTokenError as e:
            print(f"Invalid token: {e}")

        # Store on app.state for WebSocket access
        app.state.jwt_validator = validator
    """

    def __init__(
        self,
        verification_keys: Optional[List[str]] = None,
        jwks_file: Optional[str] = None,
        algorithm: str = "RS256",
        validate: bool = True,
        scopes_claim: str = "scopes",
        user_id_claim: str = "sub",
        session_id_claim: str = "session_id",
        audience_claim: str = "aud",
        issuer: Optional[str] = None,
        issuer_claim: str = "iss",
        leeway: int = 10,
        admin_scope: Optional[str] = None,
    ):
        """
        Initialize the JWT validator.

        Args:
            verification_keys: List of keys for verifying JWT signatures.
                              For asymmetric algorithms (RS256, ES256), these should be public keys.
                              For symmetric algorithms (HS256), these are shared secrets.
                              The keys in the JWT_VERIFICATION_KEY env var are added to this list:
                              several keys separated by commas for an asymmetric algorithm, one
                              secret for a symmetric one.
            jwks_file: Path to a static JWKS (JSON Web Key Set) file containing public keys.
            algorithm: JWT algorithm (default: RS256).
            validate: Whether to validate the JWT token (default: True).
            scopes_claim: JWT claim name for scopes (default: "scopes").
            user_id_claim: JWT claim name for user ID (default: "sub").
            session_id_claim: JWT claim name for session ID (default: "session_id").
            audience_claim: JWT claim name for audience (default: "aud").
            issuer: Expected token issuer. When set, a token whose issuer claim does
                    not match exactly is rejected. Pin this whenever more than one
                    IdP can mint tokens your keys verify.
            issuer_claim: JWT claim name for issuer (default: "iss").
            leeway: Seconds of leeway for clock skew tolerance (default: 10).
            admin_scope: The scope that grants admin access (default: "agent_os:admin").
                         Used when a token's denies claim restricts an admin token.
        """
        self.algorithm = algorithm
        self.validate = validate
        self.scopes_claim = scopes_claim
        self.user_id_claim = user_id_claim
        self.session_id_claim = session_id_claim
        self.audience_claim = audience_claim
        self.issuer = issuer
        self.issuer_claim = issuer_claim
        self.leeway = leeway
        self.admin_scope = admin_scope

        # Build list of verification keys
        self.verification_keys: List[str] = []
        if verification_keys:
            self.verification_keys.extend(verification_keys)

        # Add the keys from the environment variable that were not already provided
        for env_key in verification_keys_from_env(algorithm):
            if env_key not in self.verification_keys:
                self.verification_keys.append(env_key)

        # JWKS configuration - load keys from JWKS file or environment variable.
        self.jwks_keys: "Dict[str, PyJWK]" = {}

        # Try jwks_file parameter first
        if jwks_file:
            self._load_jwks_file(jwks_file)
        else:
            # Try JWT_JWKS_FILE env var (path to file)
            jwks_file_env = getenv("JWT_JWKS_FILE", "")
            if jwks_file_env:
                self._load_jwks_file(jwks_file_env)

        # Validate that at least one key source is provided if validate=True
        if self.validate and not self.verification_keys and not self.jwks_keys:
            raise ValueError(
                "At least one JWT verification key or JWKS file is required when validate=True. "
                "Set via verification_keys parameter, JWT_VERIFICATION_KEY environment variable, "
                "jwks_file parameter or JWT_JWKS_FILE environment variable."
            )

    def _load_jwks_file(self, file_path: str) -> None:
        """
        Load keys from a static JWKS file.

        Args:
            file_path: Path to the JWKS JSON file
        """
        try:
            with open(file_path) as f:
                jwks_data = json.load(f)
            self._parse_jwks_data(jwks_data)
            log_debug(f"Loaded {len(self.jwks_keys)} key(s) from JWKS file: {file_path}")
        except FileNotFoundError:
            raise ValueError(f"JWKS file not found: {file_path}")
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in JWKS file {file_path}: {e}")

    def _parse_jwks_data(self, jwks_data: Dict[str, Any]) -> None:
        """
        Parse JWKS data and populate self.jwks_keys.

        Args:
            jwks_data: Parsed JWKS dictionary with "keys" array
        """
        from jwt import PyJWK

        keys = jwks_data.get("keys", [])
        if not keys:
            log_warning("JWKS contains no keys")
            return

        for key_data in keys:
            try:
                kid = key_data.get("kid")
                jwk = PyJWK.from_dict(key_data)
                if kid:
                    self.jwks_keys[kid] = jwk
                else:
                    # If no kid, use a default key (for single-key JWKS)
                    self.jwks_keys["_default"] = jwk
            except Exception as e:
                log_warning(f"Failed to parse JWKS key: {str(e)}")

    def validate_token(
        self, token: str, expected_audience: Optional[Union[str, Iterable[str]]] = None
    ) -> Dict[str, Any]:
        """
        Validate JWT token and extract claims.

        Args:
            token: The JWT token to validate
            expected_audience: The expected audience to verify (optional)

        Returns:
            Dictionary of claims if valid

        Raises:
            jwt.InvalidAudienceError: If audience claim doesn't match expected
            jwt.ExpiredSignatureError: If token has expired
            jwt.InvalidTokenError: If token is invalid
        """
        import jwt

        decode_options: Dict[str, Any] = {}
        decode_kwargs: Dict[str, Any] = {
            "algorithms": [self.algorithm],
            "leeway": self.leeway,
        }

        # Configure audience verification
        # We'll decode without audience verification and if we need to verify the audience,
        # we'll manually verify the audience to provide better error messages
        decode_options["verify_aud"] = False

        # If validation is disabled, decode without signature verification
        if not self.validate:
            decode_options["verify_signature"] = False
            decode_kwargs["options"] = decode_options
            unverified = jwt.decode(token, **decode_kwargs)
            _refuse_mcp_sign_in_assertion(unverified)
            return unverified

        if decode_options:
            decode_kwargs["options"] = decode_options

        last_exception: Optional[Exception] = None
        payload: Optional[Dict[str, Any]] = None

        # Try JWKS keys first if configured
        if self.jwks_keys:
            try:
                # Get the kid from the token header to find the right key
                unverified_header = jwt.get_unverified_header(token)
                kid = unverified_header.get("kid")

                jwk = None
                if kid and kid in self.jwks_keys:
                    jwk = self.jwks_keys[kid]
                elif "_default" in self.jwks_keys:
                    # Fall back to default key if no kid match
                    jwk = self.jwks_keys["_default"]

                if jwk:
                    payload = jwt.decode(token, jwk.key, **decode_kwargs)
            except jwt.ExpiredSignatureError:
                raise
            except jwt.InvalidTokenError as e:
                if not self.verification_keys:
                    raise
                last_exception = e

        # Try each static verification key until one succeeds
        if payload is None:
            for key in self.verification_keys:
                try:
                    payload = jwt.decode(token, key, **decode_kwargs)
                    break
                except jwt.ExpiredSignatureError:
                    raise
                except jwt.InvalidTokenError as e:
                    last_exception = e
                    continue

        if payload is None:
            if last_exception:
                raise last_exception
            raise jwt.InvalidTokenError("No verification keys configured")

        _refuse_mcp_sign_in_assertion(payload)

        # Manually verify audience if expected_audience was provided
        if expected_audience:
            token_audience = payload.get(self.audience_claim)
            if token_audience is None:
                raise jwt.InvalidTokenError(
                    f'Token is missing the "{self.audience_claim}" claim. '
                    f"Audience verification requires this claim to be present in the token."
                )

            # Normalize expected_audience to a list
            if isinstance(expected_audience, str):
                expected_audiences = [expected_audience]
            elif isinstance(expected_audience, Iterable):
                expected_audiences = list(expected_audience)
            else:
                expected_audiences = []

            # Normalize token_audience to a list
            if isinstance(token_audience, str):
                token_audiences = [token_audience]
            elif isinstance(token_audience, list):
                token_audiences = token_audience
            else:
                token_audiences = [token_audience] if token_audience else []

            # Check if any token audience matches any expected audience
            if not any(aud in expected_audiences for aud in token_audiences):
                raise jwt.InvalidAudienceError(
                    f"Invalid audience. Expected one of: {expected_audiences}, got: {token_audiences}"
                )

        # Verify the issuer when one is pinned. Signature validity alone does not say
        # WHO minted the token: a deployment that trusts several keys (multi-IdP, or a
        # JWKS with more than one signer) will happily verify a token from any of them,
        # so a caller who can obtain a token from a second trusted issuer could otherwise
        # present it here. Pinning makes that a hard rejection.
        if self.issuer:
            token_issuer = payload.get(self.issuer_claim)
            if token_issuer is None:
                raise jwt.InvalidTokenError(
                    f'Token is missing the "{self.issuer_claim}" claim. '
                    f"Issuer verification requires this claim to be present in the token."
                )
            if token_issuer != self.issuer:
                raise jwt.InvalidIssuerError(f"Invalid issuer. Expected: {self.issuer}, got: {token_issuer}")

        return payload

    def extract_claims(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract standard claims from a JWT payload.

        Args:
            payload: The decoded JWT payload

        Returns:
            Dictionary with user_id, session_id, scopes, and audience. ``scopes``
            already has every grant named in the token's denies claim removed.
        """
        scopes = payload.get(self.scopes_claim, [])
        if isinstance(scopes, str):
            scopes = [scopes]
        elif not isinstance(scopes, list):
            scopes = []
        scopes = apply_scope_denies(scopes, payload.get(DENIES_CLAIM), self.admin_scope)

        return {
            "user_id": payload.get(self.user_id_claim),
            "session_id": payload.get(self.session_id_claim),
            "scopes": scopes,
            "audience": payload.get(self.audience_claim),
        }


def jwt_kwargs_have_key_source(kwargs: Dict[str, Any]) -> bool:
    """Whether ``add_middleware`` kwargs carry a JWT key source (or disable validation).

    AgentOS installs this same middleware class as the general auth layer for
    security-key / service-account-only deployments, constructed without any JWT
    source. Callers that scan ``app.user_middleware`` (``/info`` auth-mode detection,
    WebSocket config resolution) must use this predicate to tell a JWT-validating
    instance from the plain auth layer, so the two checks cannot drift.
    """
    return bool(kwargs.get("verification_keys") or kwargs.get("jwks_file") or kwargs.get("validate") is False)


def jwt_kwargs_enable_authorization(kwargs: Dict[str, Any]) -> bool:
    """Whether ``add_middleware`` kwargs turn on RBAC: the rule AuthMiddleware.__init__ applies.

    That is ``authorization=True``, or ``scope_mappings`` with ``authorization`` unset.
    """
    authorization = kwargs.get("authorization")
    return bool(authorization or (authorization is None and kwargs.get("scope_mappings") is not None))


def build_jwt_middleware_kwargs(
    authorization_config: Optional[Any],
    *,
    authorization: bool,
    service_account_verifier: Optional[Any] = None,
    excluded_route_paths: Optional[List[str]] = None,
    issuer: Optional[str] = None,
) -> Dict[str, Any]:
    """JWTMiddleware kwargs derived from an ``AuthorizationConfig``, in one place.

    ``issuer`` is passed by the caller (it lives on the ``Authorization`` object, not on the
    released config), so both surfaces pin the same one.

    Both the REST app wiring (``agno.os.app``) and the mounted MCP app
    (``agno.os.mcp.get_mcp_server``) construct their middleware from this builder, so
    the two surfaces cannot drift: a token accepted on one is accepted with identical
    constraints (audience, admin scope, user isolation) on the other.

    Optional flags are only included when set, so the middleware's own defaults keep
    applying to manual ``app.add_middleware(JWTMiddleware, ...)`` setups.
    """
    algorithm = "RS256"
    verification_keys = None
    jwks_file = None
    verify_audience = False
    audience = None
    admin_scope: Optional[str] = None
    user_isolation = False

    if authorization_config:
        algorithm = authorization_config.algorithm or "RS256"
        verification_keys = authorization_config.verification_keys
        jwks_file = authorization_config.jwks_file
        verify_audience = authorization_config.verify_audience or False
        audience = authorization_config.audience
        admin_scope = authorization_config.admin_scope
        user_isolation = authorization_config.user_isolation

    kwargs: Dict[str, Any] = {
        "verification_keys": verification_keys,
        "jwks_file": jwks_file,
        "algorithm": algorithm,
        "authorization": authorization,
        "verify_audience": verify_audience,
        "excluded_route_paths": excluded_route_paths,
    }
    if audience:
        kwargs["audience"] = audience
    if issuer:
        kwargs["issuer"] = issuer
    if admin_scope:
        kwargs["admin_scope"] = admin_scope
    if user_isolation:
        kwargs["user_isolation"] = True
    if service_account_verifier is not None:
        kwargs["service_account_verifier"] = service_account_verifier
    return kwargs


class AuthMiddleware(BaseHTTPMiddleware):
    """
    The AgentOS authentication middleware: JWTs, service-account tokens (agno_pat_...),
    the internal service token, and the OS security key -- with optional RBAC
    (Role-Based Access Control) for JWTs.

    AgentOS installs one instance of this middleware on the parent app in every
    authenticated deployment mode; it covers the REST routes, the mounted /mcp app,
    and anything else served by the app. ``JWTMiddleware`` is an alias kept for the
    manual ``app.add_middleware(JWTMiddleware, ...)`` setup path.

    This middleware:
    1. Extracts JWT token from Authorization header or cookies
    2. Decodes and validates the token
    3. Validates the `aud` (audience) claim matches the AgentOS ID (if configured)
    4. Stores JWT claims (user_id, session_id, scopes) in request.state
    5. Optionally checks if the request path requires specific scopes (if scope_mappings provided)
    6. Validates that the authenticated user has the required scopes
    7. Returns 401 for invalid tokens, 403 for insufficient scopes
    8. Returns 404 for a path that holds a control character

    RBAC is opt-in: Only enabled when authorization=True or scope_mappings are provided.
    Without authorization enabled, the middleware only extracts and validates JWT tokens —
    endpoints return 200 regardless of scopes. Pass `authorization=True` (or set it via
    AgentOS(authorization=True)) to enforce the default scope map.

    Audience Verification:
    - The `aud` claim in JWT tokens should contain the AgentOS ID
    - This is verified against the AgentOS instance ID from app.state.agent_os_id
    - Tokens with mismatched audience will be rejected with 401

    Scope Format (simplified):
    - Global resource scopes: `resource:action` (e.g., "agents:read")
    - Per-resource scopes: `resource:<resource-id>:action` (e.g., "agents:web-agent:run")
    - Wildcards: `resource:*:action` (e.g., "agents:*:run")
    - Admin scope: `admin` (grants all permissions)

    Token Sources:
    - "header": Extract from Authorization header (default)
    - "cookie": Extract from HTTP cookie
    - "both": Try header first, then cookie as fallback

    Example:
        from agno.os.middleware import JWTMiddleware
        from agno.os.scopes import AgentOSScope

        # Single verification key
        app.add_middleware(
            JWTMiddleware,
            verification_keys=["your-public-key"],
            authorization=True,
            verify_audience=True,  # Verify aud claim matches AgentOS ID
            scope_mappings={
                # Override default scope for this endpoint
                "GET /agents": ["agents:read"],
                # Add new endpoint mapping
                "POST /custom/endpoint": ["agents:run"],
                # Allow access without scopes
                "GET /public/stats": [],
            }
        )

        # Multiple verification keys (accept tokens from multiple issuers)
        app.add_middleware(
            JWTMiddleware,
            verification_keys=[
                "public-key-from-issuer-1",
                "public-key-from-issuer-2",
            ],
            authorization=True,
        )

        # Using a static JWKS file
        app.add_middleware(
            JWTMiddleware,
            jwks_file="/path/to/jwks.json",
            authorization=True,
        )

        # No validation (extract claims only, useful for development)
        app.add_middleware(
            JWTMiddleware,
            validate=False,  # No verification key needed
        )
    """

    def __init__(
        self,
        app,
        verification_keys: Optional[List[str]] = None,
        jwks_file: Optional[str] = None,
        algorithm: str = "RS256",
        validate: bool = True,
        authorization: Optional[bool] = None,
        token_source: TokenSource = TokenSource.HEADER,
        token_header_key: str = "Authorization",
        cookie_name: str = "access_token",
        scopes_claim: str = "scopes",
        user_id_claim: str = "sub",
        session_id_claim: str = "session_id",
        audience_claim: str = "aud",
        audience: Optional[Union[str, Iterable[str]]] = None,
        verify_audience: bool = False,
        issuer: Optional[str] = None,
        dependencies_claims: Optional[List[str]] = None,
        session_state_claims: Optional[List[str]] = None,
        scope_mappings: Optional[Dict[str, List[str]]] = None,
        excluded_route_paths: Optional[List[str]] = None,
        admin_scope: Optional[str] = None,
        user_isolation: bool = False,
        service_account_verifier: Optional["ServiceAccountVerifier"] = None,
        security_key: Optional[str] = None,
        cors_origin_policy: Optional[OriginPolicy] = None,
    ):
        """
        Initialize the JWT middleware.

        Args:
            app: The FastAPI app instance
            cors_origin_policy: Optional shared AgentOS browser policy for authentication errors.
            verification_keys: List of keys for verifying JWT signatures.
                              For asymmetric algorithms (RS256, ES256), these should be public keys.
                              For symmetric algorithms (HS256), these are shared secrets.
                              Each key will be tried in order until one successfully validates the token.
                              Useful when accepting tokens signed by different private keys.
                              If not provided, will use the JWT_VERIFICATION_KEY env var, which may
                              hold several comma-separated keys for an asymmetric algorithm.
            jwks_file: Path to a static JWKS (JSON Web Key Set) file containing public keys.
                      The file should contain a JSON object with a "keys" array.
                      Keys are looked up by the "kid" (key ID) claim in the JWT header.
                      If not provided, will check JWT_JWKS_FILE env var for a file path,
                      or JWT_JWKS env var for inline JWKS JSON content.
            algorithm: JWT algorithm (default: RS256). Common options: RS256 (asymmetric), HS256 (symmetric).
            validate: Whether to validate the JWT signature (default: True). If False, tokens are decoded
                     without signature verification and no verification key is required. Useful when
                     JWT verification is handled upstream (API Gateway, etc.).
            authorization: Whether to add authorization checks to the request (i.e. validation of scopes)
            token_source: Where to extract JWT token from (header, cookie, or both)
            token_header_key: Header key for Authorization (default: "Authorization")
            cookie_name: Cookie name for JWT token (default: "access_token")
            scopes_claim: JWT claim name for scopes (default: "scopes")
            user_id_claim: JWT claim name for user ID (default: "sub")
            session_id_claim: JWT claim name for session ID (default: "session_id")
            audience_claim: JWT claim name for audience/OS ID (default: "aud")
            audience: Optional expected audience claim to validate against the token's audience claim (default: AgentOS ID)
            verify_audience: Whether to verify the token's audience claim matches the expected audience claim (default: False)
            dependencies_claims: A list of claims to extract from the JWT token for dependencies
            session_state_claims: A list of claims to extract from the JWT token for session state
            scope_mappings: Optional dictionary mapping route patterns to required scopes.
                           If None, RBAC is disabled and only JWT extraction/validation happens.
                           If provided, mappings are ADDITIVE to default scope mappings (overrides on conflict).
                           Use empty list [] to explicitly allow access without scopes for a route.
                           Format: {"POST /agents/*/runs": ["agents:run"], "GET /public": []}
            excluded_route_paths: List of route paths to exclude from JWT/RBAC checks
            admin_scope: The scope that grants admin access (default: "agent_os:admin")
            service_account_verifier: Verifier for service account tokens (agno_pat_...).
                When set (or available on app.state.service_account_verifier), bearer
                tokens with the agno_pat_ prefix authenticate as service accounts
                instead of JWTs: user_id is the account principal (sa:<name>) and
                scopes are the account's stored scopes. Service account scopes are
                first-party ACL data, so they are enforced against the scope mappings
                even when authorization is disabled. Service account requests carry no
                request.state.claims/token - factory trusted-claims consumers must
                treat those as optional.
            user_isolation: Opt in to per-user data isolation (default False).
                When True, route handlers wrap the DB in a per-request scoped
                adapter and enforce session/run ownership on non-admin callers.
                When False (the default) JWT and RBAC still apply but
                ownership/scoping gates stay dormant — preserves backwards
                compatibility with deployments that handle isolation in their
                own application layer.

        Note:
            - At least one verification key or JWKS file must be provided if validate=True
            - If validate=False, no verification key is needed (claims are extracted without verification)
            - JWKS keys are tried first (by kid), then static verification_keys as fallback
            - CORS allowed origins are read from app.state.cors_allowed_origins (set by AgentOS).
              This allows error responses to include proper CORS headers.
        """
        super().__init__(app)

        all_verification_keys = list(verification_keys) if verification_keys else []

        # JWT is optional: AgentOS installs this middleware as the single auth layer
        # in every authenticated mode, so security-key / service-account-only
        # deployments construct it with no JWT source at all. The validator is only
        # built (and only required) when a JWT source is configured.
        self._jwt_configured = bool(
            all_verification_keys
            or jwks_file
            or not validate
            or getenv("JWT_VERIFICATION_KEY")
            or getenv("JWT_JWKS_FILE")
        )
        self.validator: Optional[JWTValidator] = (
            JWTValidator(
                verification_keys=all_verification_keys if all_verification_keys else None,
                jwks_file=jwks_file,
                algorithm=algorithm,
                validate=validate,
                scopes_claim=scopes_claim,
                user_id_claim=user_id_claim,
                session_id_claim=session_id_claim,
                audience_claim=audience_claim,
                issuer=issuer,
                admin_scope=admin_scope,
            )
            if self._jwt_configured
            else None
        )

        # Store config for easy access
        self.validate = validate
        self.cors_origin_policy = cors_origin_policy
        self.algorithm = algorithm
        self.token_source = token_source
        self.token_header_key = token_header_key
        self.cookie_name = cookie_name
        self.scopes_claim = scopes_claim
        self.user_id_claim = user_id_claim
        self.session_id_claim = session_id_claim
        self.audience_claim = audience_claim
        self.verify_audience = verify_audience
        self.issuer = issuer
        self.dependencies_claims: List[str] = dependencies_claims or []
        self.session_state_claims: List[str] = session_state_claims or []

        self.audience = audience

        # RBAC configuration (opt-in via scope_mappings)
        self.authorization = authorization

        # If scope_mappings are provided, enable authorization
        if scope_mappings is not None and self.authorization is None:
            self.authorization = True

        self._set_scope_mappings(scope_mappings)

        self.service_account_verifier = service_account_verifier
        # Static credential for non-JWT deployments (OS_SECURITY_KEY). Only consulted
        # when no JWT source is configured -- JWT takes precedence, matching
        # get_effective_auth_mode.
        self.security_key = security_key

        # An auth middleware with no credential source authenticates nothing and
        # silently authorizes everyone -- almost always a misconfiguration (a typo'd
        # key path, a forgotten security key). Fail loudly. Internal AgentOS wiring
        # only installs this middleware once a credential exists, so this guards the
        # manual app.add_middleware(JWTMiddleware, ...) path.
        if not self._jwt_configured and not self.security_key and self.service_account_verifier is None:
            raise ValueError(
                "AuthMiddleware requires at least one credential source: a JWT verification key or "
                "JWKS file (verification_keys / jwks_file / JWT_VERIFICATION_KEY / JWT_JWKS_FILE), "
                "validate=False, a security_key, or a service_account_verifier."
            )

        # authorization=True means "enforce RBAC on JWTs", which is impossible without a way
        # to verify a JWT. Switched on with no JWT source, every JWT and every anonymous
        # request falls through unauthenticated (dispatch has no key to check), silently
        # serving an OPEN instance under a config that explicitly asked for enforcement. A
        # service_account_verifier does NOT satisfy this: PAT scopes are enforced
        # independently of this flag. Fail closed. (For service-account-only enforcement,
        # use a db without authorization=True.)
        if self.authorization and not self._jwt_configured:
            raise ValueError(
                "authorization=True requires a JWT verification source (verification_keys, jwks_file, "
                "JWT_VERIFICATION_KEY, or JWT_JWKS_FILE; or validate=False for unverified dev mode). "
                "Without one, JWT and anonymous requests are not authenticated and RBAC is not enforced."
            )

        self.excluded_route_paths = (
            excluded_route_paths if excluded_route_paths is not None else self._get_default_excluded_routes()
        )
        self.admin_scope = admin_scope or AgentOSScope.ADMIN.value
        self.user_isolation = user_isolation

    @staticmethod
    def _route_scope_mappings(scope_mappings: Optional[Dict[str, List[str]]]) -> Dict[str, List[str]]:
        """Merge standalone middleware overrides with the default route scopes."""
        mappings = get_default_scope_mappings()
        if scope_mappings is not None:
            # A mapping written for a route's old path overrides the default for its current path.
            mappings = without_renamed_defaults(mappings, scope_mappings)
            mappings.update(scope_mappings)
        return mappings

    def _set_scope_mappings(self, scope_mappings: Optional[Dict[str, List[str]]]) -> None:
        mappings = self._route_scope_mappings(scope_mappings)
        self.scope_mappings = mappings if self.authorization else (scope_mappings or {})
        # Service-account ACLs apply even when JWT authorization is disabled.
        self.service_account_scope_mappings = mappings

    def _get_default_excluded_routes(self) -> List[str]:
        """Get default routes that should be excluded from RBAC checks."""
        return [
            "/",
            "/health",
            "/info",
            "/docs",
            "/redoc",
            "/openapi.json",
            "/docs/oauth2-redirect",
        ]

    def _extract_resource_id_from_path(self, path: str, resource_type: str) -> Optional[str]:
        """
        Extract resource ID from a path.

        Args:
            path: The request path
            resource_type: Type of resource ("agents", "teams", "workflows")

        Returns:
            The resource ID if found, None otherwise

        Examples:
            >>> _extract_resource_id_from_path("/agents/my-agent/runs", "agents")
            "my-agent"
        """
        # Pattern: /{resource_type}/{resource_id}/...
        pattern = f"^/{resource_type}/([^/]+)"
        match = re.search(pattern, path)
        if match:
            return match.group(1)
        return None

    def _is_route_excluded(self, path: str) -> bool:
        """Check if a route path matches any of the excluded patterns."""
        if not self.excluded_route_paths:
            return False

        for excluded_path in self.excluded_route_paths:
            # Support both exact matches and wildcard patterns
            if fnmatch.fnmatch(path, excluded_path):
                return True
            # Also check without trailing slash
            if fnmatch.fnmatch(path.rstrip("/"), excluded_path):
                return True

        return False

    def _get_required_scopes(self, method: str, path: str) -> List[str]:
        """
        Get required scopes for a given method and path.

        Args:
            method: HTTP method (GET, POST, etc.)
            path: Request path

        Returns:
            List of required scopes. Empty list [] means no scopes required (allow access).
            Routes not in scope_mappings also return [], allowing access.
        """
        return get_required_scopes_for_route(self.scope_mappings, method, path)

    @staticmethod
    def _provider_error_check(required_scopes: List[str], error: Exception) -> "RouteScopeCheck":
        """A provider that raised (an FGA outage, an unreachable role database) is a denial.

        Fail closed rather than open, and keep the decision on the trail. Before this the
        exception escaped into the token-decode handler, which answered 401 "Error decoding
        token: <backend message>" -- the wrong status, the backend's error text in the body,
        and no decision row, so an outage was invisible to the audit. The message is logged
        here, server side only."""
        log_warning(f"authorization provider raised during route authorization; denying: {error}")
        return RouteScopeCheck(allowed=False, required_scopes=required_scopes, reason="provider_error")

    def _authorize_route(
        self,
        request: Request,
        scopes: List[str],
        mappings: Dict[str, List[str]],
        method: str,
        path: str,
    ) -> "RouteScopeCheck":
        """Route-level authorization decision, delegated to the configured provider.

        This is the choke point that used to call ``check_route_scopes`` directly. It
        preserves that function's structure exactly — the route→scope lookup, the
        resource-context extraction, and the GET-listing filtered-access escape hatch —
        but routes the two actual *decisions* (allow? and which resource ids for a
        listing?) through the resolved :class:`AuthorizationProvider`.

        With no provider configured the resolver returns
        :class:`ScopeAuthorizationProvider`, whose ``authorize_route`` /
        ``accessible_resource_ids`` are thin wrappers over ``has_required_scopes`` /
        ``get_accessible_resource_ids`` — the very functions ``check_route_scopes``
        called — so the result is byte-identical to v2.7. A managed-role / custom
        provider enforces its own model at the same point instead.
        """
        from agno.os.auth import resolve_authorization_provider
        from agno.os.authz.provider import AuthorizationContext

        required_scopes = get_required_scopes_for_route(mappings, method, path)
        if not required_scopes:
            return RouteScopeCheck(allowed=True, required_scopes=required_scopes)

        resource_type, resource_id = get_resource_context_from_path(path)

        provider = resolve_authorization_provider(request)
        ctx = AuthorizationContext(
            principal_id=getattr(request.state, "user_id", None),
            scopes=scopes,
            claims=getattr(request.state, "claims", None) or {},
            resource_type=resource_type,
            resource_id=resource_id,
            action=_route_action(required_scopes),
            admin_scope=self.admin_scope,
        )
        try:
            allowed = provider.authorize_route(ctx, required_scopes)
        except Exception as e:
            return self._provider_error_check(required_scopes, e)

        accessible_resource_ids: Optional[Set[str]] = None
        first_required = required_scopes[0]
        required_family = first_required.split(":", 1)[0] if ":" in first_required else None
        if not allowed and method == "GET" and not resource_id and resource_type and required_family == resource_type:
            # GET-listing escape hatch, identical to check_route_scopes: a caller
            # without the collection-wide grant is still allowed through, but the
            # endpoint is told which ids to expose (possibly none) so it returns a
            # filtered list instead of a 403. The action comes from the required scope
            # so the provider only surfaces ids the caller is authorised for under it.
            required_action: Optional[str] = None
            if ":" in first_required:
                required_action = first_required.rsplit(":", 1)[1]
            listing_ctx = AuthorizationContext(
                principal_id=ctx.principal_id,
                scopes=scopes,
                claims=ctx.claims,
                resource_type=resource_type,
                resource_id=None,
                action=required_action,
                admin_scope=self.admin_scope,
            )
            try:
                accessible_resource_ids = provider.accessible_resource_ids(listing_ctx)
            except Exception as e:
                return self._provider_error_check(required_scopes, e)
            allowed = True

        return RouteScopeCheck(
            allowed=allowed,
            required_scopes=required_scopes,
            accessible_resource_ids=accessible_resource_ids,
        )

    async def _aauthorize_route(
        self,
        request: Request,
        scopes: List[str],
        mappings: Dict[str, List[str]],
        method: str,
        path: str,
    ) -> "RouteScopeCheck":
        """Async twin of :meth:`_authorize_route`. Awaits the provider's async decision so the
        route gate -- run on the event loop inside the async dispatch -- never blocks it on a
        managed-role/ReBAC DB or network round trip, and works against an async database."""
        from agno.os.auth import resolve_authorization_provider
        from agno.os.authz.provider import AuthorizationContext

        required_scopes = get_required_scopes_for_route(mappings, method, path)
        if not required_scopes:
            return RouteScopeCheck(allowed=True, required_scopes=required_scopes)

        resource_type, resource_id = get_resource_context_from_path(path)

        provider = resolve_authorization_provider(request)
        ctx = AuthorizationContext(
            principal_id=getattr(request.state, "user_id", None),
            scopes=scopes,
            claims=getattr(request.state, "claims", None) or {},
            resource_type=resource_type,
            resource_id=resource_id,
            action=_route_action(required_scopes),
            admin_scope=self.admin_scope,
        )
        try:
            allowed = await provider.aauthorize_route(ctx, required_scopes)
        except Exception as e:
            return self._provider_error_check(required_scopes, e)

        accessible_resource_ids: Optional[Set[str]] = None
        first_required = required_scopes[0]
        required_family = first_required.split(":", 1)[0] if ":" in first_required else None
        if not allowed and method == "GET" and not resource_id and resource_type and required_family == resource_type:
            required_action: Optional[str] = None
            if ":" in first_required:
                required_action = first_required.rsplit(":", 1)[1]
            listing_ctx = AuthorizationContext(
                principal_id=ctx.principal_id,
                scopes=scopes,
                claims=ctx.claims,
                resource_type=resource_type,
                resource_id=None,
                action=required_action,
                admin_scope=self.admin_scope,
            )
            try:
                accessible_resource_ids = await provider.aaccessible_resource_ids(listing_ctx)
            except Exception as e:
                return self._provider_error_check(required_scopes, e)
            allowed = True

        return RouteScopeCheck(
            allowed=allowed,
            required_scopes=required_scopes,
            accessible_resource_ids=accessible_resource_ids,
        )

    def _record_decision(
        self,
        request: Request,
        *,
        allowed: bool,
        method: str,
        path: str,
        principal: Optional[str],
        required_scopes: List[str],
        scopes: List[str],
        reason: Optional[str] = None,
    ) -> None:
        """Record one authorization decision to the audit sink, if one is configured
        on ``app.state.authz_audit`` (seeded from ``Authorization(audit=...)``).

        Captures the principal, route, required scopes, the caller's scopes, and a
        NON-secret token reference (see :meth:`_token_reference`). Never the token
        itself, and never raises into the request path — audit must not turn a served
        request into a 500. No-op when no decision sink is configured, so the default
        (no audit) path is untouched.
        """
        from agno.os.authz.audit import record_decision

        record_decision(
            request,
            allowed=allowed,
            target=f"{method} {path}",
            principal=principal,
            required_scopes=required_scopes,
            scopes=scopes,
            claims=getattr(request.state, "claims", None),
            token=self._extract_token(request),
            reason=reason,
        )

    async def _arecord_decision(
        self,
        request: Request,
        *,
        allowed: bool,
        method: str,
        path: str,
        principal: Optional[str],
        required_scopes: List[str],
        scopes: List[str],
        reason: Optional[str] = None,
    ) -> None:
        """Async twin of :meth:`_record_decision` (awaits the sink off the loop)."""
        from agno.os.authz.audit import arecord_decision

        await arecord_decision(
            request,
            allowed=allowed,
            target=f"{method} {path}",
            principal=principal,
            required_scopes=required_scopes,
            scopes=scopes,
            claims=getattr(request.state, "claims", None),
            token=self._extract_token(request),
            reason=reason,
        )

    @staticmethod
    def _token_reference(token: Optional[str], claims: Optional[dict]) -> Optional[str]:
        """A non-secret reference to the presented token, for the decision trail.

        Prefer the token's ``jti`` (RFC 7519 JWT ID): an opaque identifier the issuer
        already minted, so it correlates to the issuer's own logs and any revocation
        list. When the token has no ``jti``, fall back to a short SHA-256 of the raw
        token so two distinct tokens are still distinguishable — without ever storing
        the credential itself.
        """
        if claims:
            jti = claims.get("jti")
            if jti:
                return str(jti)
        if token:
            import hashlib

            return hashlib.sha256(token.encode()).hexdigest()[:12]
        return None

    def _check_scopes(
        self,
        request: Request,
        method: str,
        path: str,
        scopes: List[str],
        origin: Optional[str],
        cors_allowed_origins: Optional[List[str]],
        scope_mappings: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[JSONResponse]:
        """
        Shared RBAC check used by every credential type (JWTs, the internal service
        token, and service account tokens).

        Sets request.state.required_scopes and, for listing endpoints where the caller
        only holds per-resource scopes, request.state.accessible_resource_ids.

        Returns:
            An error response when access is denied, None when access is allowed.
        """
        mappings = scope_mappings if scope_mappings is not None else self.scope_mappings
        result = self._authorize_route(request, scopes, mappings, method, path)

        request.state.required_scopes = result.required_scopes
        if result.accessible_resource_ids is not None:
            request.state.accessible_resource_ids = result.accessible_resource_ids
            if result.accessible_resource_ids:
                log_debug(f"Caller has specific resource scopes. Accessible IDs: {result.accessible_resource_ids}")
            else:
                log_debug("Caller has no matching resource scopes. Will return empty list.")

        # Decision audit: record the allow/deny with a non-secret token reference, if a
        # sink is configured. Emitted for EVERY authenticated request that reaches this
        # gate (including allow-by-default routes with no required scopes) so the trail
        # is complete. No-op when no decision sink is set, so the default path is untouched.
        self._record_decision(
            request,
            allowed=result.allowed,
            method=method,
            path=path,
            principal=getattr(request.state, "user_id", None),
            required_scopes=result.required_scopes,
            scopes=scopes,
            reason=result.reason or (None if result.required_scopes else "no_scopes_required"),
        )

        if not result.allowed:
            # Explain through the role store only when its engine is the plane that decided; under
            # an authorization_provider= override the roles never took part, so citing them would
            # send an operator to the wrong place.
            role_store = self._deciding_role_store(request)
            held_roles, roles_from_token = self._token_roles(request, role_store)
            subject = getattr(request.state, "user_id", None)
            if held_roles is None and role_store is not None and subject:
                try:
                    held_roles = list(role_store.roles_of(subject))
                except Exception:
                    held_roles = None  # a store read failure must not turn a denial into a 500
            # A directory user with no assignment is evaluated through the role flagged default
            # (decision time only, never written), so that role, not "no role", decided. Ask the
            # engine's own rule: on a split db it never applied the default, and neither do we.
            via_default = False
            if held_roles == [] and role_store is not None and subject:
                try:
                    default_role = role_store._default_role_applied(subject)
                    if default_role:
                        held_roles, via_default = [default_role], True
                except Exception:
                    via_default = False
            explicit_deny: Optional[str] = None
            resource_type, resource_id = get_resource_context_from_path(path)
            # Only when the route names ONE action: with several (a custom mapping), the failed
            # action is unknown and an action-less lookup would surface a deny on any action --
            # naming, say, a write deny for a request that failed on a missing run grant.
            route_action = _route_action(result.required_scopes)
            if (
                role_store is not None
                and resource_type
                and resource_id
                and route_action is not None
                and hasattr(role_store, "_explicit_denials")
            ):
                try:
                    denied = role_store._explicit_denials(
                        resource_type,
                        route_action,
                        subject=subject,
                        roles=held_roles if roles_from_token else None,
                    )
                    if resource_id in denied or "*" in denied:
                        explicit_deny = f"{resource_type}/{resource_id if resource_id in denied else '*'}"
                except Exception:
                    explicit_deny = None
            log_warning(
                self._denial_message(
                    request,
                    method,
                    path,
                    result.required_scopes,
                    scopes,
                    held_roles,
                    roles_from_token,
                    explicit_deny,
                    via_default,
                    token_scopes_ignored=role_store is not None and not role_store.trust_token_scopes,
                )
            )
            return self._create_error_response(
                403,
                "Insufficient permissions",
                origin,
                cors_allowed_origins,
                required_scopes=result.required_scopes,
            )

        if result.required_scopes:
            log_debug(f"Scope check passed for {method} {path}. User scopes: {scopes}")
        else:
            log_debug(f"No scopes required for {method} {path}")
        return None

    @staticmethod
    def _deciding_role_store(request: Request) -> Optional[Any]:
        """The Authorization object on the app, but only when its managed-role engine is the plane
        that decided (``roles_decide``). Under an ``authorization_provider=`` override the object is
        still on ``app.state`` (for provisioning and ``/authz``) yet the override decided alone, so
        a denial explanation must not read roles from it."""
        role_store = getattr(request.app.state, "role_store", None)
        return role_store if role_store is not None and getattr(role_store, "roles_decide", False) else None

    @staticmethod
    def _token_roles(request: Request, role_store: Optional[Any]) -> Tuple[Optional[List[str]], bool]:
        """(roles, True) when the deciding role store reads a ``roles_claim`` and this token carries
        one -- the roles the engine actually decided on for an external-IdP caller -- else
        (None, False) so the caller falls back to the subject's stored assignments."""
        claim = getattr(role_store, "roles_claim", None) if role_store is not None else None
        if not claim:
            return None, False
        from agno.os.authz.engine import normalize_roles_claim

        roles = normalize_roles_claim(getattr(request.state, "claims", None) or {}, claim)
        return (list(roles), True) if roles else (None, False)

    @staticmethod
    def _denial_message(
        request: Request,
        method: str,
        path: str,
        required_scopes: List[str],
        scopes: List[str],
        held_roles: Optional[List[str]],
        roles_from_token: bool = False,
        explicit_deny: Optional[str] = None,
        via_default: bool = False,
        token_scopes_ignored: bool = False,
    ) -> str:
        """The log line for a route-gate denial, worded for the plane that actually decided.

        When the caller's token scopes are what the gate compared, "required vs held" is the
        truth. When a role store decides beside the scope plane, both refused, so the line names
        the role the store held as well. Under a managed-roles or ReBAC provider the token's
        scopes were never consulted, so listing them as what the user "has" reads as a
        contradiction (the required scope is right there in the list) and hides the real reason:
        the provider denied the subject.
        ``held_roles`` is what the engine decided on: the roles carried on the token when the
        store reads a ``roles_claim`` and the token has one (``roles_from_token``), else the
        subject's stored assignments; None when no role store is configured. ``explicit_deny``
        is the resource an explicit deny row refused, when the engine reports one: with
        deny-overrides the role may well grant the route's scope, so "does not grant" would send
        an operator to add a grant that already exists. ``via_default`` marks ``held_roles`` as the
        role flagged default, applied at decision time to a directory user with no assignment.
        ``token_scopes_ignored`` is True only when managed roles decided with
        ``trust_token_scopes=False``, the one case where that flag is why the token's scopes did not
        count; under any other provider the flag is not the reason and is not cited.
        """
        from agno.os.auth import _caller_is_service_account, caller_scopes_are_authoritative

        scopes_decide = caller_scopes_are_authoritative(request)
        if scopes_decide:
            line = f"Insufficient scopes for {method} {path}. Required: {required_scopes}, User has: {scopes}"
            # A service account is decided on its own scopes alone. For anyone else, a role store
            # beside the scope plane refused the request too, so the line goes on to say what it held.
            if held_roles is None or _caller_is_service_account(request):
                return line
            line += "."
        else:
            subject = getattr(request.state, "user_id", None)
            line = f"Denied {method} {path} for {subject!r}: the configured authorization provider refused it."
        if held_roles and roles_from_token:
            line += f" The token carries role(s) {held_roles}, which do not authorize {method} {path}."
        elif held_roles and via_default:
            line += (
                f" The subject holds no assigned role; the default role {held_roles} applied and does not "
                f"authorize {method} {path}."
            )
        elif held_roles:
            line += f" The subject holds role(s) {held_roles}, which do not authorize {method} {path}."
        elif held_roles is not None:
            line += " The subject holds no role in the role store."
        if explicit_deny:
            line += f" An explicit deny on '{explicit_deny}' applies (deny overrides any wider allow)."
        if scopes_decide:
            return line
        if scopes and token_scopes_ignored:
            on_token = [sc for sc in scopes if sc in required_scopes] or scopes
            line += (
                " Token scopes are not trusted under this provider (Authorization(trust_token_scopes=False)), "
                f"so {on_token} on the token does not apply."
            )
        return line

    async def _acheck_scopes(
        self,
        request: Request,
        method: str,
        path: str,
        scopes: List[str],
        origin: Optional[str],
        cors_allowed_origins: Optional[List[str]],
        scope_mappings: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[JSONResponse]:
        """Async twin of :meth:`_check_scopes`: same gate, awaiting the provider and the
        decision sink so the always-on route gate does its DB/network I/O off the event loop
        (and works against an async database)."""
        mappings = scope_mappings if scope_mappings is not None else self.scope_mappings
        result = await self._aauthorize_route(request, scopes, mappings, method, path)

        request.state.required_scopes = result.required_scopes
        if result.accessible_resource_ids is not None:
            request.state.accessible_resource_ids = result.accessible_resource_ids
            if result.accessible_resource_ids:
                log_debug(f"Caller has specific resource scopes. Accessible IDs: {result.accessible_resource_ids}")
            else:
                log_debug("Caller has no matching resource scopes. Will return empty list.")

        await self._arecord_decision(
            request,
            allowed=result.allowed,
            method=method,
            path=path,
            principal=getattr(request.state, "user_id", None),
            required_scopes=result.required_scopes,
            scopes=scopes,
            reason=result.reason or (None if result.required_scopes else "no_scopes_required"),
        )

        if not result.allowed:
            # See _check_scopes: explain through the role store only when its engine decided.
            role_store = self._deciding_role_store(request)
            held_roles, roles_from_token = self._token_roles(request, role_store)
            subject = getattr(request.state, "user_id", None)
            if held_roles is None and role_store is not None and subject:
                try:
                    held_roles = list(await role_store.aroles_of(subject))
                except Exception:
                    held_roles = None  # a store read failure must not turn a denial into a 500
            via_default = False
            if held_roles == [] and role_store is not None and subject:
                try:
                    default_role = await role_store._adefault_role_applied(subject)
                    if default_role:
                        held_roles, via_default = [default_role], True
                except Exception:
                    via_default = False
            explicit_deny: Optional[str] = None
            resource_type, resource_id = get_resource_context_from_path(path)
            # Only when the route names ONE action: with several (a custom mapping), the failed
            # action is unknown and an action-less lookup would surface a deny on any action --
            # naming, say, a write deny for a request that failed on a missing run grant.
            route_action = _route_action(result.required_scopes)
            if (
                role_store is not None
                and resource_type
                and resource_id
                and route_action is not None
                and hasattr(role_store, "_aexplicit_denials")
            ):
                try:
                    denied = await role_store._aexplicit_denials(
                        resource_type,
                        route_action,
                        subject=subject,
                        roles=held_roles if roles_from_token else None,
                    )
                    if resource_id in denied or "*" in denied:
                        explicit_deny = f"{resource_type}/{resource_id if resource_id in denied else '*'}"
                except Exception:
                    explicit_deny = None
            log_warning(
                self._denial_message(
                    request,
                    method,
                    path,
                    result.required_scopes,
                    scopes,
                    held_roles,
                    roles_from_token,
                    explicit_deny,
                    via_default,
                    token_scopes_ignored=role_store is not None and not role_store.trust_token_scopes,
                )
            )
            return self._create_error_response(
                403,
                "Insufficient permissions",
                origin,
                cors_allowed_origins,
                required_scopes=result.required_scopes,
            )

        if result.required_scopes:
            log_debug(f"Scope check passed for {method} {path}. User scopes: {scopes}")
        else:
            log_debug(f"No scopes required for {method} {path}")
        return None

    def _extract_token_from_header(self, request: Request) -> Optional[str]:
        """Extract JWT token from Authorization header."""
        authorization = request.headers.get(self.token_header_key, "")
        if not authorization:
            return None

        # Support both "Bearer <token>" and just "<token>"
        if authorization.lower().startswith("bearer "):
            return authorization[7:].strip()
        return authorization.strip()

    def _extract_token_from_cookie(self, request: Request) -> Optional[str]:
        """Extract JWT token from cookie."""
        cookie_value = request.cookies.get(self.cookie_name)
        if cookie_value:
            return cookie_value.strip()
        return None

    def _get_missing_token_error_message(self) -> str:
        """Get appropriate error message for missing token based on token source."""
        if self.token_source == TokenSource.HEADER:
            return "Authorization header missing"
        elif self.token_source == TokenSource.COOKIE:
            return f"JWT cookie '{self.cookie_name}' missing"
        elif self.token_source == TokenSource.BOTH:
            return f"JWT token missing from both Authorization header and '{self.cookie_name}' cookie"
        else:
            return "JWT token missing"

    def _create_error_response(
        self,
        status_code: int,
        detail: str,
        origin: Optional[str] = None,
        cors_allowed_origins: Optional[List[str]] = None,
        required_scopes: Optional[List[str]] = None,
    ) -> JSONResponse:
        """Create an error response with CORS headers."""
        if required_scopes:
            detail = build_insufficient_permissions_detail(required_scopes)
        response = JSONResponse(status_code=status_code, content={"detail": detail})

        # Add CORS headers to the error response
        if origin and self._is_origin_allowed(origin, cors_allowed_origins):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Credentials"] = "true"
            response.headers["Access-Control-Allow-Methods"] = "*"
            response.headers["Access-Control-Allow-Headers"] = "*"
            response.headers["Access-Control-Expose-Headers"] = "*"

        return response

    def _is_origin_allowed(self, origin: str, cors_allowed_origins: Optional[List[str]] = None) -> bool:
        """Check if the origin is in the allowed origins list.

        With no list configured (a hand-mounted middleware on an app that set no
        ``cors_allowed_origins`` state) nothing is reflected: an error response that
        echoed any Origin with ``Allow-Credentials: true`` would let any site read
        the body of an authenticated failure. AgentOS always resolves a list, so
        its error responses keep their CORS headers.
        """
        if self.cors_origin_policy is not None:
            return self.cors_origin_policy.allows(origin)
        if not cors_allowed_origins:
            return False
        return origin in cors_allowed_origins

    async def dispatch(self, request: Request, call_next) -> Response:
        """Process the request: extract JWT, validate, and check RBAC scopes.

        The whole request runs inside an authorization request scope, so the several
        gates that ask the policy store the same question -- the route gate here, the
        per-resource gate in the endpoint's dependency, and a list endpoint's accessible
        and denied id lookups -- resolve it once instead of once each. The scope dies
        with the request, so nothing is cached across requests or replicas.
        """
        from agno.os.authz._request_scope import request_scope

        with request_scope():
            return await self._dispatch(request, call_next)

    async def _dispatch(self, request: Request, call_next) -> Response:
        import jwt

        # Ensure the JWT auth config is accessible on app.state for WebSocket
        # endpoints (which don't flow through this middleware) and any other
        # components that need it outside the middleware chain. This handles
        # both built-in (AgentOS authorization=True) and manual
        # (app.add_middleware(JWTMiddleware, ...)) setup paths.
        #
        # All these values must be cached together: resolve_ws_jwt_config
        # returns early once it sees ``jwt_validator``, so without the
        # companion fields a manual-setup WebSocket connection arriving after
        # the first HTTP request would silently drop verify_audience, the
        # custom admin scope, and the user_isolation flag.
        if self.validator is not None and not getattr(request.app.state, "jwt_validator", None):
            request.app.state.jwt_validator = self.validator
            request.app.state.jwt_verify_audience = self.verify_audience
            request.app.state.jwt_audience = self.audience
            request.app.state.admin_scope = self.admin_scope
            request.app.state.user_isolation_enabled = self.user_isolation

        from starlette._utils import get_route_path

        path = get_route_path(request.scope)
        method = request.method
        # Answer 404 before any credential is read, as no route has a control character in its path.
        if _CONTROL_CHARACTER.search(path):
            return self._create_error_response(404, "Not Found")
        public_policy = getattr(request.app.state, "public_route_policy", None)
        public_path = path
        mixed_public = public_policy is not None and public_policy.authenticated_api
        if mixed_public and len(request.headers.getlist("authorization")) > 1:
            return self._create_error_response(401, "Ambiguous Authorization header")

        # Skip OPTIONS requests (CORS preflight)
        if method == "OPTIONS":
            return await call_next(request)

        # A scheduler request must satisfy its workspace account even on a route excluded
        # from JWT sign-in. The internal credential used by other platform callers is separate.
        scheduler_token = getattr(request.app.state, "scheduler_token", None)
        if scheduler_token:
            scheme, _, bearer = request.headers.get("authorization", "").partition(" ")
            if scheme.lower() == "bearer" and hmac.compare_digest(bearer.encode(), scheduler_token.encode()):
                if len(request.headers.getlist("authorization")) != 1:
                    return self._create_error_response(401, "Ambiguous Authorization header")
                return await self._dispatch_scheduler(request, method, path, call_next)

        # Skip excluded routes
        if self._is_route_excluded(path) and not (
            mixed_public
            and public_policy is not None
            and (
                public_policy.allows_anonymous(method, path)
                or path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect")
            )
            and not public_policy.is_mcp(path)
        ):
            return await call_next(request)

        # A mount shares request state, but the child can have its own PAT database
        # and its route path no longer includes the mount prefix.
        pat_app = getattr(request.state, "_agno_verified_pat_app", None)
        inherited_pat = pat_app is not None and pat_app is not request.app
        if getattr(request.state, _AUTH_COMPLETE_ATTR, False) and not inherited_pat:
            return await call_next(request)

        # Get origin and CORS allowed origins for error responses
        origin = request.headers.get("origin")
        cors_allowed_origins = getattr(request.app.state, "cors_allowed_origins", None)

        # Get agent_os_id from app state for audience verification
        agent_os_id = getattr(request.app.state, "agent_os_id", None)

        # Extract the bearer credential (JWT, service-account PAT, internal token,
        # or the OS security key -- this middleware is the single auth layer).
        token = self._extract_token(request)
        if inherited_pat and not (token and token.startswith(SERVICE_ACCOUNT_TOKEN_PREFIX)):
            return self._create_error_response(401, "Invalid authentication token", origin, cors_allowed_origins)
        if not token:
            if mixed_public and request.headers.getlist("authorization"):
                return self._create_error_response(401, "Invalid authentication token", origin, cors_allowed_origins)
            if mixed_public and public_policy is not None and public_policy.allows_anonymous(method, public_path):
                # This does not mark the caller authenticated or grant scopes. The
                # public middleware must still validate the selected route and body.
                return await call_next(request)
            if not self._jwt_configured and not self.security_key:
                # Open instance with only a service-account verifier: PATs are
                # verified when presented, anonymous requests pass (mirrors REST).
                return await call_next(request)
            error_msg = (
                self._get_missing_token_error_message() if self._jwt_configured else "Authorization header required"
            )
            return self._create_error_response(401, error_msg, origin, cors_allowed_origins)

        # Service account tokens (agno_pat_...) are first-party opaque credentials
        # verified against the AgentOS database rather than decoded as JWTs.
        if token.startswith(SERVICE_ACCOUNT_TOKEN_PREFIX):
            return await self._dispatch_service_account(
                request, token, method, path, origin, cors_allowed_origins, call_next
            )

        # Check for internal service token (used by scheduler executor)
        internal_token = getattr(request.app.state, "internal_service_token", None)
        if internal_token and hmac.compare_digest(token, internal_token):
            request.state.authenticated = True
            setattr(request.state, _AUTH_COMPLETE_ATTR, True)
            request.state.user_id = INTERNAL_SCHEDULER_USER_ID
            request.state.session_id = None
            internal_scopes = internal_http_scopes(method, path)
            request.state.scopes = internal_scopes
            # Trusted internal caller: mark AFTER the constant-time hmac match above so the
            # provider-backed per-resource gate (check_resource_access) short-circuits — the
            # scheduler principal has no role/subject in a managed store. The route gate below
            # still enforces INTERNAL_SERVICE_SCOPES. Unforgeable: request.state is server-only,
            # no client input maps onto this attribute.
            request.state.is_internal_service = True
            request.state.authorization_enabled = self.authorization or False
            request.state.admin_scope = self.admin_scope
            request.state.user_isolation_enabled = self.user_isolation

            # Enforce RBAC for internal token (do not skip scope checks). Deliberately
            # the strict check, not _check_scopes: the GET-listing fallback would turn
            # an insufficient-scope 403 into a silent empty listing, masking scope
            # misconfiguration for a credential that has no per-resource scopes.
            if self.authorization:
                required_scopes = self._get_required_scopes(method, path)
                if required_scopes and not has_required_scopes(
                    internal_scopes,
                    required_scopes,
                    admin_scope=self.admin_scope,
                ):
                    log_warning(
                        f"Internal service token denied for {method} {path}. "
                        f"Required: {required_scopes}, Token has: {internal_scopes}"
                    )
                    return self._create_error_response(
                        403,
                        "Insufficient permissions",
                        origin,
                        cors_allowed_origins,
                        required_scopes=required_scopes,
                    )

            owner_denial = await self._deny_for_schedule_owner(request, method, path, origin, cors_allowed_origins)
            if owner_denial is not None:
                return owner_denial

            return await call_next(request)

        # No JWT source configured: security-key mode (static comparison, mirroring
        # the REST dependency's detail strings) or open mode (nothing to check).
        if not self._jwt_configured:
            if not self.security_key:
                return await call_next(request)
            if hmac.compare_digest(token, self.security_key):
                request.state.authenticated = True
                # The key is the OS's unscoped root: no subject, no scopes. Gates that need an
                # administrator (the /users directory API) read this rather than inferring root
                # from the absence of claims.
                request.state.security_key_verified = True
                setattr(request.state, _AUTH_COMPLETE_ATTR, True)
                return await call_next(request)
            return self._create_error_response(401, "Invalid authentication token", origin, cors_allowed_origins)

        try:
            # Validate token and extract claims (with audience verification if configured)
            expected_audience = resolve_expected_audience(
                verify_audience=self.verify_audience, audience=self.audience, os_id=agent_os_id
            )
            payload: Dict[str, Any] = self.validator.validate_token(token, expected_audience)  # type: ignore

            # Extract standard claims and store in request.state
            user_id = payload.get(self.user_id_claim)
            session_id = payload.get(self.session_id_claim)
            scopes = payload.get(self.scopes_claim, [])
            audience = payload.get(self.audience_claim)

            # A JWT must not be able to claim a service-account (sa:...) or scheduler
            # (__scheduler__) identity as its subject: nothing downstream re-checks this,
            # so an accepted reserved sub would let the holder impersonate that principal
            # in attribution, session ownership, and audit. Reject, don't silently rewrite.
            if is_reserved_principal(user_id):
                log_warning(f"Rejected JWT claiming a reserved principal via {self.user_id_claim}: {user_id!r}")
                return self._create_error_response(401, "Invalid token subject", origin, cors_allowed_origins)

            # Ensure scopes is a list
            if isinstance(scopes, str):
                scopes = [scopes]
            elif not isinstance(scopes, list):
                scopes = []
            # Remove every grant the token's denies claim names, before anything reads
            # or copies the scopes (route gates, factories, service-account minting).
            scopes = apply_scope_denies(scopes, payload.get(DENIES_CLAIM), self.admin_scope)

            # Store claims in request.state
            request.state.authenticated = True
            request.state.user_id = user_id
            request.state.session_id = session_id
            request.state.scopes = scopes
            # Full decoded JWT for factory ctx.trusted.claims. When the token has denies, its
            # scope claims carry the restricted list too, so nothing reading claims sees
            # the denied grants.
            request.state.claims = restrict_scope_claims(payload, scopes, self.scopes_claim)
            request.state.audience = audience
            request.state.authorization_enabled = self.authorization or False
            # Expose admin scope so downstream helpers (e.g. get_scoped_user_id)
            # honour custom admin scopes configured via JWTMiddleware(admin_scope=...).
            request.state.admin_scope = self.admin_scope
            # Per-user isolation is opt-in. get_scoped_user_id short-circuits
            # to None when this is False, so the DB wrapper and route-level
            # ownership gates stay dormant.
            request.state.user_isolation_enabled = self.user_isolation

            # User directory (no-IdP): optionally auto-provision the subject from
            # token claims, then enforce the disabled flag. This is the revocation
            # kill-switch — a disabled user is denied even with a valid token, on
            # EVERY route (independent of per-route scopes). Identity is still the
            # app's to assert; we only gate it.
            user_store = getattr(getattr(request.app, "state", None), "user_store", None)
            if user_store is not None and user_id:
                try:
                    if getattr(request.app.state, "user_auto_provision", False):
                        # Provisioning already reads the row; read `disabled` off it rather
                        # than issuing a second query for the same row every request. Awaited
                        # so provisioning against an async directory stays off the event loop.
                        provisioned = await aprovision_user_with_default_role(
                            user_store,
                            getattr(request.app.state, "role_store", None),
                            user_id,
                            payload,
                            email_claim=getattr(request.app.state, "user_email_claim", "email"),
                            name_claim=getattr(request.app.state, "user_name_claim", "name"),
                        )
                        disabled = bool(provisioned.get("disabled")) if provisioned is not None else False
                    else:
                        disabled = await user_store.ais_disabled(user_id)
                except Exception as e:  # directory unreachable: honour the configured policy
                    fail_closed = bool(getattr(request.app.state, "user_directory_fail_closed", False))
                    log_warning(
                        f"user directory check failed for {user_id!r}: {e} "
                        f"(failing {'closed' if fail_closed else 'open'})"
                    )
                    if fail_closed:
                        return self._create_error_response(
                            503, "User directory unavailable", origin, cors_allowed_origins
                        )
                    disabled = False
                if disabled:
                    log_warning(f"Disabled user denied: {user_id} for {method} {path}")
                    await self._arecord_decision(
                        request,
                        allowed=False,
                        method=method,
                        path=path,
                        principal=user_id,
                        required_scopes=[],
                        scopes=scopes,
                        reason="user_disabled",
                    )
                    return self._create_error_response(403, "User is disabled", origin, cors_allowed_origins)

            # Extract dependencies claims
            dependencies = {}
            if self.dependencies_claims:
                for claim in self.dependencies_claims:
                    if claim in payload:
                        dependencies[claim] = payload[claim]

            if dependencies:
                log_debug(f"Extracted dependencies: {dependencies}")
                request.state.dependencies = dependencies

            # Extract session state claims
            session_state = {}
            if self.session_state_claims:
                for claim in self.session_state_claims:
                    if claim in payload:
                        session_state[claim] = payload[claim]

            if session_state:
                log_debug(f"Extracted session state: {session_state}")
                request.state.session_state = session_state

            # RBAC scope checking (only if enabled)
            if self.authorization:
                error_response = await self._acheck_scopes(request, method, path, scopes, origin, cors_allowed_origins)
                if error_response is not None:
                    return error_response

            log_debug(f"JWT decoded successfully for user: {user_id}")

            request.state.token = token
            request.state.authenticated = True
            setattr(request.state, _AUTH_COMPLETE_ATTR, True)

            if self.authorization and self.validate:
                request.state._agno_verified_jwt_app = request.app
                if mixed_public:
                    request.state._agno_verified_api_jwt = _VERIFIED_API_JWT

        except jwt.InvalidAudienceError as e:
            log_warning(f"Invalid token audience - expected: {expected_audience}: {str(e)}")
            return self._create_error_response(
                401, "Invalid token audience - token not valid for this AgentOS instance", origin, cors_allowed_origins
            )
        except jwt.ExpiredSignatureError as e:
            if self.validate:
                log_warning(f"Token has expired: {str(e)}")
                return self._create_error_response(401, "Token has expired", origin, cors_allowed_origins)
            request.state.authenticated = False
            request.state.token = token

        except jwt.InvalidTokenError as e:
            if self.validate:
                log_warning(f"Invalid token: {str(e)}")
                return self._create_error_response(401, f"Invalid token: {str(e)}", origin, cors_allowed_origins)
            request.state.authenticated = False
            request.state.token = token
        except Exception as e:
            if self.validate:
                log_warning(f"Error decoding token: {str(e)}")
                return self._create_error_response(401, f"Error decoding token: {str(e)}", origin, cors_allowed_origins)
            request.state.authenticated = False
            request.state.token = token

        # validate=False decode-failure fall-through: a token was present but could not be
        # decoded (this mode skips signature verification, so only a structurally-malformed
        # token lands here). The success path sets the completion marker and runs _check_scopes;
        # its ABSENCE identifies this fall-through. Treat the caller as authenticated-but-empty
        # -- no identity, no claims, no scopes -- identical to a valid token carrying no ``sub``
        # and no scopes, so a malformed token is never more permissive than such a token. When
        # RBAC is on, run the SAME scope gate the success path runs; without it, routes gated
        # only by the middleware's own _check_scopes (memory, knowledge, sessions, metrics, ...)
        # would skip enforcement, while the state below only covers the downstream route/tool
        # gates (runs, MCP). ``user_id`` is pinned to None (matching the no-``sub`` success path)
        # so the user-isolation layer scopes queries by owner rather than reading a stale id.
        if not getattr(request.state, _AUTH_COMPLETE_ATTR, False):
            request.state.authorization_enabled = self.authorization or False
            request.state.scopes = []
            request.state.user_id = None
            request.state.admin_scope = self.admin_scope
            request.state.user_isolation_enabled = self.user_isolation
            if self.authorization:
                error_response = await self._acheck_scopes(request, method, path, [], origin, cors_allowed_origins)
                if error_response is not None:
                    return error_response

        return await call_next(request)

    async def _dispatch_scheduler(self, request, method, path, call_next):
        account = request.app.state.scheduler_account
        required = self._get_required_scopes(method, path)
        resource_type, resource_id = get_resource_context_from_path(path)
        try:
            required = scheduler_http_scopes(request.app, method, path, required)
            if not required:
                raise PermissionError("Endpoint is outside the scheduler's HTTP permissions")
            await account._require_dispatch(
                request.app.state.scheduler_account_db,
                request.app.state.role_store.provider,
                required,
                resource_type,
                resource_id,
            )
        except Exception as exc:
            unavailable = not isinstance(exc, PermissionError)
            if unavailable:
                log_warning(f"Scheduler authorization unavailable: {exc}")
            await self._arecord_decision(
                request,
                allowed=False,
                method=method,
                path=path,
                principal=f"sa:{account.name}",
                required_scopes=required,
                scopes=[],
                reason="provider_error" if unavailable else "scheduler_account_denied",
            )
            response = (
                self._create_error_response(503, "Scheduler authorization unavailable")
                if unavailable
                else self._create_error_response(403, str(exc))
            )
            if not unavailable:
                response.headers["X-Agno-Scheduler-Denied"] = "1"
            return response

        await self._arecord_decision(
            request,
            allowed=True,
            method=method,
            path=path,
            principal=f"sa:{account.name}",
            required_scopes=required,
            scopes=[],
            reason="scheduler_account_allowed",
        )

        # Run routes use this sentinel to attribute the work to the forwarded owner.
        # Per-resource checks use the scheduler's live role. Its grants never flow into tools.
        request.state._agno_scheduler_account = account
        request.state.authenticated = True
        setattr(request.state, _AUTH_COMPLETE_ATTR, True)
        request.state.user_id = INTERNAL_SCHEDULER_USER_ID
        request.state.scopes = []
        request.state.is_internal_service = True
        request.state.authorization_enabled = True
        request.state.admin_scope = self.admin_scope
        request.state.user_isolation_enabled = self.user_isolation
        denied = await self._deny_for_schedule_owner(
            request,
            method,
            path,
            request.headers.get("origin"),
            getattr(request.app.state, "cors_allowed_origins", None),
        )
        return denied if denied is not None else await call_next(request)

    async def _deny_for_schedule_owner(
        self,
        request: Request,
        method: str,
        path: str,
        origin: Optional[str],
        cors_allowed_origins: Optional[List[str]],
    ) -> Optional[Response]:
        """Re-decide an OWNED schedule's firing as its owner, every time it fires.

        The executor authenticates with the internal token and forwards the schedule's owner
        in a header; the run is then attributed to that owner. The owner's permission was
        checked when the schedule was created, but nothing re-checked it afterwards, so a
        user who was disabled, or whose grant on the target was revoked, kept running it on
        a timer. Two checks, both on the owner rather than the scheduler principal:

        - the directory off switch, honouring the configured fail-closed policy, and
        - the route decision under a provider that decides from stored grants (managed
          roles, ReBAC). A token-scope plane cannot be re-asked here, since the owner's
          grants live in tokens this OS never sees; there the create-time check stands.
          The same holds for managed roles read from a ``roles_claim``: the owner's role
          is on their IdP token, the executor has no such token, and stored assignments
          are empty for an IdP user, so re-asking would refuse every owned schedule.
          Where token scopes are trusted beside managed roles, an owner who holds a
          stored role is still asked through it when the schedule saved no authority.

        An unowned (system) schedule forwards no owner and is not affected. A denial is
        written to the decision trail and answered 403, so the executor records a failed
        run rather than silently skipping.
        """
        from agno.db.schemas.scheduler import SCHEDULE_OWNER_HEADER
        from agno.os.authz.run_context import _refresh_credential_role, request_authorization
        from agno.run.authorization import AUTHORIZATION_HEADER

        # For a route whose target is not in its path: the owner is asked about the target's own run route too.
        request.state._agno_deny_schedule_owner = partial(
            self._deny_for_schedule_owner, request, origin=origin, cors_allowed_origins=cors_allowed_origins
        )
        authority = None
        # A persisted caller snapshot limits the target as well as its nested
        # tools. The executor's transport credential is not the caller's grant.
        if request.headers.get(AUTHORIZATION_HEADER):
            try:
                authority = request_authorization(request)
                if authority is not None and authority.context._credential_id:
                    if not await _refresh_credential_role(request.app, authority.context):
                        raise PermissionError("Service account credential is no longer valid")
                    request.state._agno_schedule_authority = authority
                resource_type, resource_id = get_resource_context_from_path(path)
                required = self._get_required_scopes(method, path)
                if authority is not None and required:
                    ctx = replace(
                        authority.context,
                        resource_type=resource_type,
                        resource_id=resource_id,
                        action=_route_action(required),
                    )
                    if not await authority.aauthorizes_route(ctx, required):
                        raise PermissionError("Scheduled target is not permitted")
            except Exception:
                return self._create_error_response(
                    403, "Insufficient permissions for scheduled target", origin, cors_allowed_origins
                )
        elif self.authorization and is_built_in(*get_resource_context_from_path(path)):
            # No saved authority, so nobody can be shown to hold the built-in's own scope
            await self._arecord_decision(
                request,
                allowed=False,
                method=method,
                path=path,
                principal=unquote(request.headers.get(SCHEDULE_OWNER_HEADER) or "") or None,
                required_scopes=self._get_required_scopes(method, path),
                scopes=[],
                reason="scheduled_built_in_without_authority",
            )
            return self._create_error_response(
                403, "Insufficient permissions for scheduled target", origin, cors_allowed_origins
            )

        raw = request.headers.get(SCHEDULE_OWNER_HEADER)
        if raw is None:
            return None
        owner = unquote(raw)
        if not owner.strip() or owner == INTERNAL_SCHEDULER_USER_ID:
            return None  # refused downstream as an unusable identity (get_scoped_user_id)

        from agno.company.execution import _task_transport

        company_transport = _task_transport.get() == (method, path, owner)

        user_store = getattr(getattr(request.app, "state", None), "user_store", None)
        # An authorized collaborator can still stop an offboarded owner's work.
        # New work must obey the directory off switch and its failure policy.
        if user_store is not None and not (company_transport and path.endswith("/cancel")):
            try:
                disabled = bool(await user_store.ais_disabled(owner))
            except Exception as e:
                fail_closed = bool(getattr(request.app.state, "user_directory_fail_closed", False))
                log_warning(
                    f"user directory check failed for schedule owner {owner!r}: {e} "
                    f"(failing {'closed' if fail_closed else 'open'})"
                )
                if fail_closed:
                    return self._create_error_response(503, "User directory unavailable", origin, cors_allowed_origins)
                disabled = False
            if disabled:
                log_warning(f"Schedule owner is disabled; run refused: {owner} for {method} {path}")
                await self._arecord_decision(
                    request,
                    allowed=False,
                    method=method,
                    path=path,
                    principal=owner,
                    required_scopes=[],
                    scopes=[],
                    reason="schedule_owner_disabled",
                )
                return self._create_error_response(403, "Schedule owner is disabled", origin, cors_allowed_origins)

        # Company authorizes the actor, not the session owner's executor grants.
        # This exact in-process handoff cannot be supplied by a network header.
        if company_transport:
            return None
        if request.headers.get(AUTHORIZATION_HEADER):
            # The registered account role already authorized this exact route above. It is a
            # workspace machine identity, not a person with a second directory role assignment.
            if (
                authority is not None
                and (getattr(authority, "service_account_name", None) or authority.context._credential_id)
                and authority.context.principal_id == owner
            ):
                return None

        if not self.authorization:
            return None
        from agno.os.auth import resolve_authorization_provider, token_scopes_are_authoritative
        from agno.os.authz.provider import AuthorizationContext

        # Roles read from a token claim are grants this OS never stores; the executor's
        # request carries no such claim, so a stored-assignment decision for the owner
        # would be a false denial. The create-time check stands, as for token scopes.
        if getattr(getattr(request.app.state, "role_store", None), "roles_claim", None):
            return None
        # With token scopes trusted, the owner may hold the target through a token this OS never
        # sees, so the stored role cannot be asked alone for everyone. A saved authority was
        # asked again above: its stored role as it is now, its token scopes as they were saved.
        # With none saved, an owner who holds a stored role must still be allowed by it, and an
        # owner who holds none got in on a token, where the create-time check stands.
        scopes_trusted = token_scopes_are_authoritative(request)
        role_store = self._deciding_role_store(request) if scopes_trusted else None
        if scopes_trusted and (role_store is None or request.headers.get(AUTHORIZATION_HEADER)):
            return None
        required_scopes = self._get_required_scopes(method, path)
        if not required_scopes:
            return None
        resource_type, resource_id = get_resource_context_from_path(path)
        ctx = AuthorizationContext(
            principal_id=owner,
            scopes=[],
            claims={},
            resource_type=resource_type,
            resource_id=resource_id,
            action=_route_action(required_scopes),
            admin_scope=self.admin_scope,
        )
        try:
            if role_store is not None and not await role_store.aroles_of(owner):
                return None
            allowed = await resolve_authorization_provider(request).aauthorize_route(ctx, required_scopes)
            reason = "schedule_owner_denied"
        except Exception as e:
            log_warning(f"authorization provider raised while re-checking schedule owner {owner!r}; denying: {e}")
            allowed, reason = False, "provider_error"
        if allowed:
            return None
        log_warning(f"Schedule owner {owner!r} no longer authorized for {method} {path}; run refused")
        await self._arecord_decision(
            request,
            allowed=False,
            method=method,
            path=path,
            principal=owner,
            required_scopes=required_scopes,
            scopes=[],
            reason=reason,
        )
        return self._create_error_response(
            403, "Schedule owner is not authorized to run this target", origin, cors_allowed_origins
        )

    async def _dispatch_service_account(
        self,
        request: Request,
        token: str,
        method: str,
        path: str,
        origin: Optional[str],
        cors_allowed_origins: Optional[List[str]],
        call_next,
    ) -> Response:
        """
        Authenticate a service account token (agno_pat_...) and enforce its scopes.

        Verification failures all return the same 401 detail - the precise reason
        (unknown, revoked, expired) is only logged server-side. Scope enforcement
        always runs, regardless of the authorization flag: unlike JWT claims, service
        account scopes are ACL data owned by this AgentOS instance.
        """
        verifier = self.service_account_verifier or getattr(request.app.state, "service_account_verifier", None)
        if verifier is None:
            return self._create_error_response(
                401, "Service accounts are not enabled on this AgentOS instance", origin, cors_allowed_origins
            )

        error = await authenticate_service_account_request(
            request,
            token,
            verifier=verifier,
            scope_mappings=self.service_account_scope_mappings,
            admin_scope=self.admin_scope,
            user_isolation=self.user_isolation,
        )
        if error is not None:
            status_code, detail, required_scopes = error
            if status_code == 403:
                log_warning(
                    f"Insufficient scopes for {method} {path}. "
                    f"Required: {required_scopes}, User has: {getattr(request.state, 'scopes', [])}"
                )
                return self._create_error_response(
                    403, detail, origin, cors_allowed_origins, required_scopes=required_scopes
                )
            return self._create_error_response(status_code, detail, origin, cors_allowed_origins)

        setattr(request.state, _AUTH_COMPLETE_ATTR, True)
        return await call_next(request)

    def _extract_token(self, request: Request) -> Optional[str]:
        """Extract JWT token based on configured source."""
        if self.token_source == TokenSource.HEADER:
            return self._extract_token_from_header(request)
        elif self.token_source == TokenSource.COOKIE:
            return self._extract_token_from_cookie(request)
        elif self.token_source == TokenSource.BOTH:
            # Try header first, then cookie
            token = self._extract_token_from_header(request)
            if token:
                return token
            return self._extract_token_from_cookie(request)
        return None


# Backwards-compatible alias: the middleware began life as a JWT-only layer and the
# manual setup path (app.add_middleware(JWTMiddleware, ...)) is public API.
JWTMiddleware = AuthMiddleware
