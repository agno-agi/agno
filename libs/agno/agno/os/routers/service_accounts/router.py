"""Service accounts API router - mint, list, and revoke opaque machine tokens."""

import asyncio
import inspect
import time
from typing import Any, List, Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool

from agno.db.schemas.service_accounts import ServiceAccount, ServiceAccountType
from agno.os.middleware.user_scope import get_scoped_user_id
from agno.os.routers.service_accounts.schema import (
    ServiceAccountCreate,
    ServiceAccountCreateResponse,
    ServiceAccountResponse,
)
from agno.os.schema import PaginatedResponse, PaginationInfo
from agno.os.scopes import AgentOSScope, has_required_scopes, parse_scope
from agno.os.service_accounts import (
    DEFAULT_EXPIRY_DAYS,
    DEFAULT_SERVICE_ACCOUNT_SCOPES,
    generate_token,
    get_invalid_scopes,
    get_privileged_scopes,
)
from agno.utils.log import log_error

# Valid DB method names that _db_call can invoke
_ServiceAccountDbMethod = Literal[
    "create_service_account",
    "get_service_account",
    "get_service_account_by_name",
    "get_service_accounts",
    "update_service_account",
]


def _is_integrity_error(exc: Exception) -> bool:
    try:
        from sqlalchemy.exc import IntegrityError

        return isinstance(exc, IntegrityError)
    except ImportError:
        return False


def _caller_holds_scope(caller_scopes: List[str], scope: str, admin_scope: Optional[str]) -> bool:
    """Whether the caller's scopes cover a single requested scope.

    Per-resource scopes (e.g. agents:my-agent:run) must be checked with their
    resource context, so a caller holding exactly that scope - or a wildcard/global
    scope over the resource - is recognised as holding it.
    """
    parsed = parse_scope(scope, admin_scope=admin_scope)
    if parsed.is_per_resource_scope and parsed.resource and parsed.action:
        return has_required_scopes(
            caller_scopes,
            [f"{parsed.resource}:{parsed.action}"],
            resource_type=parsed.resource,
            resource_id=parsed.resource_id,
            admin_scope=admin_scope,
        )
    return has_required_scopes(caller_scopes, [scope], admin_scope=admin_scope)


def get_service_accounts_router(os_db: Any, settings: Any) -> APIRouter:
    """Factory that creates and returns the service accounts router.

    Args:
        os_db: The AgentOS-level DB adapter (must support service account methods).
        settings: AgnoAPISettings instance.

    Returns:
        An APIRouter with all service account endpoints attached.
    """
    from agno.os.auth import get_authentication_dependency

    router = APIRouter(tags=["Service Accounts"])
    auth_dependency = get_authentication_dependency(settings)

    async def _db_call(method_name: _ServiceAccountDbMethod, *args: Any, **kwargs: Any) -> Any:
        fn = getattr(os_db, method_name, None)
        if fn is None:
            raise HTTPException(status_code=503, detail="Service accounts not supported by the configured database")
        try:
            if inspect.iscoroutinefunction(fn):
                return await fn(*args, **kwargs)
            # Sync DB drivers do blocking I/O; keep it off the event loop like the
            # services layer and the ServiceAccountVerifier do.
            return await run_in_threadpool(fn, *args, **kwargs)
        except NotImplementedError:
            raise HTTPException(status_code=503, detail="Service accounts not supported by the configured database")

    def _get_admin_scope(request: Request) -> Optional[str]:
        admin_scope_raw = getattr(request.state, "admin_scope", None) or getattr(request.app.state, "admin_scope", None)
        return admin_scope_raw if isinstance(admin_scope_raw, str) else None

    async def _validate_requested_scopes(request: Request, body: ServiceAccountCreate, scopes: List[str]) -> None:
        """Reject unknown scopes, gate privileged scopes behind the explicit flag, and
        enforce the subset rule: a caller with scopes can only grant scopes it holds."""
        admin_scope = _get_admin_scope(request)

        invalid_scopes = get_invalid_scopes(scopes, admin_scope=admin_scope)
        if invalid_scopes:
            raise HTTPException(status_code=400, detail=f"Invalid scope(s): {', '.join(invalid_scopes)}")

        privileged_scopes = get_privileged_scopes(scopes, admin_scope=admin_scope)
        if privileged_scopes and not body.allow_privileged_scopes:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Privileged scope(s) require allow_privileged_scopes=true: {', '.join(privileged_scopes)}. "
                    "Privileged tokens must be deliberate, never accidental."
                ),
            )

        # Subset rule: minted scopes must be held by the creator, so a caller with
        # only service_accounts:write can never escalate by minting a token more
        # powerful than itself.
        caller_scopes = getattr(request.state, "scopes", None)
        if caller_scopes is None:
            # No scope context (request.state.scopes is None). Two very different callers
            # can land here:
            #   - a trusted root authenticated by the OS security key: the auth layer set
            #     request.state.authenticated = True but attached no scopes. It is unscoped
            #     by definition and may mint anything. (The internal service token carries
            #     INTERNAL_SERVICE_SCOPES, so it is NOT None here and takes the subset-rule
            #     path below instead.)
            #   - an anonymous caller on an OPEN instance (no security key, no JWT):
            #     authenticated is falsy. It must NOT be able to mint ANY token. A minted PAT
            #     persists as a durable credential even after the operator later switches
            #     authentication on (PAT scopes are enforced independently of the authorization
            #     flag), so a briefly-exposed open instance would leak a permanent credential.
            #     Even a non-privileged run/read token grants durable compute and cross-user
            #     reads, so anonymous minting is refused outright -- not just for privileged
            #     scopes. Minting requires a real credential (OS_SECURITY_KEY or JWT).
            if getattr(request.state, "authenticated", False):
                return
            raise HTTPException(
                status_code=401,
                detail=("JWT authentication is required to mint a service account."),
            )
        from agno.os.auth import (
            caller_scopes_are_authoritative,
            planes_beside_token_scopes,
            scopes_left_for_the_provider,
        )

        if caller_scopes_are_authoritative(request):
            effective_admin_scope = admin_scope or AgentOSScope.ADMIN.value
            if effective_admin_scope in caller_scopes:
                return
            scopes = [scope for scope in scopes if not _caller_holds_scope(caller_scopes, scope, admin_scope)]
            if not scopes:
                return
            # With another plane beside the token's scopes, a scope the token does not carry may
            # still be held through it (a stored role), so only those scopes go on to the
            # provider below. A service account is measured by its own scopes alone.
            if not planes_beside_token_scopes(request):
                raise HTTPException(
                    status_code=403,
                    detail=f"Cannot grant scope(s) you do not hold: {', '.join(scopes)}",
                )

        # What reaches here is measured through the provider. Where token scopes count, that is
        # only the scopes the token does not carry.
        # Under a managed-roles / ReBAC / custom plane the token's `scopes` claim is
        # NOT the caller's authority (the provider ignores it), yet a minted PAT is
        # always enforced by scope-math and bypasses that plane. Measuring the subset
        # rule against the claim would let a limited caller (e.g. one holding only a
        # `service_accounts:write` role, with an ignored `agent_os:admin` in the token)
        # mint a more powerful, durable credential. So measure the caller's REAL
        # authority through the provider (their roles/relationships): each requested
        # scope must be one the provider would grant this caller, decided exactly as
        # the resource gate would. Minting a PAT for scopes the caller genuinely holds
        # under the plane (the supported service-account flow) still works.
        from agno.os.auth import resolve_authorization_provider
        from agno.os.authz._scope_policy import scope_to_resource_action
        from agno.os.authz.provider import AuthorizationContext

        provider = resolve_authorization_provider(request)
        principal_id = getattr(request.state, "user_id", None)
        caller_claims = getattr(request.state, "claims", None) or {}

        async def _caller_holds_via_provider(scope: str) -> bool:
            try:
                resource, action = scope_to_resource_action(scope)
            except ValueError:
                return False  # unmappable scope -> not held (fail closed)
            if resource == "*":
                resource_type, resource_id = "*", "*"  # agent_os:admin
            else:
                resource_type, _, resource_id = resource.partition("/")
            return await provider.acheck(
                AuthorizationContext(
                    principal_id=principal_id,
                    scopes=scopes_left_for_the_provider(request, caller_scopes),
                    claims=caller_claims,
                    resource_type=resource_type,
                    resource_id=resource_id,
                    action=action,
                    admin_scope=admin_scope,
                )
            )

        scopes_not_held = [scope for scope in scopes if not await _caller_holds_via_provider(scope)]
        if scopes_not_held:
            raise HTTPException(
                status_code=403,
                detail=f"Cannot grant scope(s) you do not hold: {', '.join(scopes_not_held)}",
            )

    @router.post("/service-accounts", response_model=ServiceAccountCreateResponse, status_code=201)
    async def create_service_account(
        body: ServiceAccountCreate,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> ServiceAccountCreateResponse:
        """Mint a service account token. The plaintext token is returned exactly once."""
        declared = getattr(getattr(request.app.state, "role_store", None), "service_accounts", {})
        if body.name in declared:
            raise HTTPException(409, f"Service account {body.name!r} is managed by the deployment")
        requested_scopes = body.scope_strings()
        scopes = requested_scopes if requested_scopes is not None else list(DEFAULT_SERVICE_ACCOUNT_SCOPES)
        await _validate_requested_scopes(request, body, scopes)

        existing = await _db_call("get_service_account_by_name", body.name)
        if existing is not None:
            raise HTTPException(
                status_code=409,
                detail=f"An active service account named '{body.name}' already exists. Revoke it first to rotate.",
            )

        now = int(time.time())
        expires_at: Optional[int] = None
        if not body.never_expires:
            expires_in_days = body.expires_in_days if body.expires_in_days is not None else DEFAULT_EXPIRY_DAYS
            expires_at = now + expires_in_days * 86400

        plaintext_token, token_hash, token_prefix = generate_token()
        account = ServiceAccount(
            id=str(uuid4()),
            name=body.name,
            token_hash=token_hash,
            token_prefix=token_prefix,
            scopes=scopes,
            created_at=now,
            expires_at=expires_at,
            created_by=getattr(request.state, "user_id", None),
            user_id=getattr(request.state, "user_id", None),
        )

        try:
            await _db_call("create_service_account", account.to_dict())
        except HTTPException:
            raise
        except Exception as exc:
            if _is_integrity_error(exc):
                raise HTTPException(
                    status_code=409,
                    detail=f"An active service account named '{body.name}' already exists. Revoke it first to rotate.",
                )
            log_error(f"Could not create service account: {exc}")
            raise HTTPException(status_code=500, detail="Could not create service account")

        metadata = ServiceAccountResponse.from_dict(account.to_dict())
        return ServiceAccountCreateResponse(**metadata.model_dump(), token=plaintext_token)

    def _credentials(request: Request) -> Any:
        return getattr(getattr(request.app.state, "service_account_verifier", None), "_credentials", None)

    def _metadata(request: Request, row: dict) -> ServiceAccountResponse:
        item = ServiceAccountResponse.from_dict(row)
        store = getattr(request.app.state, "role_store", None)
        if store is None or row.get("managed_by"):
            return item
        account = store.service_accounts.get(item.name)
        if account and account._id == item.id:
            account_type = (
                ServiceAccountType.SCHEDULER
                if account == store.scheduler_service_account
                else ServiceAccountType.DECLARED
            )
            item.managed_by = account_type.managed_by
            item.role = account.role.id
        return item

    @router.get("/service-accounts", response_model=PaginatedResponse[ServiceAccountResponse])
    async def list_service_accounts(
        request: Request,
        include_revoked: bool = Query(True, description="Include revoked and retired accounts."),
        limit: int = Query(20, ge=1, le=100),
        page: int = Query(1, ge=1),
        sort_by: str = Query("created_at"),
        sort_order: str = Query("desc"),
        _: bool = Depends(auth_dependency),
    ) -> PaginatedResponse[ServiceAccountResponse]:
        """List service accounts. Returns metadata and display prefixes only - never hashes or plaintext."""
        params = dict(
            include_revoked=include_revoked,
            limit=limit,
            page=page,
            sort_by=sort_by,
            sort_order=sort_order,
            user_id=get_scoped_user_id(request),
        )
        credentials = _credentials(request)
        if credentials is None:
            accounts, total_count = await _db_call("get_service_accounts", **params)
        else:
            accounts, total_count = await credentials._account_metadata(**params)
        items = [_metadata(request, row) for row in accounts]
        total_pages = (total_count + limit - 1) // limit if total_count > 0 else 0
        return PaginatedResponse(
            data=items,
            meta=PaginationInfo(
                page=page,
                limit=limit,
                total_pages=total_pages,
                total_count=total_count,
            ),
        )

    @router.delete("/service-accounts/{service_account_id}", status_code=204)
    async def revoke_service_account(
        service_account_id: str,
        request: Request,
        _: bool = Depends(auth_dependency),
    ) -> None:
        """Revoke a service account. Idempotent.

        Takes effect immediately on this worker (the local verification cache entry is
        evicted) and within the cache TTL on other workers.
        """
        scoped_user_id = get_scoped_user_id(request)
        existing = await _db_call("get_service_account", service_account_id, user_id=scoped_user_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Service account '{service_account_id}' not found")
        store = getattr(request.app.state, "role_store", None)
        declared = getattr(store, "service_accounts", {}).get(existing["name"])
        if existing.get("managed_by") or (declared is not None and declared._id == service_account_id):
            from agno.os.authz.admin_router import _make_require_admin

            actor = await _make_require_admin(store)(request)
            if existing.get("managed_by"):
                from agno.os.routers.service_accounts.tokens import _store

                credentials = _store(request)
                try:
                    await credentials._revoke_account(service_account_id, actor)
                except LookupError:
                    raise HTTPException(404, "Service account not found") from None
                return None
        elif scoped_user_id is not None and existing.get("user_id") is None:
            raise HTTPException(status_code=403, detail="Cannot revoke a workspace-level service account")
        if existing.get("revoked_at") is None:
            updated = await _db_call("update_service_account", service_account_id, revoked_at=int(time.time()))
            if updated is None:
                raise HTTPException(status_code=500, detail="Could not revoke service account")

        # Evict the cached verification so this worker rejects the token immediately;
        # other workers converge as their cached entry ages out within the TTL.
        verifier = getattr(request.app.state, "service_account_verifier", None)
        token_hash = existing.get("token_hash")
        if verifier is not None and token_hash:
            verifier.invalidate(token_hash)
        return None

    from agno.os.routers.service_accounts.tokens import _credential_router

    router.include_router(_credential_router())

    @router.get("/service-accounts/{service_account_id}", response_model=ServiceAccountResponse)
    async def get_service_account(
        service_account_id: str, request: Request, _: bool = Depends(auth_dependency)
    ) -> ServiceAccountResponse:
        """Return account metadata, including its current role."""
        credentials = _credentials(request)
        user_id = get_scoped_user_id(request)
        if credentials is None:
            row = await _db_call("get_service_account", service_account_id, user_id=user_id)
        else:
            rows, _ = await credentials._account_metadata(account_id=service_account_id, user_id=user_id)
            row = rows[0] if rows else None
        if not row:
            raise HTTPException(404, "Service account not found")
        return _metadata(request, row)

    return router
