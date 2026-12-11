import asyncio
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

import httpx
from fastapi import HTTPException

from agno.os.auth import (
    _ais_role_slug,
    _aroles_of,
    _astore_default_role,
    _authorization_enforced,
    resolve_authorization_provider,
)
from agno.os.authz.provider import AuthorizationContext
from agno.os.interfaces.msteams.helpers import TeamsChannelAccount, _format_exception, dev_bypass_enabled
from agno.run.authorization import RunAuthorization
from agno.utils.log import log_warning

try:
    import jwt
    from jwt import PyJWKClient
except ImportError as e:
    raise ImportError("`pyjwt[crypto]` not installed. Please install using `pip install 'agno[msteams]'`.") from e

_OPENID_METADATA_URL = "https://login.botframework.com/v1/.well-known/openidconfiguration"
_EXPECTED_ISSUER = "https://api.botframework.com"
_MISSING_CRYPTO_DETAIL = "`pyjwt[crypto]` not installed. Please install using `pip install 'agno[msteams]'`."


class _BotFrameworkJWKClient(PyJWKClient):
    def fetch_data(self) -> Any:
        # get_signing_key holds PyJWT's lock and runs off the event loop.
        if self.uri == _OPENID_METADATA_URL:
            self.uri = _fetch_openid_metadata()["jwks_uri"]
        data = super().fetch_data()
        self.endorsements = {key["kid"]: key.get("endorsements") for key in data.get("keys", []) if key.get("kid")}
        return data


_jwk_client = _BotFrameworkJWKClient(_OPENID_METADATA_URL, timeout=10)


def _fetch_openid_metadata() -> Dict[str, Any]:
    with httpx.Client(timeout=10) as client:
        resp = client.get(_OPENID_METADATA_URL)
        resp.raise_for_status()
        return resp.json()


def _matches_teams_tenant(activity: dict, tenant_id: str) -> bool:
    channel_data = activity.get("channelData")
    tenant = channel_data.get("tenant") if isinstance(channel_data, dict) else None
    activity_tenant = tenant.get("id") if isinstance(tenant, dict) else None
    return (
        activity.get("channelId") == "msteams"
        and isinstance(activity_tenant, str)
        and bool(activity_tenant.strip())
        and activity_tenant.strip().casefold() == tenant_id.strip().casefold()
    )


class _VerifiedToken(NamedTuple):
    claims: Dict[str, Any]
    # The channels the signing key is endorsed for, when the key lists any
    endorsements: Optional[List[str]]


async def verify_bot_framework_token(auth_header: Optional[str], app_id: str) -> Optional[_VerifiedToken]:
    """Check what a token proves on its own, before the request body is read; None for an invalid token.

    The serviceUrl and channel checks need the activity, so `token_matches_activity` runs them once it is parsed.
    """
    if not app_id:
        if dev_bypass_enabled():
            return _VerifiedToken({}, None)
        raise HTTPException(status_code=500, detail="MICROSOFT_APP_ID is not set.")
    if not auth_header or not auth_header.lower().startswith("bearer "):
        return None
    if not jwt.algorithms.has_crypto:
        raise HTTPException(status_code=500, detail=_MISSING_CRYPTO_DETAIL)

    token = auth_header.split(" ", 1)[1].strip()
    try:
        kid = jwt.get_unverified_header(token).get("kid")
        if not kid:
            return None
        client = _jwk_client
        signing_key = await asyncio.to_thread(client.get_signing_key, kid)
        claims = jwt.decode(
            token,
            key=signing_key.key,
            algorithms=["RS256"],
            audience=app_id,
            issuer=_EXPECTED_ISSUER,
            leeway=300,
            options={"require": ["exp", "iss", "aud", "serviceurl"]},
        )
        return _VerifiedToken(claims, client.endorsements.get(kid))
    except Exception as e:
        log_warning(f"MSTeams: Bot Framework JWT validation failed: {_format_exception(e)}", exc_info=False)
        return None


def token_matches_activity(token: _VerifiedToken, service_url: Optional[str], channel_id: Optional[str]) -> bool:
    """Whether a verified token was issued for this activity: its serviceUrl, and a key endorsed for its channel."""
    if not token.claims:
        # Credential-free local development checks nothing
        return True
    if not service_url or token.claims["serviceurl"] != service_url:
        return False
    return not (channel_id and token.endorsements and channel_id not in token.endorsements)


def validate_member(
    member: Optional[TeamsChannelAccount], from_id: str, activity_oid: object
) -> Optional[Tuple[str, str, TeamsChannelAccount]]:
    """Bind a roster account to the activity's sender: (tenant id, object id, account), or None."""
    if member is None or member.id != from_id:
        return None
    tenant_id = member.tenant_id
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        return None
    # The SDK reads aadObjectId, else objectId; a second, disagreeing one stays in the model's extra fields
    object_ids = [oid for oid in (member.aad_object_id, (member.model_extra or {}).get("objectId")) if oid is not None]
    if any(not isinstance(oid, str) or not oid.strip() for oid in object_ids) or len(set(object_ids)) > 1:
        return None
    roster_oid = object_ids[0] if object_ids else None
    if activity_oid is not None:
        if not isinstance(activity_oid, str) or not activity_oid.strip() or roster_oid not in (None, activity_oid):
            return None
        return tenant_id, activity_oid, member
    return (tenant_id, roster_oid, member) if roster_oid else None


# Teams-local copies of the Slack interface's sender helpers; their logs carry the error type, never the principal
class UserDisabledError(PermissionError):
    pass


class UserDirectoryUnavailableError(PermissionError):
    pass


def principal_authorization(app: Any, principal_id: str, roles: Optional[List[str]] = None) -> RunAuthorization:
    """An authority that checks principal_id's roles, or the given roles when set."""
    return RunAuthorization(
        resolve_authorization_provider(app),
        AuthorizationContext(principal_id=principal_id, claims={"sub": principal_id}, roles=roles),
        enforce_tools=False,
    )


async def resolve_principal_authorization(
    app: Any, principal_id: str, resource: str, resource_id: str, roles: Optional[List[str]] = None
) -> Optional[RunAuthorization]:
    """A principal's authority, None with authorization off. Raises if disabled or denied."""
    state = app.state
    user_store = getattr(state, "user_store", None)
    if user_store is not None:
        try:
            disabled = await user_store.ais_disabled(principal_id)
        except Exception as e:
            log_warning(f"MSTeams: user directory check failed: {_format_exception(e)}", exc_info=False)
            if getattr(state, "user_directory_fail_closed", False):
                raise UserDirectoryUnavailableError from e
        else:
            if disabled:
                raise UserDisabledError
    # The user directory applies on its own; roles only under AgentOS authorization
    if not _authorization_enforced(app):
        return None
    # Roles are read on every check, so a revoked grant applies to the next message
    authority = principal_authorization(app, principal_id, roles)
    await authority.arequire(resource, "run", resource_id)
    return authority


async def sender_roles(app: Any, default_role: Optional[str], principal: str) -> Optional[List[str]]:
    """None lets the role the sender holds decide; default_role is the role of a sender who holds none."""
    if default_role is None:
        return None
    role_store = getattr(app.state, "role_store", None)
    if role_store is not None and await _aroles_of(role_store, principal):
        return None
    return [default_role]


async def get_or_provision_sender(
    app: Any, principal: str, *, email: Optional[str], name: Optional[str], outsider: bool
) -> Optional[dict]:
    """A sender's row in the user directory, created on their first message; None when there is none."""
    state = app.state
    users = getattr(state, "user_store", None)
    if users is None:
        return None
    existing = await users.aget(principal)
    if existing is not None or not getattr(state, "user_auto_provision", False):
        return existing
    if outsider:
        # A guest or another tenant's user starts disabled, for an admin to enable
        await users.aset_disabled(principal, True, actor="system:jit")
        return await users.aupsert(principal, email=email, name=name, actor="system:jit")

    role_store = getattr(state, "role_store", None)
    if await _ais_role_slug(role_store, principal):
        log_warning("MSTeams: sender not provisioned: the id is a role name")
        return None
    # Not os.auth.aprovision_user_with_default_role: it logs the principal
    user, created = await users.aprovision_from_claims(principal, {"email": email, "name": name})
    if created and role_store is not None and not await _aroles_of(role_store, principal):
        role = await _astore_default_role(role_store)
        if role:
            try:
                aassign = getattr(role_store, "aassign", None)
                if callable(aassign):
                    await aassign(principal, role, actor="system:jit")
                else:
                    await asyncio.to_thread(role_store.assign, principal, role, actor="system:jit")
            except Exception as e:
                log_warning(
                    f"MSTeams: could not grant the default role to a sender: {_format_exception(e)}", exc_info=False
                )
    return user
