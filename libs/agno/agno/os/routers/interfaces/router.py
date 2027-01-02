"""Routes of the interfaces stored in the database: the /interfaces API, and the /hooks/slack URLs Slack calls.

The Slack modules are imported where they are used: every AgentOS with a database mounts these routes, and the slack
extra may not be installed.
"""

import html
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, Response
from pydantic import ValidationError

from agno.db.base import ComponentType, ComponentVersionConflictError
from agno.os.auth import get_authentication_dependency
from agno.os.interfaces.managed import (
    SLACK_OAUTH_CALLBACK_PATH,
    CredentialStoreError,
    EncryptionNotConfiguredError,
    InterfaceConfig,
    InterfaceRuntime,
    describe_config_error,
)
from agno.os.middleware.user_scope import get_scoped_user_id
from agno.os.routers.interfaces.schema import (
    InterfaceCreate,
    InterfaceUpdate,
    ManagedInterfaceResponse,
    SlackCredentials,
    SlackManifestResponse,
    SlackSetupRequest,
    SlackSetupResponse,
    SlackWorkspace,
)
from agno.os.routers.run_permissions import _require_endpoint_permission
from agno.os.schema import (
    BadRequestResponse,
    InternalServerErrorResponse,
    NotFoundResponse,
    PaginatedResponse,
    PaginationInfo,
    UnauthenticatedResponse,
    ValidationErrorResponse,
)
from agno.os.settings import AgnoAPISettings
from agno.utils.log import log_error

_TARGETS = ("agent_id", "team_id", "workflow_id")


async def _require_authenticated(request: Request) -> None:
    """Refuse an anonymous write. A workspace connected while the OS is open would stay connected after auth is on.

    A scheduled call is refused too: it carries the internal token, whoever made the schedule.
    """
    if not getattr(request.state, "authenticated", False) or getattr(request.state, "is_internal_service", False):
        raise HTTPException(
            status_code=401,
            detail="Changing interfaces requires an authenticated caller. Set OS_SECURITY_KEY or enable authorization.",
        )


async def _require_run_permission(request: Request, config: InterfaceConfig) -> None:
    """Everyone in the workspace can run the target, so whoever chooses it must be able to run it as well."""
    await _require_endpoint_permission(
        request, f"/{config.target_type}s/{config.target_id}/runs", "POST", action="accept"
    )


@contextmanager
def _http_errors() -> Iterator[None]:
    """Answer the errors of the runtime and the credential store with a status and a message the caller can act on."""
    try:
        yield
    except (EncryptionNotConfiguredError, ImportError) as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except CredentialStoreError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    except ComponentVersionConflictError as e:
        raise HTTPException(status_code=409, detail="The interface was changed by someone else. Try again") from e
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=describe_config_error(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def get_interfaces_router(runtime: InterfaceRuntime, settings: AgnoAPISettings = AgnoAPISettings()) -> APIRouter:
    """The API that creates, configures and connects interfaces."""
    router = APIRouter(
        dependencies=[Depends(get_authentication_dependency(settings))],
        tags=["Interfaces"],
        responses={
            400: {"description": "Bad Request", "model": BadRequestResponse},
            401: {"description": "Unauthorized", "model": UnauthenticatedResponse},
            404: {"description": "Not Found", "model": NotFoundResponse},
            422: {"description": "Validation Error", "model": ValidationErrorResponse},
            500: {"description": "Internal Server Error", "model": InternalServerErrorResponse},
        },
    )
    write = [Depends(_require_authenticated)]
    db, credentials = runtime.db, runtime.credentials

    def respond(row: Dict[str, Any]) -> ManagedInterfaceResponse:
        interface_id = row["component_id"]
        config, creds, status, detail = runtime.inspect(row)
        return ManagedInterfaceResponse(
            **(config.model_dump() if config is not None else {}),
            id=interface_id,
            name=row.get("name"),
            status=status,
            status_detail=detail,
            workspace=SlackWorkspace(**{name: creds.get(name) for name in SlackWorkspace.model_fields})
            if creds
            else None,
            created_at=row["created_at"],
            updated_at=row.get("updated_at"),
        )

    def find(interface_id: str, user_id: Optional[str]) -> Dict[str, Any]:
        row = db.get_component(interface_id, component_type=ComponentType.INTERFACE, user_id=user_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Interface {interface_id} not found")
        return row

    def find_own(interface_id: str, user_id: Optional[str]) -> Dict[str, Any]:
        """An interface the caller may change. Everyone who may read interfaces sees all of them."""
        row = find(interface_id, user_id)
        if user_id is not None and row.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Cannot modify an interface owned by another user")
        return row

    def require_not_deleted(interface_id: str) -> None:
        """Undo a setup whose interface was deleted while Slack answered: no route could delete what it stored."""
        if db.get_component(interface_id, component_type=ComponentType.INTERFACE) is None:
            credentials.disconnect(interface_id)
            raise HTTPException(status_code=404, detail=f"Interface {interface_id} not found")

    @router.get(
        "/interfaces",
        response_model=PaginatedResponse[ManagedInterfaceResponse],
        response_model_exclude_none=True,
        operation_id="list_interfaces",
        summary="List Interfaces",
        description="Interfaces stored in the database, with what each routes to and whether it is connected. "
        "Interfaces defined in code are listed by GET /config.",
    )
    def list_interfaces(
        request: Request, page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=100)
    ) -> PaginatedResponse[ManagedInterfaceResponse]:
        rows, total = db.list_components(
            component_type=ComponentType.INTERFACE,
            limit=limit,
            offset=(page - 1) * limit,
            user_id=get_scoped_user_id(request),
        )
        return PaginatedResponse(
            data=[respond(row) for row in rows],
            meta=PaginationInfo(page=page, limit=limit, total_pages=-(-total // limit), total_count=total),
        )

    @router.post(
        "/interfaces",
        response_model=ManagedInterfaceResponse,
        response_model_exclude_none=True,
        status_code=201,
        dependencies=write,
        operation_id="create_interface",
        summary="Create Interface",
        description="Store an interface for one agent, team or workflow. Connect it with its Slack setup.",
    )
    async def create_interface(request: Request, body: InterfaceCreate) -> ManagedInterfaceResponse:
        config = InterfaceConfig(**body.model_dump(exclude={"name"}))
        await _require_run_permission(request, config)

        def create() -> ManagedInterfaceResponse:
            runtime.require_target(config)
            row, _ = db.create_component_with_config(
                component_id=f"{config.platform}-{uuid4().hex[:12]}",
                component_type=ComponentType.INTERFACE,
                name=body.name,
                config=config.model_dump(exclude_none=True),
                stage="published",
                user_id=get_scoped_user_id(request) or getattr(request.state, "user_id", None),
            )
            return respond(row)

        with _http_errors():
            return await run_in_threadpool(create)

    @router.get(
        "/interfaces/{interface_id}",
        response_model=ManagedInterfaceResponse,
        response_model_exclude_none=True,
        operation_id="get_interface",
        summary="Get Interface",
    )
    def get_interface(request: Request, interface_id: str) -> ManagedInterfaceResponse:
        return respond(find(interface_id, get_scoped_user_id(request)))

    @router.patch(
        "/interfaces/{interface_id}",
        response_model=ManagedInterfaceResponse,
        response_model_exclude_none=True,
        dependencies=write,
        operation_id="update_interface",
        summary="Update Interface",
        description="Rename, retarget, enable, disable or configure an interface. It applies to the next message. "
        "Answering without a mention needs more events from Slack, so run the Slack setup again after turning it on.",
    )
    async def update_interface(request: Request, interface_id: str, body: InterfaceUpdate) -> ManagedInterfaceResponse:
        user_id = get_scoped_user_id(request)
        row = await run_in_threadpool(find_own, interface_id, user_id)
        # A null clears a preference that may be empty; any other null changes nothing
        changes = {name: value for name, value in body.model_dump(exclude_unset=True).items() if value is not None}
        name = changes.pop("name", None)
        with _http_errors():
            if changes:
                stored = (await run_in_threadpool(runtime.read_config, row)).model_dump()
                if any(target in changes for target in _TARGETS):
                    stored.update(dict.fromkeys(_TARGETS))
                stored["preferences"].update(changes.pop("preferences", {}))
                config = InterfaceConfig.model_validate({**stored, **changes})
                # Disabling is always allowed: it only takes access away
                if config.enabled:
                    await _require_run_permission(request, config)
                    await run_in_threadpool(runtime.require_target, config)
                await run_in_threadpool(
                    db.upsert_config,
                    interface_id,
                    config=config.model_dump(exclude_none=True),
                    stage="published",
                    expected_current_version=row["current_version"],
                    user_id=user_id,
                )
            if name is not None:
                await run_in_threadpool(db.upsert_component, interface_id, name=name, user_id=user_id)
        return await run_in_threadpool(lambda: respond(find(interface_id, user_id)))

    @router.delete(
        "/interfaces/{interface_id}",
        status_code=204,
        dependencies=write,
        operation_id="delete_interface",
        summary="Delete Interface",
        description="Delete an interface and its credentials. The app stays in Slack until you delete it there.",
    )
    async def delete_interface(request: Request, interface_id: str) -> None:
        user_id = get_scoped_user_id(request)

        def delete() -> None:
            find_own(interface_id, user_id)
            # Credentials go first: if that fails, the interface is still there to delete again
            credentials.disconnect(interface_id)
            db.delete_component(interface_id, hard_delete=True, user_id=user_id)

        with _http_errors():
            await run_in_threadpool(delete)
        runtime.stop_interface(interface_id)

    @router.post(
        "/interfaces/{interface_id}/slack/setup",
        response_model=SlackSetupResponse,
        dependencies=write,
        operation_id="set_up_slack_interface",
        summary="Set Up Slack",
        description="Create the Slack app of an interface, or update it when it exists, and get the link that installs "
        "it. For admins. Needs AGENTOS_URL, the public https:// URL of this AgentOS, and AGNO_ENCRYPTION_KEY.",
    )
    async def set_up_slack(
        request: Request, interface_id: str, body: Optional[SlackSetupRequest] = None
    ) -> SlackSetupResponse:
        row = await run_in_threadpool(find_own, interface_id, get_scoped_user_id(request))
        with _http_errors():
            from agno.os.interfaces.slack.provisioning import provision_slack_app, resolve_public_url

            config = await run_in_threadpool(runtime.read_config, row)
            token = body.configuration_token if body is not None else None
            app = await provision_slack_app(
                credentials,
                interface_id,
                public_url=resolve_public_url(),
                app_name=row.get("name") or "",
                configuration_token=token.get_secret_value() if token is not None else None,
                include_channel_messages=config.preferences.needs_channel_messages,
            )
            await run_in_threadpool(require_not_deleted, interface_id)
        return SlackSetupResponse(**app)

    @router.get(
        "/interfaces/{interface_id}/slack/manifest",
        response_model=SlackManifestResponse,
        operation_id="get_slack_interface_manifest",
        summary="Get Slack Manifest",
        description="For a setup by hand: the app manifest, and a link that opens Slack with it filled in.",
    )
    def get_slack_manifest(request: Request, interface_id: str) -> SlackManifestResponse:
        row = find(interface_id, get_scoped_user_id(request))
        with _http_errors():
            from agno.os.interfaces.slack.provisioning import (
                build_create_app_url,
                build_slack_manifest,
                resolve_public_url,
            )

            manifest = build_slack_manifest(
                resolve_public_url(),
                interface_id,
                row.get("name") or "",
                include_channel_messages=runtime.read_config(row).preferences.needs_channel_messages,
            )
            return SlackManifestResponse(manifest=manifest, create_app_url=build_create_app_url(manifest))

    @router.put(
        "/interfaces/{interface_id}/credentials",
        response_model=ManagedInterfaceResponse,
        response_model_exclude_none=True,
        dependencies=write,
        operation_id="set_interface_credentials",
        summary="Set Interface Credentials",
        description="For a setup by hand: check a bot token with Slack and store it, encrypted, with the signing "
        "secret. For admins.",
    )
    async def set_credentials(request: Request, interface_id: str, body: SlackCredentials) -> ManagedInterfaceResponse:
        row = await run_in_threadpool(find_own, interface_id, get_scoped_user_id(request))
        with _http_errors():
            from agno.os.interfaces.slack.provisioning import verify_slack_bot_token

            credentials.require_encryption_ready()
            bot_token = body.bot_token.get_secret_value()
            workspace = await verify_slack_bot_token(bot_token)
            await run_in_threadpool(
                credentials.save_credentials,
                interface_id,
                {**workspace, "bot_token": bot_token, "signing_secret": body.signing_secret.get_secret_value()},
            )
            await run_in_threadpool(require_not_deleted, interface_id)
            return await run_in_threadpool(respond, row)

    @router.delete(
        "/interfaces/{interface_id}/credentials",
        status_code=204,
        dependencies=write,
        operation_id="delete_interface_credentials",
        summary="Disconnect Interface",
        description="Delete the stored credentials and keep the interface. The app stays in Slack until you delete it there.",
    )
    async def delete_credentials(request: Request, interface_id: str) -> None:
        user_id = get_scoped_user_id(request)

        def disconnect() -> None:
            find_own(interface_id, user_id)
            credentials.disconnect(interface_id)

        with _http_errors():
            await run_in_threadpool(disconnect)
        runtime.stop_interface(interface_id)

    return router


def _result_page(title: str, detail: str, status_code: int = 200) -> HTMLResponse:
    """What the browser shows when Slack sends it back. The page is outside the AgentOS UI, so it only says what happened."""
    title, detail = html.escape(title), html.escape(detail)
    return HTMLResponse(
        f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>{title}</title>
<style>body {{ margin: 4rem 1.5rem; font-family: system-ui, sans-serif; text-align: center; }}</style>
</head><body><h1>{title}</h1><p>{detail}</p></body></html>""",
        status_code=status_code,
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


def get_interface_webhooks_router(runtime: InterfaceRuntime) -> APIRouter:
    """The URLs Slack calls. They take no AgentOS login: the runtime checks Slack's signature, the callback its state."""
    router = APIRouter(tags=["Interfaces"], include_in_schema=False)

    @router.post("/hooks/slack/{interface_id}/events")
    @router.post("/hooks/slack/{interface_id}/interactions")
    async def slack_webhook(interface_id: str, request: Request) -> Response:
        return await runtime.handle_slack_webhook(interface_id, request)

    @router.get(SLACK_OAUTH_CALLBACK_PATH)
    async def slack_oauth_callback(code: str = "", state: str = "", error: str = "") -> HTMLResponse:
        failed = "Slack is not connected"
        if error:
            return _result_page(failed, "The install was cancelled in Slack. Start it again from AgentOS.", 400)
        try:
            from agno.os.interfaces.slack.provisioning import complete_slack_oauth

            workspace = await complete_slack_oauth(runtime.credentials, code, state)
        except HTTPException as e:
            return _result_page(failed, e.detail, e.status_code)
        except (CredentialStoreError, ImportError) as e:
            log_error(f"Slack OAuth callback failed: {e}")
            return _result_page(failed, "The bot token could not be stored. See the AgentOS log.", 500)
        name = workspace["workspace_name"] or "Your workspace"
        return _result_page("Slack is connected", f"{name} is connected. Close this page and go back to AgentOS.")

    return router
