import asyncio
from typing import Any, Dict, List, NamedTuple, Optional

import httpx
from fastapi import HTTPException

from agno.os.interfaces.msteams.helpers import _format_exception, dev_bypass_enabled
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
