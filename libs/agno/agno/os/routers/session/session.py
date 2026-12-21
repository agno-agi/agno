import logging
import time
from typing import Any, Dict, List, Optional, Set, Union, cast
from uuid import uuid4

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Request

from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.db.schemas.scheduler import strip_reserved_run_metadata
from agno.db.utils import deserialize_session_by_type, resolve_session_type
from agno.exceptions import AgnoError
from agno.media.storage.base import AsyncMediaStorage, MediaStorage
from agno.os.auth import get_auth_token_from_request, get_authentication_dependency
from agno.os.middleware.user_scope import (
    caller_is_admin,
    enforce_owner_on_entity,
    get_scoped_user_id,
    resolve_db_and_scope,
)
from agno.os.routers.session.schemas import SESSION_FILTER_SCHEMA, SessionSearchRequest
from agno.os.routers.traces.schemas import FilterSchemaResponse
from agno.os.schema import (
    AgentSessionDetailSchema,
    BadRequestResponse,
    CompactionSchema,
    CreateSessionRequest,
    DeleteSessionRequest,
    InternalServerErrorResponse,
    NotFoundResponse,
    PaginatedResponse,
    PaginationInfo,
    RunSchema,
    RunsPage,
    RunsPageInfo,
    SessionRunPreviewSchema,
    SessionSchema,
    ShareSessionRequest,
    SortOrder,
    TeamRunSchema,
    TeamSessionDetailSchema,
    UnauthenticatedResponse,
    UpdateSessionRequest,
    ValidationErrorResponse,
    WorkflowRunSchema,
    WorkflowSessionDetailSchema,
)
from agno.os.services.sessions import (
    InvalidRunCursorError,
    SessionNotFoundError,
    get_session_compactions,
    get_session_runs_window,
    get_sessions_page,
    run_status_matches,
    search_sessions_page,
)
from agno.os.services.sessions import get_session_runs as get_session_runs_from_service
from agno.os.settings import AgnoAPISettings
from agno.os.utils import AgnoHTTPException
from agno.remote.base import RemoteDb
from agno.session import AgentSession, Session, TeamSession, WorkflowSession
from agno.session.sharing import ashare_session, can_read_session, keep_sharing, without_sharing
from agno.utils.log import log_debug
from agno.utils.media_offload import adelete_media_keys, session_media_keys


async def _member_read_scope(
    db: Any, session_id: str, session_type: Optional[SessionType], user_id: Optional[str]
) -> Optional[str]:
    """Read scope for one session: unscoped when the caller is a member of a shared agent session."""
    from agno.agents._storage import _off_loop
    from agno.session.sharing import can_read_session

    if user_id is None or isinstance(db, RemoteDb) or session_type not in (None, SessionType.AGENT):
        return user_id
    # Only the owner and the member list are needed, so the runs stay unloaded; a sync database
    # is read off the event loop, unless its connections belong to this thread (in-memory SQLite).
    if isinstance(db, AsyncBaseDb):
        row = await db.get_session(
            session_id=session_id, session_type=SessionType.AGENT, deserialize=False, runs_limit=1
        )
    else:
        row = await _off_loop(
            db, db.get_session, session_id=session_id, session_type=SessionType.AGENT, deserialize=False, runs_limit=1
        )
    if row and can_read_session(row, user_id):
        return None
    return user_id


logger = logging.getLogger(__name__)


def get_session_router(
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]],
    settings: AgnoAPISettings = AgnoAPISettings(),
    media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
) -> APIRouter:
    """Create session router with comprehensive OpenAPI documentation for session management endpoints."""
    session_router = APIRouter(
        dependencies=[Depends(get_authentication_dependency(settings))],
        tags=["Sessions"],
        responses={
            400: {"description": "Bad Request", "model": BadRequestResponse},
            401: {"description": "Unauthorized", "model": UnauthenticatedResponse},
            404: {"description": "Not Found", "model": NotFoundResponse},
            422: {"description": "Validation Error", "model": ValidationErrorResponse},
            500: {"description": "Internal Server Error", "model": InternalServerErrorResponse},
        },
    )
    return attach_routes(router=session_router, dbs=dbs, media_storage=media_storage)


def attach_routes(
    router: APIRouter,
    dbs: dict[str, list[Union[BaseDb, AsyncBaseDb, RemoteDb]]],
    media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
) -> APIRouter:
    async def _collect_media_keys(db: Any, session_ids: List[str], user_id: Optional[str]) -> List[str]:
        """Storage keys held by these sessions, read before the rows that name them are gone."""
        if media_storage is None:
            return []
        keys: List[str] = []
        for session_id in session_ids:
            get_kwargs: Dict[str, Any] = {"session_id": session_id, "user_id": user_id}
            try:
                if isinstance(db, AsyncBaseDb):
                    session = await db.get_session(**get_kwargs)
                else:
                    session = db.get_session(**get_kwargs)
            except Exception as e:
                logger.warning(f"Could not read session {session_id} for media deletion: {e}")
                continue
            # Scoped to the session it was read from: another session's reference is not ours to delete.
            keys.extend(session_media_keys(session, [session_id], media_storage))
        return keys

    async def _delete_media_keys(keys: List[str]) -> None:
        """Best-effort: the rows are already gone, so a storage failure must not fail the request."""
        if not keys or media_storage is None:
            return
        await adelete_media_keys(keys, media_storage)

    @router.get(
        "/sessions",
        response_model=PaginatedResponse[SessionSchema],
        status_code=200,
        operation_id="get_sessions",
        summary="List Sessions",
        description=(
            "Retrieve paginated list of sessions with filtering and sorting options. "
            "Supports filtering by session type (agent, team, workflow), component, user, and name. "
            "Sessions represent conversation histories and execution contexts."
        ),
        response_model_exclude_none=True,
        responses={
            200: {
                "description": "Sessions retrieved successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "session_example": {
                                "summary": "Example session response",
                                "value": {
                                    "data": [
                                        {
                                            "session_id": "6f6cfbfd-9643-479a-ae47-b8f32eb4d710",
                                            "session_name": "What tools do you have?",
                                            "session_state": {},
                                            "created_at": "2025-09-05T16:02:09Z",
                                            "updated_at": "2025-09-05T16:02:09Z",
                                        }
                                    ]
                                },
                            }
                        }
                    }
                },
            },
            400: {"description": "Invalid session type or filter parameters", "model": BadRequestResponse},
            404: {"description": "Not found", "model": NotFoundResponse},
            422: {"description": "Validation error in query parameters", "model": ValidationErrorResponse},
        },
    )
    async def get_sessions(
        request: Request,
        session_type: Optional[SessionType] = Query(
            default=None,
            alias="type",
            description="Type of sessions to retrieve (agent, team, or workflow). If not provided, returns all session types.",
        ),
        component_id: Optional[str] = Query(
            default=None, description="Filter sessions by component ID (agent/team/workflow ID)"
        ),
        user_id: Optional[str] = Query(default=None, description="Filter sessions by user ID"),
        session_name: Optional[str] = Query(default=None, description="Filter sessions by name (partial match)"),
        limit: Optional[int] = Query(default=20, description="Number of sessions to return per page", ge=1),
        page: Optional[int] = Query(default=1, description="Page number for pagination", ge=1),
        sort_by: Optional[str] = Query(default="created_at", description="Field to sort sessions by"),
        sort_order: Optional[SortOrder] = Query(default=SortOrder.DESC, description="Sort order (asc or desc)"),
        db_id: Optional[str] = Query(default=None, description="Database ID to query sessions from"),
        table: Optional[str] = Query(default=None, description="The database table to use"),
    ) -> PaginatedResponse[SessionSchema]:
        try:
            db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=404, detail=f"{e}")

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await db.get_sessions(
                session_type=session_type,
                component_id=component_id,
                user_id=effective_user_id,
                session_name=session_name,
                limit=limit,
                page=page,
                sort_by=sort_by,
                sort_order=sort_order.value if sort_order else None,
                db_id=db_id,
                table=table,
                headers=headers,
            )

        # Shared with the MCP get_sessions tool: sync-db threadpool offload lives in the
        # service so neither surface blocks its event loop and the two cannot drift.
        sessions, total_count = await get_sessions_page(
            db,
            session_type=session_type,
            component_id=component_id,
            user_id=effective_user_id,
            session_name=session_name,
            limit=limit,
            page=page,
            sort_by=sort_by,
            sort_order=sort_order,
        )

        return PaginatedResponse(
            data=[SessionSchema.from_dict(session) for session in sessions],  # type: ignore
            meta=PaginationInfo(
                page=page,
                limit=limit,
                total_count=total_count,  # type: ignore
                total_pages=(total_count + limit - 1) // limit if limit is not None and limit > 0 else 0,  # type: ignore
            ),
        )

    @router.get(
        "/sessions/filter-schema",
        response_model=FilterSchemaResponse,
        operation_id="get_sessions_filter_schema",
        summary="Get Session Filter Schema",
    )
    async def get_sessions_filter_schema() -> FilterSchemaResponse:
        return SESSION_FILTER_SCHEMA

    @router.post(
        "/sessions/search",
        response_model=PaginatedResponse[SessionSchema],
        response_model_exclude_none=True,
        operation_id="search_sessions",
        summary="Search Sessions",
        description="Search session fields with nested AND/OR/NOT expressions, sorting, and pagination.",
    )
    async def search_sessions(
        request: Request,
        body: SessionSearchRequest,
        db_id: Optional[str] = Query(default=None),
        table: Optional[str] = Query(default=None),
    ) -> PaginatedResponse[SessionSchema]:
        from httpx import HTTPStatusError

        from agno.db.session_filters import normalize_session_filter

        try:
            expression = normalize_session_filter(body.filter)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid session search: {exc}") from exc
        try:
            db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table)
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=404, detail=f"{e}")
        kwargs: Dict[str, Any] = dict(
            filter_expr=expression,
            session_type=body.session_type,
            user_id=effective_user_id,
            page=body.page,
            limit=body.limit,
            sort_by=body.sort_by,
            sort_order=body.sort_order,
        )
        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            try:
                return await db.search_sessions(
                    **kwargs,
                    db_id=db_id,
                    table=table,
                    headers={"Authorization": f"Bearer {auth_token}"} if auth_token else None,
                )
            except HTTPStatusError as e:
                # Older remote servers predate this endpoint.
                if e.response.status_code in (404, 405):
                    raise HTTPException(
                        status_code=501, detail="The remote AgentOS does not support session search"
                    ) from e
                raise
        try:
            sessions, total = await search_sessions_page(db, **kwargs)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Invalid session search: {e}")
        except AgnoError as e:
            raise AgnoHTTPException(e)
        except Exception as e:
            logger.exception("Error searching sessions")
            raise HTTPException(status_code=500, detail=f"Error searching sessions: {e}")
        return PaginatedResponse(
            data=[SessionSchema.from_dict(session) for session in sessions],
            meta=PaginationInfo(
                page=body.page,
                limit=body.limit,
                total_count=total,
                total_pages=(total + body.limit - 1) // body.limit,
            ),
        )

    @router.post(
        "/sessions",
        response_model=Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema],
        status_code=201,
        operation_id="create_session",
        summary="Create New Session",
        description=(
            "Create a new empty session with optional configuration. "
            "Useful for pre-creating sessions with specific session_state, metadata, or other properties "
            "before running any agent/team/workflow interactions. "
            "The session can later be used by providing its session_id in run requests."
        ),
        response_model_exclude_none=True,
        responses={
            201: {
                "description": "Session created successfully",
                "content": {
                    "application/json": {
                        "examples": {
                            "agent_session_example": {
                                "summary": "Example created agent session",
                                "value": {
                                    "user_id": "user-123",
                                    "agent_session_id": "new-session-id",
                                    "session_id": "new-session-id",
                                    "session_name": "New Session",
                                    "session_state": {"key": "value"},
                                    "metadata": {"key": "value"},
                                    "agent_id": "agent-1",
                                    "created_at": "2025-10-21T12:00:00Z",
                                    "updated_at": "2025-10-21T12:00:00Z",
                                },
                            }
                        }
                    }
                },
            },
            400: {"description": "Invalid request parameters", "model": BadRequestResponse},
            409: {"description": "A session with the supplied session_id already exists"},
            422: {"description": "Validation error", "model": ValidationErrorResponse},
            500: {"description": "Failed to create session", "model": InternalServerErrorResponse},
        },
    )
    async def create_session(
        request: Request,
        session_type: SessionType = Query(
            default=SessionType.AGENT,
            alias="type",
            description="Type of session to create (agent, team, or workflow)",
        ),
        create_session_request: CreateSessionRequest = Body(
            default=CreateSessionRequest(), description="Session configuration data"
        ),
        db_id: Optional[str] = Query(default=None, description="Database ID to create session in"),
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        db, _ = await resolve_db_and_scope(request, dbs, db_id)

        # Session metadata merges into every run of the session and, on
        # conflicting keys, wins over call-site metadata -- so a reserved key
        # persisted here would forge a version stamp or reset the dispatch
        # lineage from a caller-writable field. Scrub it the way the run-start
        # routes and the scheduler executor already do.
        sanitized_metadata = without_sharing(strip_reserved_run_metadata(create_session_request.metadata))

        # Get user_id from request state if available (from auth middleware).
        # For non-admin scoped callers the JWT sub wins via enforce_owner below.
        user_id = create_session_request.user_id
        if hasattr(request.state, "user_id") and request.state.user_id is not None:
            user_id = request.state.user_id

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await db.create_session(
                session_type=session_type,
                session_id=create_session_request.session_id,
                session_name=create_session_request.session_name,
                session_state=create_session_request.session_state,
                metadata=sanitized_metadata,
                user_id=user_id,
                agent_id=create_session_request.agent_id,
                team_id=create_session_request.team_id,
                workflow_id=create_session_request.workflow_id,
                db_id=db_id,
                headers=headers,
            )

        # Generate session_id if not provided
        session_id = create_session_request.session_id or str(uuid4())

        # A create for a client-supplied session_id that already exists is a conflict, not a
        # silent overwrite: upserting a fresh (empty) session over it drops the stored
        # runs/session_data, and on owner-guarded backends the failed upsert surfaces as a 500.
        # Mirror create_learning / schedules / service-accounts: reject with 409 and steer the
        # caller to PATCH; the stored session is never touched.
        #
        # The existence probe must not leak: session_id is a global primary key, so an
        # unscoped check would let a scoped caller distinguish "another user's session
        # exists" (409) from "free id" (201). Split the check by visibility:
        #   - owner-scoped hit  -> the informative 409 the caller is entitled to.
        #   - not in their scope but the id is taken globally -> a generic 409 that does
        #     NOT confirm ownership. Same status either way, so no existence oracle, and
        #     the global-integrity guard (no overwrite / 500) still holds.
        # For admins / isolation-off, scoped_user_id is None and both checks collapse to
        # the original unscoped behaviour.
        if create_session_request.session_id is not None:
            scoped_user_id = get_scoped_user_id(request)

            async def _get(uid: Optional[str]):
                if isinstance(db, AsyncBaseDb):
                    return await db.get_session(
                        session_id=session_id, session_type=session_type, user_id=uid, deserialize=False
                    )
                return db.get_session(session_id=session_id, session_type=session_type, user_id=uid, deserialize=False)

            try:
                owned_session = await _get(scoped_user_id)
            except AgnoError as e:
                raise AgnoHTTPException(e)
            if owned_session is not None:
                # The caller owns (or, as admin/unscoped, can see) the colliding session:
                # safe to point them at PATCH, since this reveals nothing they can't read.
                raise HTTPException(
                    status_code=409,
                    detail=f"Session with id '{session_id}' already exists. "
                    f"Use PATCH /sessions/{session_id} to update it.",
                )
            try:
                id_taken = scoped_user_id is not None and await _get(None) is not None
            except AgnoError as e:
                raise AgnoHTTPException(e)
            if id_taken:
                # The id is taken by another owner. session_id is a global primary key, so
                # the collision itself is unavoidable (as with any client-chosen unique id),
                # but the response must not confirm that the session belongs to someone else
                # or steer to a PATCH the caller can't perform. Refuse generically.
                raise HTTPException(
                    status_code=409,
                    detail="Could not create a session with the supplied session_id. "
                    "Omit session_id to have one generated, or choose a different one.",
                )

        # Prepare session_data with session_state and session_name
        session_data: dict[str, Any] = {}
        if create_session_request.session_state is not None:
            session_data["session_state"] = create_session_request.session_state
        if create_session_request.session_name is not None:
            session_data["session_name"] = create_session_request.session_name

        current_time = int(time.time())

        # Create the appropriate session type
        session: Union[AgentSession, TeamSession, WorkflowSession]
        if session_type == SessionType.AGENT:
            session = AgentSession(
                session_id=session_id,
                agent_id=create_session_request.agent_id,
                user_id=user_id,
                session_data=session_data if session_data else None,
                metadata=sanitized_metadata,
                created_at=current_time,
                updated_at=current_time,
            )
        elif session_type == SessionType.TEAM:
            session = TeamSession(
                session_id=session_id,
                team_id=create_session_request.team_id,
                user_id=user_id,
                session_data=session_data if session_data else None,
                metadata=sanitized_metadata,
                created_at=current_time,
                updated_at=current_time,
            )
        elif session_type == SessionType.WORKFLOW:
            session = WorkflowSession(
                session_id=session_id,
                workflow_id=create_session_request.workflow_id,
                user_id=user_id,
                session_data=session_data if session_data else None,
                metadata=sanitized_metadata,
                created_at=current_time,
                updated_at=current_time,
            )
        else:
            raise HTTPException(status_code=400, detail=f"Invalid session type: {session_type}")

        # For non-admin scoped callers force user_id from the JWT to prevent
        # spoofed user_id payloads being written under another user.
        enforce_owner_on_entity(request, session, kind="session")

        # Upsert the session to the database
        try:
            if isinstance(db, AsyncBaseDb):
                db = cast(AsyncBaseDb, db)
                created_session = await db.upsert_session(session, deserialize=True)
            else:
                created_session = db.upsert_session(session, deserialize=True)

            if not created_session:
                raise HTTPException(status_code=500, detail="Failed to create session")

            # Return appropriate schema based on session type
            if session_type == SessionType.AGENT:
                return AgentSessionDetailSchema.from_session(created_session)  # type: ignore
            elif session_type == SessionType.TEAM:
                return TeamSessionDetailSchema.from_session(created_session)  # type: ignore
            else:
                return WorkflowSessionDetailSchema.from_session(created_session)  # type: ignore
        except AgnoError as e:
            raise AgnoHTTPException(e)
        except Exception as e:
            logger.exception("Error creating session")
            raise HTTPException(status_code=500, detail=f"Failed to create session: {str(e)}")

    @router.get(
        "/sessions/{session_id}",
        response_model=Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema],
        status_code=200,
        operation_id="get_session_by_id",
        summary="Get Session by ID",
        description=(
            "Retrieve detailed information about a specific session including metadata, configuration, "
            "and run history. Response schema varies based on session type (agent, team, or workflow)."
        ),
        response_model_exclude_none=True,
        responses={
            200: {
                "description": "Session details retrieved successfully",
                "content": {
                    "application/json": {
                        "examples": {
                            "agent_session_example": {
                                "summary": "Example agent session response",
                                "value": {
                                    "user_id": "123",
                                    "agent_session_id": "6f6cfbfd-9643-479a-ae47-b8f32eb4d710",
                                    "session_id": "6f6cfbfd-9643-479a-ae47-b8f32eb4d710",
                                    "session_name": "What tools do you have?",
                                    "session_summary": {
                                        "summary": "The user and assistant engaged in a conversation about the tools the agent has available.",
                                        "updated_at": "2025-09-05T18:02:12.269392",
                                    },
                                    "session_state": {},
                                    "agent_id": "basic-agent",
                                    "total_tokens": 160,
                                    "agent_data": {
                                        "name": "Basic Agent",
                                        "agent_id": "basic-agent",
                                        "model": {"provider": "OpenAI", "name": "OpenAIChat", "id": "gpt-4o"},
                                    },
                                    "metrics": {
                                        "input_tokens": 134,
                                        "output_tokens": 26,
                                        "total_tokens": 160,
                                        "audio_input_tokens": 0,
                                        "audio_output_tokens": 0,
                                        "audio_total_tokens": 0,
                                        "cache_read_tokens": 0,
                                        "cache_write_tokens": 0,
                                        "reasoning_tokens": 0,
                                        "timer": None,
                                        "time_to_first_token": None,
                                        "duration": None,
                                        "provider_metrics": None,
                                        "additional_metrics": None,
                                    },
                                    "chat_history": [
                                        {
                                            "content": "<additional_information>\n- Use markdown to format your answers.\n- The current time is 2025-09-05 18:02:09.171627.\n</additional_information>\n\nYou have access to memories from previous interactions with the user that you can use:\n\n<memories_from_previous_interactions>\n- User really likes Digimon and Japan.\n- User really likes Japan.\n- User likes coffee.\n</memories_from_previous_interactions>\n\nNote: this information is from previous interactions and may be updated in this conversation. You should always prefer information from this conversation over the past memories.",
                                            "from_history": False,
                                            "stop_after_tool_call": False,
                                            "role": "system",
                                            "created_at": 1757088129,
                                        },
                                        {
                                            "content": "What tools do you have?",
                                            "from_history": False,
                                            "stop_after_tool_call": False,
                                            "role": "user",
                                            "created_at": 1757088129,
                                        },
                                        {
                                            "content": "I don't have access to external tools or the internet. However, I can assist you with a wide range of topics by providing information, answering questions, and offering suggestions based on the knowledge I've been trained on. If there's anything specific you need help with, feel free to ask!",
                                            "from_history": False,
                                            "stop_after_tool_call": False,
                                            "role": "assistant",
                                            "metrics": {"input_tokens": 134, "output_tokens": 26, "total_tokens": 160},
                                            "created_at": 1757088129,
                                        },
                                    ],
                                    "created_at": "2025-09-05T16:02:09Z",
                                    "updated_at": "2025-09-05T16:02:09Z",
                                },
                            }
                        }
                    }
                },
            },
            404: {"description": "Session not found", "model": NotFoundResponse},
            422: {"description": "Invalid session type", "model": ValidationErrorResponse},
        },
    )
    async def get_session_by_id(
        request: Request,
        session_id: str = Path(description="Session ID to retrieve"),
        session_type: Optional[SessionType] = Query(
            default=None,
            description="Session type (agent, team, or workflow). If not provided, auto-detected from session data.",
            alias="type",
        ),
        user_id: Optional[str] = Query(default=None, description="User ID to query session from"),
        db_id: Optional[str] = Query(default=None, description="Database ID to query session from"),
        table: Optional[str] = Query(default=None, description="Table to query session from"),
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)
        effective_user_id = await _member_read_scope(db, session_id, session_type, effective_user_id)

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await db.get_session(
                session_id=session_id,
                session_type=session_type,
                user_id=effective_user_id,
                db_id=db_id,
                table=table,
                headers=headers,
            )

        session: Optional[Union[AgentSession, TeamSession, WorkflowSession, Session]] = None
        if session_type is None:
            session_type, raw = await resolve_session_type(db, session_id, session_type, effective_user_id)
            if session_type is None:
                raise HTTPException(status_code=404, detail=f"Session with id '{session_id}' not found")
            session = deserialize_session_by_type(raw if isinstance(raw, dict) else {})
        else:
            if isinstance(db, AsyncBaseDb):
                db = cast(AsyncBaseDb, db)
                session = await db.get_session(
                    session_id=session_id, session_type=session_type, user_id=effective_user_id
                )  # type: ignore
            else:
                session = db.get_session(session_id=session_id, session_type=session_type, user_id=effective_user_id)  # type: ignore

        if not session:
            raise HTTPException(
                status_code=404, detail=f"{session_type.value.title()} Session with id '{session_id}' not found"
            )

        if session_type == SessionType.AGENT:
            return AgentSessionDetailSchema.from_session(session)  # type: ignore
        elif session_type == SessionType.TEAM:
            return TeamSessionDetailSchema.from_session(session)  # type: ignore
        else:
            return WorkflowSessionDetailSchema.from_session(session)  # type: ignore

    def _parse_status_filter(status: Optional[List[str]]) -> Optional[Set[str]]:
        from agno.run.base import RunStatus

        if not status:
            return None
        valid = {member.value for member in RunStatus}
        wanted_statuses = {value.upper() for value in status}
        unknown = sorted(wanted_statuses - valid)
        if unknown:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid status value(s) {unknown}; expected one of {sorted(valid)}",
            )
        return wanted_statuses

    async def _fetch_session_runs(
        request: Request,
        session_id: str,
        session_type: Optional[SessionType],
        user_id: Optional[str],
        created_after: Optional[int],
        created_before: Optional[int],
        status: Optional[List[str]],
        db_id: Optional[str],
        table: Optional[str],
    ) -> List[Any]:
        wanted_statuses = _parse_status_filter(status)
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)
        effective_user_id = await _member_read_scope(db, session_id, session_type, effective_user_id)

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            # No limit is passed, so the remote returns every run as a list.
            remote_runs = await db.get_session_runs(
                session_id=session_id,
                session_type=session_type,
                user_id=effective_user_id,
                created_after=created_after,
                created_before=created_before,
                db_id=db_id,
                table=table,
                headers=headers,
            )
            runs = remote_runs if isinstance(remote_runs, list) else remote_runs.data
        else:
            # Shared with the MCP get_session_runs tool: auto-detection, timestamp
            # filtering, per-run classification, and sync-db threadpool offload all
            # live in the service so the two surfaces cannot drift.
            try:
                runs = await get_session_runs_from_service(
                    db,
                    session_id=session_id,
                    session_type=session_type,
                    user_id=effective_user_id,
                    created_after=created_after,
                    created_before=created_before,
                )
            except SessionNotFoundError:
                raise HTTPException(status_code=404, detail=f"Session with ID {session_id} not found")

        # Status filter runs AFTER the fetch, identically for both sources: a
        # RemoteDb cannot be assumed to understand the new param, and a session's
        # run list is bounded.
        if wanted_statuses is not None:
            runs = [r for r in runs if run_status_matches(getattr(r, "status", None), wanted_statuses)]
        return runs

    @router.get(
        "/sessions/{session_id}/runs",
        response_model=Union[
            RunsPage[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]],
            List[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]],
        ],
        status_code=200,
        operation_id="get_session_runs",
        summary="Get Session Runs",
        description=(
            "Retrieve the runs (executions) for a specific session with optional timestamp and "
            "status filtering. Repeat the status param to match any of several (case-insensitive; "
            "e.g. status=PENDING&status=RUNNING&status=PAUSED is the live set a queue tray shows). "
            "By default all runs are returned as a list. Pass 'limit' to receive a cursor-paginated "
            "response instead: the newest 'limit' runs, or those before 'before_run_index' or after "
            "'after_run_index'. Pages count top-level runs; member and step runs come with their parent "
            "and filters select the top-level runs. For the older page pass meta.oldest_run_index as "
            "before_run_index; for the newer page pass meta.newest_run_index as after_run_index. Runs are always in chronological order and carry their 'run_index'. "
            "Response schema varies based on session type. For lightweight entries, use "
            "GET /sessions/{session_id}/run-previews."
        ),
        response_model_exclude_none=True,
        responses={
            200: {
                "description": "Session runs retrieved successfully",
                "content": {
                    "application/json": {
                        "examples": {
                            "completed_run": {
                                "summary": "Example completed run (default list response)",
                                "value": [
                                    {
                                        "run_id": "fcdf50f0-7c32-4593-b2ef-68a558774340",
                                        "run_index": 0,
                                        "parent_run_id": "80056af0-c7a5-4d69-b6a2-c3eba9f040e0",
                                        "agent_id": "basic-agent",
                                        "user_id": "",
                                        "run_input": "Which tools do you have access to?",
                                        "content": "I don't have access to external tools or the internet. However, I can assist you with a wide range of topics by providing information, answering questions, and offering suggestions based on the knowledge I've been trained on. If there's anything specific you need help with, feel free to ask!",
                                        "run_response_format": "text",
                                        "reasoning_content": "",
                                        "metrics": {
                                            "input_tokens": 82,
                                            "output_tokens": 56,
                                            "total_tokens": 138,
                                            "time_to_first_token": 0.047505500027909875,
                                            "duration": 4.840060166025069,
                                        },
                                        "messages": [
                                            {
                                                "content": "<additional_information>\n- Use markdown to format your answers.\n- The current time is 2025-09-08 17:52:10.101003.\n</additional_information>\n\nYou have the capability to retain memories from previous interactions with the user, but have not had any interactions with the user yet.",
                                                "from_history": False,
                                                "stop_after_tool_call": False,
                                                "role": "system",
                                                "created_at": 1757346730,
                                            },
                                            {
                                                "content": "Which tools do you have access to?",
                                                "from_history": False,
                                                "stop_after_tool_call": False,
                                                "role": "user",
                                                "created_at": 1757346730,
                                            },
                                            {
                                                "content": "I don't have access to external tools or the internet. However, I can assist you with a wide range of topics by providing information, answering questions, and offering suggestions based on the knowledge I've been trained on. If there's anything specific you need help with, feel free to ask!",
                                                "from_history": False,
                                                "stop_after_tool_call": False,
                                                "role": "assistant",
                                                "metrics": {
                                                    "input_tokens": 82,
                                                    "output_tokens": 56,
                                                    "total_tokens": 138,
                                                },
                                                "created_at": 1757346730,
                                            },
                                        ],
                                        "tools": None,
                                        "events": [
                                            {
                                                "created_at": 1757346730,
                                                "event": "RunStarted",
                                                "agent_id": "basic-agent",
                                                "agent_name": "Basic Agent",
                                                "run_id": "fcdf50f0-7c32-4593-b2ef-68a558774340",
                                                "session_id": "80056af0-c7a5-4d69-b6a2-c3eba9f040e0",
                                                "model": "gpt-4o",
                                                "model_provider": "OpenAI",
                                            },
                                            {
                                                "created_at": 1757346733,
                                                "event": "MemoryUpdateStarted",
                                                "agent_id": "basic-agent",
                                                "agent_name": "Basic Agent",
                                                "run_id": "fcdf50f0-7c32-4593-b2ef-68a558774340",
                                                "session_id": "80056af0-c7a5-4d69-b6a2-c3eba9f040e0",
                                            },
                                            {
                                                "created_at": 1757346734,
                                                "event": "MemoryUpdateCompleted",
                                                "agent_id": "basic-agent",
                                                "agent_name": "Basic Agent",
                                                "run_id": "fcdf50f0-7c32-4593-b2ef-68a558774340",
                                                "session_id": "80056af0-c7a5-4d69-b6a2-c3eba9f040e0",
                                            },
                                            {
                                                "created_at": 1757346734,
                                                "event": "RunCompleted",
                                                "agent_id": "basic-agent",
                                                "agent_name": "Basic Agent",
                                                "run_id": "fcdf50f0-7c32-4593-b2ef-68a558774340",
                                                "session_id": "80056af0-c7a5-4d69-b6a2-c3eba9f040e0",
                                                "content": "I don't have access to external tools or the internet. However, I can assist you with a wide range of topics by providing information, answering questions, and offering suggestions based on the knowledge I've been trained on. If there's anything specific you need help with, feel free to ask!",
                                                "content_type": "str",
                                                "metrics": {
                                                    "input_tokens": 82,
                                                    "output_tokens": 56,
                                                    "total_tokens": 138,
                                                    "time_to_first_token": 0.047505500027909875,
                                                    "duration": 4.840060166025069,
                                                },
                                            },
                                        ],
                                        "created_at": "2025-09-08T15:52:10Z",
                                    }
                                ],
                            }
                        }
                    }
                },
            },
            404: {"description": "Session not found", "model": NotFoundResponse},
            422: {"description": "Invalid session type or pagination parameters", "model": ValidationErrorResponse},
        },
    )
    async def get_session_runs(
        request: Request,
        session_id: str = Path(description="Session ID to get runs from"),
        session_type: Optional[SessionType] = Query(
            default=None,
            description="Session type (agent, team, or workflow). If not provided, auto-detected from session data.",
            alias="type",
        ),
        user_id: Optional[str] = Query(default=None, description="User ID to query runs from"),
        created_after: Optional[int] = Query(
            default=None,
            description="Filter runs created after this Unix timestamp (epoch time in seconds)",
        ),
        created_before: Optional[int] = Query(
            default=None,
            description="Filter runs created before this Unix timestamp (epoch time in seconds)",
        ),
        status: Optional[List[str]] = Query(
            default=None,
            description="Status filter; repeatable to match any of several, case-insensitive "
            "(PENDING, RUNNING, PAUSED, COMPLETED, CANCELLED, ERROR, REGENERATED)",
        ),
        limit: Optional[int] = Query(
            default=None,
            description="Maximum number of runs to return. Providing this returns a cursor-paginated response.",
            ge=1,
        ),
        before_run_index: Optional[int] = Query(
            default=None,
            description="Return the newest runs with a run_index below this value. Requires 'limit'.",
            ge=0,
        ),
        after_run_index: Optional[int] = Query(
            default=None,
            description="Return the oldest runs with a run_index above this value. Requires 'limit'.",
            ge=0,
        ),
        db_id: Optional[str] = Query(default=None, description="Database ID to query runs from"),
        table: Optional[str] = Query(default=None, description="Table to query runs from"),
    ) -> Union[
        RunsPage[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]],
        List[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]],
    ]:
        if limit is None and (before_run_index is not None or after_run_index is not None):
            raise HTTPException(status_code=422, detail="before_run_index and after_run_index require limit")

        if limit is None:
            runs = await _fetch_session_runs(
                request, session_id, session_type, user_id, created_after, created_before, status, db_id, table
            )
            return cast(List[Union[RunSchema, TeamRunSchema, WorkflowRunSchema]], runs)

        wanted_statuses = _parse_status_filter(status)
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await db.get_session_runs(
                session_id=session_id,
                session_type=session_type,
                user_id=effective_user_id,
                created_after=created_after,
                created_before=created_before,
                db_id=db_id,
                table=table,
                headers=headers,
                status=status,
                limit=limit,
                before_run_index=before_run_index,
                after_run_index=after_run_index,
            )

        try:
            page = await get_session_runs_window(
                db,
                session_id=session_id,
                limit=limit,
                before_run_index=before_run_index,
                after_run_index=after_run_index,
                session_type=session_type,
                user_id=effective_user_id,
                created_after=created_after,
                created_before=created_before,
                statuses=wanted_statuses,
            )
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail=f"Session with ID {session_id} not found")
        except InvalidRunCursorError as e:
            raise HTTPException(status_code=422, detail=str(e))

        return RunsPage(
            data=page.runs,
            meta=RunsPageInfo(
                limit=limit,
                total_count=page.total_count,
                has_more=page.has_more,
                oldest_run_index=page.oldest_run_index,
                newest_run_index=page.newest_run_index,
            ),
        )

    @router.get(
        "/sessions/{session_id}/compactions",
        response_model=List[CompactionSchema],
        status_code=200,
        operation_id="get_session_compactions",
        summary="Get Session Compactions",
        description=(
            "Every compaction of a session, newest first: how many messages each replaced and the context "
            "size before and after. A compaction a run made on its own context carries that run's 'run_id'. "
            "A manual one was made by no run and carries none, so place it in the conversation by "
            "'created_at'. 'owner_id' is the agent or team whose conversation was compacted: a team session "
            "holds the team leader's compactions and those of its members, and 'owner_id' in the query keeps "
            "only one owner's. The summary text and the archived messages are not returned. Returns an empty "
            "list when the database does not store compaction records."
        ),
        response_model_exclude_none=True,
        responses={
            404: {"description": "Session not found", "model": NotFoundResponse},
            422: {"description": "Invalid session type", "model": ValidationErrorResponse},
        },
    )
    async def get_session_compactions_endpoint(
        request: Request,
        session_id: str = Path(description="Session ID to get compactions from"),
        session_type: Optional[SessionType] = Query(
            default=None,
            description="Session type (agent, team, or workflow). If not provided, auto-detected from session data.",
            alias="type",
        ),
        user_id: Optional[str] = Query(default=None, description="User ID to query compactions from"),
        owner_id: Optional[str] = Query(
            default=None,
            description="Only the compactions of this agent or team, for a team session that also holds its members'",
        ),
        db_id: Optional[str] = Query(default=None, description="Database ID to query compactions from"),
        table: Optional[str] = Query(default=None, description="Table to query the session from"),
    ) -> List[CompactionSchema]:
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)
        effective_user_id = await _member_read_scope(db, session_id, session_type, effective_user_id)
        # A remote AgentOS is not asked: it may predate this route
        if isinstance(db, RemoteDb):
            return []
        try:
            return await get_session_compactions(
                db, session_id=session_id, session_type=session_type, user_id=effective_user_id, owner_id=owner_id
            )
        except SessionNotFoundError:
            raise HTTPException(status_code=404, detail=f"Session with ID {session_id} not found")

    @router.get(
        "/sessions/{session_id}/run-previews",
        response_model=List[SessionRunPreviewSchema],
        status_code=200,
        operation_id="get_session_run_previews",
        summary="Get Session Run Previews",
        description=(
            "Lightweight listing of a session's runs for polling clients such as a queue tray: ids, "
            "status, timestamps and truncated input/output previews, without messages, events, media "
            "or metrics. Accepts the same filters as GET /sessions/{session_id}/runs."
        ),
        response_model_exclude_none=True,
        responses={
            404: {"description": "Session not found", "model": NotFoundResponse},
            422: {"description": "Invalid session type", "model": ValidationErrorResponse},
        },
    )
    async def get_session_run_previews(
        request: Request,
        session_id: str = Path(description="Session ID to get runs from"),
        session_type: Optional[SessionType] = Query(
            default=None,
            description="Session type (agent, team, or workflow). If not provided, auto-detected from session data.",
            alias="type",
        ),
        user_id: Optional[str] = Query(default=None, description="User ID to query runs from"),
        created_after: Optional[int] = Query(
            default=None,
            description="Filter runs created after this Unix timestamp (epoch time in seconds)",
        ),
        created_before: Optional[int] = Query(
            default=None,
            description="Filter runs created before this Unix timestamp (epoch time in seconds)",
        ),
        status: Optional[List[str]] = Query(
            default=None,
            description="Status filter; repeatable to match any of several, case-insensitive "
            "(PENDING, RUNNING, PAUSED, COMPLETED, CANCELLED, ERROR, REGENERATED)",
        ),
        db_id: Optional[str] = Query(default=None, description="Database ID to query runs from"),
        table: Optional[str] = Query(default=None, description="Table to query runs from"),
    ) -> List[SessionRunPreviewSchema]:
        runs = await _fetch_session_runs(
            request, session_id, session_type, user_id, created_after, created_before, status, db_id, table
        )
        return [SessionRunPreviewSchema.from_run(r) for r in runs]

    @router.get(
        "/sessions/{session_id}/runs/{run_id}",
        response_model=Union[RunSchema, TeamRunSchema, WorkflowRunSchema],
        status_code=200,
        operation_id="get_session_run",
        summary="Get Run by ID",
        description=(
            "Retrieve a specific run by its ID from a session. Response schema varies based on the "
            "run type (agent run, team run, or workflow run)."
        ),
        responses={
            200: {
                "description": "Run retrieved successfully",
                "content": {
                    "application/json": {
                        "examples": {
                            "agent_run": {
                                "summary": "Example agent run",
                                "value": {
                                    "run_id": "fcdf50f0-7c32-4593-b2ef-68a558774340",
                                    "parent_run_id": "80056af0-c7a5-4d69-b6a2-c3eba9f040e0",
                                    "agent_id": "basic-agent",
                                    "user_id": "user_123",
                                    "run_input": "Which tools do you have access to?",
                                    "content": "I don't have access to external tools.",
                                    "created_at": 1728499200,
                                },
                            }
                        }
                    }
                },
            },
            404: {"description": "Session or run not found", "model": NotFoundResponse},
            422: {"description": "Invalid session type", "model": ValidationErrorResponse},
        },
    )
    async def get_session_run(
        request: Request,
        session_id: str = Path(description="Session ID to get run from"),
        run_id: str = Path(description="Run ID to retrieve"),
        session_type: Optional[SessionType] = Query(
            default=None,
            description="Session type (agent, team, or workflow). If not provided, the run type is inferred from the run's own fields.",
            alias="type",
        ),
        user_id: Optional[str] = Query(default=None, description="User ID to query run from"),
        db_id: Optional[str] = Query(default=None, description="Database ID to query run from"),
        table: Optional[str] = Query(default=None, description="Table to query run from"),
    ) -> Union[RunSchema, TeamRunSchema, WorkflowRunSchema]:
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)
        effective_user_id = await _member_read_scope(db, session_id, session_type, effective_user_id)

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await db.get_session_run(
                session_id=session_id,
                run_id=run_id,
                session_type=session_type,
                user_id=effective_user_id,
                db_id=db_id,
                table=table,
                headers=headers,
            )

        if isinstance(db, AsyncBaseDb):
            db = cast(AsyncBaseDb, db)
            session = await db.get_session(
                session_id=session_id,
                session_type=session_type,
                user_id=effective_user_id,
                deserialize=False,
            )
        else:
            session = db.get_session(
                session_id=session_id,
                session_type=session_type,
                user_id=effective_user_id,
                deserialize=False,
            )

        if not session:
            raise HTTPException(status_code=404, detail=f"Session with ID {session_id} not found")

        runs = session.get("runs")  # type: ignore
        if not runs:
            raise HTTPException(status_code=404, detail=f"Session with ID {session_id} has no runs")

        # Find the specific run
        # TODO: Move this filtering into the DB layer
        target_run = None
        target_run_index = None
        for run_index, run in enumerate(runs):
            if run.get("run_id") == run_id:
                target_run = run
                target_run_index = run_index
                break

        if not target_run:
            raise HTTPException(status_code=404, detail=f"Run with ID {run_id} not found in session {session_id}")

        # Return the appropriate schema based on run type
        run_schema: Union[RunSchema, TeamRunSchema, WorkflowRunSchema]
        if target_run.get("workflow_id") is not None:
            run_schema = WorkflowRunSchema.from_dict(target_run)
        elif target_run.get("team_id") is not None:
            run_schema = TeamRunSchema.from_dict(target_run)
        else:
            run_schema = RunSchema.from_dict(target_run, session=cast(Dict[str, Any], session))
        run_schema.run_index = target_run_index
        return run_schema

    @router.delete(
        "/sessions/{session_id}",
        status_code=204,
        operation_id="delete_session",
        summary="Delete Session",
        description=(
            "Permanently delete a specific session and all its associated runs. "
            "This action cannot be undone and will remove all conversation history."
        ),
        responses={
            204: {},
            500: {"description": "Failed to delete session", "model": InternalServerErrorResponse},
        },
    )
    async def delete_session(
        request: Request,
        session_id: str = Path(description="Session ID to delete"),
        user_id: Optional[str] = Query(default=None, description="User ID to scope deletion to"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use for deletion"),
        table: Optional[str] = Query(default=None, description="Table to use for deletion"),
        delete_media: bool = Query(
            default=False, description="Also delete the session's offloaded media from media storage"
        ),
    ) -> None:
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)

        if delete_media and media_storage is None:
            raise HTTPException(status_code=503, detail="Media storage is not configured on AgentOS")
        if delete_media and isinstance(db, RemoteDb):
            # The remote owns the rows that name the objects, so the keys cannot be read here.
            raise HTTPException(status_code=501, detail="Media deletion is not supported for remote databases")

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            await db.delete_session(
                session_id=session_id, db_id=db_id, table=table, headers=headers, user_id=effective_user_id
            )
            return

        # For non-admin scoped callers ``effective_user_id`` is the JWT sub;
        # for admins / unscoped callers it falls back to the query param.
        local_kwargs: Dict[str, Any] = {"session_id": session_id, "user_id": effective_user_id}

        if not delete_media and media_storage is not None:
            log_debug("delete_media=False, keeping any offloaded media, pass delete_media=True to delete it too")

        media_keys = await _collect_media_keys(db, [session_id], effective_user_id) if delete_media else []

        if isinstance(db, AsyncBaseDb):
            db = cast(AsyncBaseDb, db)
            await db.delete_session(**local_kwargs)
        else:
            db.delete_session(**local_kwargs)

        await _delete_media_keys(media_keys)

    @router.delete(
        "/sessions",
        status_code=204,
        operation_id="delete_sessions",
        summary="Delete Multiple Sessions",
        description=(
            "Delete multiple sessions by their IDs in a single operation. "
            "This action cannot be undone and will permanently remove all specified sessions and their runs."
        ),
        responses={
            204: {"description": "Sessions deleted successfully"},
            400: {
                "description": "Invalid request - session IDs and types length mismatch",
                "model": BadRequestResponse,
            },
            500: {"description": "Failed to delete sessions", "model": InternalServerErrorResponse},
        },
    )
    async def delete_sessions(
        http_request: Request,
        request: DeleteSessionRequest,
        user_id: Optional[str] = Query(default=None, description="User ID to scope deletion to"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use for deletion"),
        table: Optional[str] = Query(default=None, description="Table to use for deletion"),
        delete_media: bool = Query(
            default=False, description="Also delete the sessions' offloaded media from media storage"
        ),
    ) -> None:
        if len(request.session_ids) != len(request.session_types):
            raise HTTPException(status_code=400, detail="Session IDs and session types must have the same length")

        db, effective_user_id = await resolve_db_and_scope(http_request, dbs, db_id, table, fallback_user_id=user_id)

        if delete_media and media_storage is None:
            raise HTTPException(status_code=503, detail="Media storage is not configured on AgentOS")
        if delete_media and isinstance(db, RemoteDb):
            # The remote owns the rows that name the objects, so the keys cannot be read here.
            raise HTTPException(status_code=501, detail="Media deletion is not supported for remote databases")

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(http_request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            await db.delete_sessions(
                session_ids=request.session_ids,
                session_types=request.session_types,
                db_id=db_id,
                table=table,
                headers=headers,
                user_id=effective_user_id,
            )
            return

        # Local backends key sessions on session_id alone — session_types is
        # only used by RemoteDb's REST contract above.
        local_kwargs: Dict[str, Any] = {
            "session_ids": request.session_ids,
            "user_id": effective_user_id,
        }

        if not delete_media and media_storage is not None:
            log_debug("delete_media=False, keeping any offloaded media, pass delete_media=True to delete it too")

        media_keys = await _collect_media_keys(db, request.session_ids, effective_user_id) if delete_media else []

        if isinstance(db, AsyncBaseDb):
            db = cast(AsyncBaseDb, db)
            await db.delete_sessions(**local_kwargs)
        else:
            db.delete_sessions(**local_kwargs)

        await _delete_media_keys(media_keys)

    @router.post(
        "/sessions/{session_id}/rename",
        response_model=Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema],
        status_code=200,
        operation_id="rename_session",
        summary="Rename Session",
        description=(
            "Update the name of an existing session. Useful for organizing and categorizing "
            "sessions with meaningful names for better identification and management."
        ),
        responses={
            200: {
                "description": "Session renamed successfully",
                "content": {
                    "application/json": {
                        "examples": {
                            "agent_session_example": {
                                "summary": "Example agent session response",
                                "value": {
                                    "user_id": "123",
                                    "agent_session_id": "6f6cfbfd-9643-479a-ae47-b8f32eb4d710",
                                    "session_id": "6f6cfbfd-9643-479a-ae47-b8f32eb4d710",
                                    "session_name": "What tools do you have?",
                                    "session_summary": {
                                        "summary": "The user and assistant engaged in a conversation about the tools the agent has available.",
                                        "updated_at": "2025-09-05T18:02:12.269392",
                                    },
                                    "session_state": {},
                                    "agent_id": "basic-agent",
                                    "total_tokens": 160,
                                    "agent_data": {
                                        "name": "Basic Agent",
                                        "agent_id": "basic-agent",
                                        "model": {"provider": "OpenAI", "name": "OpenAIChat", "id": "gpt-4o"},
                                    },
                                    "metrics": {
                                        "input_tokens": 134,
                                        "output_tokens": 26,
                                        "total_tokens": 160,
                                        "audio_input_tokens": 0,
                                        "audio_output_tokens": 0,
                                        "audio_total_tokens": 0,
                                        "cache_read_tokens": 0,
                                        "cache_write_tokens": 0,
                                        "reasoning_tokens": 0,
                                        "timer": None,
                                        "time_to_first_token": None,
                                        "duration": None,
                                        "provider_metrics": None,
                                        "additional_metrics": None,
                                    },
                                    "chat_history": [
                                        {
                                            "content": "<additional_information>\n- Use markdown to format your answers.\n- The current time is 2025-09-05 18:02:09.171627.\n</additional_information>\n\nYou have access to memories from previous interactions with the user that you can use:\n\n<memories_from_previous_interactions>\n- User really likes Digimon and Japan.\n- User really likes Japan.\n- User likes coffee.\n</memories_from_previous_interactions>\n\nNote: this information is from previous interactions and may be updated in this conversation. You should always prefer information from this conversation over the past memories.",
                                            "from_history": False,
                                            "stop_after_tool_call": False,
                                            "role": "system",
                                            "created_at": 1757088129,
                                        },
                                        {
                                            "content": "What tools do you have?",
                                            "from_history": False,
                                            "stop_after_tool_call": False,
                                            "role": "user",
                                            "created_at": 1757088129,
                                        },
                                        {
                                            "content": "I don't have access to external tools or the internet. However, I can assist you with a wide range of topics by providing information, answering questions, and offering suggestions based on the knowledge I've been trained on. If there's anything specific you need help with, feel free to ask!",
                                            "from_history": False,
                                            "stop_after_tool_call": False,
                                            "role": "assistant",
                                            "metrics": {"input_tokens": 134, "output_tokens": 26, "total_tokens": 160},
                                            "created_at": 1757088129,
                                        },
                                    ],
                                    "created_at": "2025-09-05T16:02:09Z",
                                    "updated_at": "2025-09-05T16:02:09Z",
                                },
                            }
                        }
                    }
                },
            },
            400: {"description": "Invalid session name", "model": BadRequestResponse},
            404: {"description": "Session not found", "model": NotFoundResponse},
            422: {"description": "Invalid session type or validation error", "model": ValidationErrorResponse},
        },
    )
    async def rename_session(
        request: Request,
        session_id: str = Path(description="Session ID to rename"),
        session_type: Optional[SessionType] = Query(
            default=None,
            description="Session type (agent, team, or workflow). If not provided, auto-detected from session data.",
            alias="type",
        ),
        session_name: str = Body(embed=True, description="New name for the session"),
        user_id: Optional[str] = Query(default=None, description="User ID to scope rename to"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use for rename operation"),
        table: Optional[str] = Query(default=None, description="Table to use for rename operation"),
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await db.rename_session(
                session_id=session_id,
                session_name=session_name,
                session_type=session_type,
                db_id=db_id,
                table=table,
                headers=headers,
                user_id=effective_user_id,
            )

        local_kwargs: Dict[str, Any] = {
            "session_id": session_id,
            "session_type": session_type,
            "session_name": session_name,
            "user_id": effective_user_id,
        }

        if isinstance(db, AsyncBaseDb):
            db = cast(AsyncBaseDb, db)
            session = await db.rename_session(**local_kwargs)
        else:
            session = db.rename_session(**local_kwargs)
        if not session:
            raise HTTPException(status_code=404, detail=f"Session with id '{session_id}' not found")

        if isinstance(session, AgentSession):
            return AgentSessionDetailSchema.from_session(session)
        elif isinstance(session, TeamSession):
            return TeamSessionDetailSchema.from_session(session)
        else:
            return WorkflowSessionDetailSchema.from_session(session)  # type: ignore

    @router.patch(
        "/sessions/{session_id}",
        response_model=Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema],
        status_code=200,
        operation_id="update_session",
        summary="Update Session",
        description=(
            "Update session properties such as session_name, session_state, metadata, or summary. "
            "Use this endpoint to modify the session name, update state, add metadata, or update the session summary."
        ),
        responses={
            200: {
                "description": "Session updated successfully",
                "content": {
                    "application/json": {
                        "examples": {
                            "update_summary": {
                                "summary": "Update session summary",
                                "value": {
                                    "summary": {
                                        "summary": "The user discussed project planning with the agent.",
                                        "updated_at": "2025-10-21T14:30:00Z",
                                    }
                                },
                            },
                            "update_metadata": {
                                "summary": "Update session metadata",
                                "value": {
                                    "metadata": {
                                        "tags": ["planning", "project"],
                                        "priority": "high",
                                    }
                                },
                            },
                            "update_session_name": {
                                "summary": "Update session name",
                                "value": {"session_name": "Updated Session Name"},
                            },
                            "update_session_state": {
                                "summary": "Update session state",
                                "value": {
                                    "session_state": {
                                        "step": "completed",
                                        "context": "Project planning finished",
                                        "progress": 100,
                                    }
                                },
                            },
                        }
                    }
                },
            },
            404: {"description": "Session not found", "model": NotFoundResponse},
            422: {"description": "Invalid request", "model": ValidationErrorResponse},
            500: {"description": "Failed to update session", "model": InternalServerErrorResponse},
        },
    )
    async def update_session(
        request: Request,
        session_id: str = Path(description="Session ID to update"),
        session_type: Optional[SessionType] = Query(
            default=None,
            description="Session type (agent, team, or workflow). If not provided, auto-detected from session data.",
            alias="type",
        ),
        update_data: UpdateSessionRequest = Body(description="Session update data"),
        user_id: Optional[str] = Query(default=None, description="User ID"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use for update operation"),
        table: Optional[str] = Query(default=None, description="Table to use for update operation"),
    ) -> Union[AgentSessionDetailSchema, TeamSessionDetailSchema, WorkflowSessionDetailSchema]:
        db, effective_user_id = await resolve_db_and_scope(request, dbs, db_id, table, fallback_user_id=user_id)

        # Same scrub as create_session: session metadata wins the merge into
        # every run of this session, so reserved keys never enter through it.
        sanitized_metadata = without_sharing(strip_reserved_run_metadata(update_data.metadata))

        if isinstance(db, RemoteDb):
            auth_token = get_auth_token_from_request(request)
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else None
            return await db.update_session(
                session_id=session_id,
                session_type=session_type,
                session_name=update_data.session_name,
                session_state=update_data.session_state,
                metadata=sanitized_metadata,
                summary=update_data.summary,
                user_id=effective_user_id,
                db_id=db_id,
                table=table,
                headers=headers,
            )

        if isinstance(db, AsyncBaseDb):
            db = cast(AsyncBaseDb, db)
            existing_session = await db.get_session(
                session_id=session_id,
                session_type=session_type,
                user_id=effective_user_id,
                deserialize=True,
            )
        else:
            existing_session = db.get_session(
                session_id=session_id,
                session_type=session_type,
                user_id=effective_user_id,
                deserialize=True,
            )

        if not existing_session:
            raise HTTPException(status_code=404, detail=f"Session with id '{session_id}' not found")

        # Update session properties
        if update_data.session_name is not None:
            if existing_session.session_data is None:  # type: ignore
                existing_session.session_data = {}  # type: ignore
            existing_session.session_data["session_name"] = update_data.session_name  # type: ignore

        if update_data.session_state is not None:
            if existing_session.session_data is None:  # type: ignore
                existing_session.session_data = {}  # type: ignore
            existing_session.session_data["session_state"] = update_data.session_state  # type: ignore

        if update_data.metadata is not None:
            existing_session.metadata = keep_sharing(sanitized_metadata, existing_session.metadata)  # type: ignore

        if update_data.summary is not None:
            from agno.session.summary import SessionSummary

            existing_session.summary = SessionSummary.from_dict(update_data.summary)  # type: ignore

        # Preserve ownership on write — a non-admin scoped caller cannot
        # silently re-attribute the session to another user.
        enforce_owner_on_entity(request, existing_session, kind="session")

        if isinstance(db, AsyncBaseDb):
            updated_session = await db.upsert_session(existing_session, deserialize=True)  # type: ignore
        else:
            updated_session = db.upsert_session(existing_session, deserialize=True)  # type: ignore

        if not updated_session:
            raise HTTPException(status_code=500, detail="Failed to update session")

        if isinstance(updated_session, AgentSession):
            return AgentSessionDetailSchema.from_session(updated_session)
        elif isinstance(updated_session, TeamSession):
            return TeamSessionDetailSchema.from_session(updated_session)
        else:
            return WorkflowSessionDetailSchema.from_session(updated_session)  # type: ignore

    @router.put(
        "/sessions/{session_id}/sharing",
        response_model=AgentSessionDetailSchema,
        status_code=200,
        operation_id="share_session",
        summary="Share Session",
        description=(
            "Set the users an agent session is shared with. Members can read the session and run in it; "
            "each run keeps its own user_id. Only the session owner or an admin can change sharing. "
            "An empty list unshares the session."
        ),
        responses={
            403: {"description": "Only the owner or an admin can change sharing"},
            404: {"description": "Session not found", "model": NotFoundResponse},
        },
    )
    async def share_session(
        request: Request,
        session_id: str = Path(description="Agent session ID to share"),
        share_request: ShareSessionRequest = Body(description="Members to share the session with"),
        db_id: Optional[str] = Query(default=None, description="Database ID to use"),
        table: Optional[str] = Query(default=None, description="Table to use"),
    ) -> AgentSessionDetailSchema:
        db, _ = await resolve_db_and_scope(request, dbs, db_id, table)
        if isinstance(db, RemoteDb):
            raise HTTPException(status_code=400, detail="Session sharing is not supported for remote databases")
        # Admin is the token's actual authority, never "unscoped": with auth on and isolation
        # off every caller is unscoped, so the ownership check uses the authenticated identity.
        is_admin = caller_is_admin(request)
        actor = get_scoped_user_id(request) or getattr(request.state, "user_id", None)
        if isinstance(db, AsyncBaseDb):
            existing = await db.get_session(session_id=session_id, session_type=SessionType.AGENT)
        else:
            from agno.agents._storage import _off_loop

            existing = await _off_loop(db, db.get_session, session_id=session_id, session_type=SessionType.AGENT)
        if existing is None or not (is_admin or can_read_session(existing, actor)):
            raise HTTPException(status_code=404, detail=f"Session with id '{session_id}' not found")
        try:
            shared = await ashare_session(db, session_id, share_request.members, user_id=actor, is_admin=is_admin)
        except PermissionError as e:
            raise HTTPException(status_code=403, detail=str(e))
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))
        return AgentSessionDetailSchema.from_session(shared)

    return router
