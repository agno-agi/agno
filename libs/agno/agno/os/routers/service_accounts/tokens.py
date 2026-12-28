"""Administrator operations on the credentials of deployment-managed identities."""

import time
from typing import Any, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from agno.os.authz.admin_router import _make_require_admin
from agno.os.routers.service_accounts.schema import (
    AccountStatusUpdate,
    TokenCreate,
    TokenIssued,
    TokenMetadata,
    TokenRotation,
)
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.os.service_accounts import (
    _MANAGED_PREFIX,
    _credential_migration_error,
    _external_role_allowed,
    _generate_token,
)


async def _administrator(request: Request) -> str:
    app = request.app
    store = getattr(app.state, "role_store", None)
    if getattr(request.state, "_agno_verified_jwt_app", None) is not app or not getattr(request.state, "user_id", None):
        raise HTTPException(403, "A verified administrator is required")
    if store is None:
        raise HTTPException(403, "Managed service accounts are unavailable")
    return await _make_require_admin(store)(request)


def _store(request: Request) -> Any:
    verifier = getattr(request.app.state, "service_account_verifier", None)
    credentials = getattr(verifier, "_credentials", None)
    if verifier is not None and verifier._credential_migration_required:
        raise _credential_migration_error(verifier.db)
    if credentials is None:
        raise HTTPException(503, "Credential storage unavailable.")
    return credentials


async def _issue(
    request: Request,
    response: Response,
    service_account_id: str,
    body: Union[TokenCreate, TokenRotation],
    actor: str,
    token_id: str = "",
) -> TokenIssued:
    from sqlalchemy.exc import IntegrityError

    from agno.db.sql.service_account_tokens import CredentialConflict

    credentials = _store(request)
    store = request.app.state.role_store
    account = next((a for a in store.service_accounts.values() if a._id == service_account_id), None)
    if account is None:
        raise HTTPException(404, "Declared service account not found")
    if not await _external_role_allowed(store, account):
        raise HTTPException(403, "This identity cannot use external credentials")
    token, digest, prefix = _generate_token(_MANAGED_PREFIX)
    values = dict(
        token_hash=digest,
        token_prefix=prefix,
    )
    if isinstance(body, TokenCreate):
        values["name"] = body.name
    try:
        row = await credentials._issue(
            service_account_id,
            actor,
            role_id=account.role.id,
            token_id=token_id or None,
            data=values,
            expires_in_days=body.expires_in_days,
        )
    except (IntegrityError, CredentialConflict):
        raise HTTPException(409, "Account or credential unavailable, or name in use") from None
    response.headers["Cache-Control"] = "private, no-store"
    return TokenIssued(**row, status="active", token=token)


def _credential_router() -> APIRouter:
    router = APIRouter(prefix="/service-accounts")

    @router.patch("/{service_account_id}", status_code=204)
    async def update_service_account_status(
        service_account_id: str, body: AccountStatusUpdate, request: Request, actor: str = Depends(_administrator)
    ) -> None:
        """Suspend or resume both external and internal use of an account."""
        from agno.db.sql.service_account_tokens import CredentialConflict

        credentials = _store(request)
        try:
            await credentials._set_disabled(service_account_id, actor, body.disabled)
        except CredentialConflict:
            raise HTTPException(409, "Account unavailable") from None

    @router.post("/{service_account_id}/tokens", response_model=TokenIssued, status_code=201)
    async def create_service_account_token(
        service_account_id: str,
        body: TokenCreate,
        request: Request,
        response: Response,
        actor: str = Depends(_administrator),
    ) -> TokenIssued:
        """Issue an expiring bearer credential. The plaintext is returned once."""
        return await _issue(request, response, service_account_id, body, actor)

    @router.post("/{service_account_id}/tokens/{token_id}/rotate", response_model=TokenIssued, status_code=201)
    async def rotate_service_account_token(
        service_account_id: str,
        token_id: str,
        request: Request,
        response: Response,
        body: TokenRotation = TokenRotation(),
        actor: str = Depends(_administrator),
    ) -> TokenIssued:
        """Replace an active credential atomically, keeping its name."""
        return await _issue(request, response, service_account_id, body, actor, token_id)

    @router.get("/{service_account_id}/tokens", response_model=PaginatedResponse[TokenMetadata])
    async def list_service_account_tokens(
        service_account_id: str,
        request: Request,
        actor: str = Depends(_administrator),
        page: int = Query(1, ge=1),
        limit: int = Query(20, ge=1, le=100),
    ) -> PaginatedResponse[TokenMetadata]:
        """List credential metadata, including expired and revoked credentials."""
        credentials = _store(request)
        rows, total = await credentials._list(service_account_id, page, limit)
        now = int(time.time())
        items = [
            TokenMetadata(
                **row,
                status="revoked"
                if row["revoked_at"] is not None
                else "expired"
                if row["expires_at"] <= now
                else "active",
            )
            for row in rows
        ]
        return PaginatedResponse(
            data=items,
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    @router.delete("/{service_account_id}/tokens/{token_id}", status_code=204)
    async def revoke_service_account_token(
        service_account_id: str, token_id: str, request: Request, actor: str = Depends(_administrator)
    ) -> None:
        """Revoke one credential. Routines and other credentials keep their identity."""
        credentials = _store(request)
        try:
            await credentials._revoke_token(service_account_id, actor, token_id)
        except LookupError:
            raise HTTPException(404, "Credential not found") from None

    return router
