import asyncio
import contextlib
import json
from typing import TYPE_CHECKING, Any, AsyncGenerator, Dict, List, Literal, Optional, Tuple, Union
from uuid import uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import JSONResponse, StreamingResponse

from agno.db.base import BaseDb, SessionType
from agno.exceptions import (
    ComponentRehydrationError,
    InputCheckError,
    OutputCheckError,
    RunNotContinuableError,
    RunNotFoundError,
)
from agno.media import Audio, Image, Video
from agno.media import File as FileMedia
from agno.os.auth import (
    INTERNAL_SCHEDULER_USER_ID,
    get_auth_token_from_request,
    get_authentication_dependency,
    require_approval_resolved,
    require_resource_access,
)
from agno.os.checkpoints import build_run_checkpoint_snapshot, list_run_checkpoints
from agno.os.event_streams import get_event_stream
from agno.os.job_queue import (
    _new_queued_run_id,
    aaccept_queued_run,
    aattach_waiting_on,
    acontinue_after_failure,
    acontinue_via_queue,
    aedit_queued_run,
    araise_if_ticket_owns_continue,
    areport_live_ticket,
    aticket_poll_fallback,
    await_continued_leg,
    component_is_queueable,
    ensure_duplicate_matches_component,
    normalize_idempotency_key,
    payload_is_queueable,
    resolve_queue_scope,
    ticket_status_to_api,
    validate_seam_input,
)
from agno.os.middleware.user_scope import (
    SESSION_ID_REQUIRED,
    SESSION_NOT_FOUND,
    assert_session_matches_component,
    assert_session_writable,
    caller_is_admin,
    get_scoped_user_id,
    run_matches_component,
    sync_directory_from_request,
    verify_run_belongs_to_component,
    verify_run_in_session,
    verify_run_in_session_via_db,
)
from agno.os.routers.teams.schema import TeamResponse
from agno.os.schema import (
    BadRequestResponse,
    InternalServerErrorResponse,
    ListSource,
    NotFoundResponse,
    PaginatedResponse,
    StoredComponentRef,
    UnauthenticatedResponse,
    ValidationErrorResponse,
    paginate_list,
)
from agno.os.settings import AgnoAPISettings
from agno.os.steering import asteer_component_run
from agno.os.utils import (
    adraft_preview_identity,
    afinalize_continue_stream,
    allow_draft_preview,
    amark_continue_stream_running,
    astored_head_frames,
    classify_upload_file,
    factory_row_handle,
    find_factory_by_id,
    format_sse_event,
    arefuse_run_id_in_use,
    get_request_kwargs,
    get_team_by_id,
    is_form_field_omitted,
    is_served_from_code,
    parse_files_metadata,
    process_audio,
    process_document,
    process_image,
    process_video,
    public_payload,
    queued_run_tail_streamer,
    replayed_payload_to_sse,
    resolve_team,
    sse_error_frame,
    stamp_component_version,
    stamped_component_version,
)
from agno.registry import Registry
from agno.run.agent import RunOutput
from agno.run.background import RUN_ROUTE_PAYLOAD_KEY, turn_from_run_route
from agno.run.base import RunStatus
from agno.run.team import RunErrorEvent as TeamRunErrorEvent
from agno.run.team import TeamRunOutput
from agno.team.factory import TeamFactory
from agno.team.remote import RemoteTeam
from agno.team.team import Team
from agno.utils.log import log_debug, log_error, log_warning, logger

if TYPE_CHECKING:
    from agno.os.app import AgentOS


def _is_run_output_accumulator(chunk: Any) -> bool:
    """Return True for accumulated run outputs that are not SSE events."""
    return isinstance(chunk, (RunOutput, TeamRunOutput))


async def team_response_streamer(
    team: Union[Team, RemoteTeam],
    message: str,
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    images: Optional[List[Image]] = None,
    audio: Optional[List[Audio]] = None,
    videos: Optional[List[Video]] = None,
    files: Optional[List[FileMedia]] = None,
    background_tasks: Optional[BackgroundTasks] = None,
    auth_token: Optional[str] = None,
    **kwargs: Any,
) -> AsyncGenerator:
    """Run the given team asynchronously and yield its response"""
    try:
        # Pass background_tasks if provided
        if background_tasks is not None:
            kwargs["background_tasks"] = background_tasks

        if "stream_events" in kwargs:
            stream_events = kwargs.pop("stream_events")
        else:
            stream_events = True

        # Pass auth_token for remote teams
        if auth_token and isinstance(team, RemoteTeam):
            kwargs["auth_token"] = auth_token

        run_response = team.arun(
            input=message,
            session_id=session_id,
            user_id=user_id,
            images=images,
            audio=audio,
            videos=videos,
            files=files,
            stream=True,
            stream_events=stream_events,
            **kwargs,
        )
        async for run_response_chunk in run_response:
            if _is_run_output_accumulator(run_response_chunk):
                continue
            yield format_sse_event(run_response_chunk)  # type: ignore
    except (InputCheckError, OutputCheckError) as e:
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type,
            error_id=e.error_id,
            additional_data=e.additional_data,
        )
        yield format_sse_event(error_response)

    except asyncio.CancelledError:
        return
    except Exception as e:
        import traceback

        traceback.print_exc()
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type if hasattr(e, "type") else None,
            error_id=e.error_id if hasattr(e, "error_id") else None,
        )
        yield format_sse_event(error_response)
        return


async def team_resumable_response_streamer(
    team: Union[Team, RemoteTeam],
    message: str,
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    images: Optional[List[Image]] = None,
    audio: Optional[List[Audio]] = None,
    videos: Optional[List[Video]] = None,
    files: Optional[List[FileMedia]] = None,
    background_tasks: Optional[BackgroundTasks] = None,
    auth_token: Optional[str] = None,
    **kwargs: Any,
) -> AsyncGenerator:
    """Resumable SSE generator for background=True, stream=True.

    Delegates to team.arun(background=True, stream=True) which handles:
    - Persisting RUNNING status in DB
    - Running team in a detached asyncio.Task (survives client disconnect)
    - Buffering events for reconnection via /resume
    - Publishing to SSE subscribers for resumed clients
    - Yielding SSE-formatted strings via a queue
    """
    if background_tasks is not None:
        kwargs["background_tasks"] = background_tasks

    if "stream_events" in kwargs:
        stream_events = kwargs.pop("stream_events")
    else:
        stream_events = True

    if auth_token and isinstance(team, RemoteTeam):
        kwargs["auth_token"] = auth_token

    try:
        async for sse_data in team.arun(
            input=message,
            session_id=session_id,
            user_id=user_id,
            images=images,
            audio=audio,
            videos=videos,
            files=files,
            stream=True,
            stream_events=stream_events,
            background=True,
            **kwargs,
        ):
            yield sse_data
    except (InputCheckError, OutputCheckError) as e:
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type,
            error_id=e.error_id,
            additional_data=e.additional_data,
        )
        yield format_sse_event(error_response)
    except asyncio.CancelledError:
        return
    except Exception as e:
        import traceback

        traceback.print_exc(limit=3)
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type if hasattr(e, "type") else None,
            error_id=e.error_id if hasattr(e, "error_id") else None,
        )
        yield format_sse_event(error_response)


async def _resume_stream_generator(
    team: Union[Team, RemoteTeam],
    run_id: str,
    last_event_index: Optional[int],
    session_id: Optional[str],
    user_id: Optional[str] = None,
) -> AsyncGenerator:
    """SSE generator for the /resume endpoint.

    Three reconnection paths:
    1. Run still active (in buffer): replay missed events + subscribe for live events via Queue
    2. Run completed (in buffer): replay all events since last_event_index
    3. Not in buffer, or executed elsewhere: fall back to database replay
    """
    event_stream = get_event_stream()
    try:
        buffer_status = await event_stream.get_run_status(run_id)
    except Exception as e:
        # Network-backed streams can fail here; headers are already sent, so
        # the only honest signal is an SSE error frame (never a silent close,
        # and never a quiet fall-through to the DB path)
        log_error(f"Resume: event stream status probe failed for run {run_id}: {e}")
        yield sse_error_frame(f"event stream unavailable: {str(e)[:200]}")
        return

    from agno.os.utils import run_stream_served_here

    # A replica-local stream never advances a run another replica's worker executes.
    elsewhere = buffer_status in (RunStatus.pending, RunStatus.running) and not await run_stream_served_here(run_id)
    if buffer_status is None or elsewhere:
        # PATH 3: Not in buffer, or executed elsewhere -- fall back to database
        if session_id and not isinstance(team, RemoteTeam):
            try:
                run_output = await team.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)
            except Exception as e:
                error = {"event": "error", "error": f"Failed to fetch run from database: {str(e)}"}
                yield f"event: error\ndata: {json.dumps(error)}\n\n"
                return
            if run_output and run_output.events:
                from agno.os.utils import stored_event_replay_frames

                for frame in stored_event_replay_frames(run_output, run_id, last_event_index):
                    yield frame
                return
            elif run_output:
                from agno.os.utils import no_stored_events_replay_meta

                meta = no_stored_events_replay_meta(run_output, run_id, elsewhere=elsewhere)
                yield f"event: replay\ndata: {json.dumps(meta)}\n\n"
                return

        # Executed on another replica, whose events only the database can replay
        if elsewhere and not session_id:
            yield sse_error_frame(
                f"Run {run_id} executes on another replica; pass session_id to replay it from the database"
            )
            return

        # Run not found anywhere
        error = {"event": "error", "error": f"Run {run_id} not found in buffer or database"}
        yield f"event: error\ndata: {json.dumps(error)}\n\n"
        return

    if buffer_status in (RunStatus.completed, RunStatus.error, RunStatus.cancelled, RunStatus.paused):
        # PATH 2: Run finished -- replay missed events from the event stream
        total_buffered = await event_stream.get_event_count(run_id)
        missed_events = await event_stream.replay(run_id, last_event_index=last_event_index)
        head_frames = await astored_head_frames(team, run_id, session_id, user_id, last_event_index, missed_events)
        log_debug(
            f"Resume PATH 2: run_id={run_id}, status={buffer_status.value}, "
            f"last_event_index={last_event_index}, total_buffered={total_buffered}, "
            f"missed_events={len(missed_events)}"
        )

        meta = {
            "event": "replay",
            "run_id": run_id,
            "status": buffer_status.value,
            "total_events": len(head_frames) + len(missed_events),
            "total_buffered": total_buffered,
            "last_event_index_requested": last_event_index if last_event_index is not None else -1,
            "message": f"Run {buffer_status.value}. Replaying {len(missed_events)} missed events (of {total_buffered} total).",
        }
        yield f"event: replay\ndata: {json.dumps(meta)}\n\n"

        for frame in head_frames:
            yield frame
        for ev_index, payload in missed_events:
            yield replayed_payload_to_sse(payload, ev_index, run_id)
        return

    # PATH 1: Run still active (RUNNING, or PENDING while queued for a
    # concurrency slot) -- replay missed events, then tail live events. The
    # event stream's tail() owns the replay/subscribe race, dedup by
    # event_index, and terminal detection (including a producer that died
    # without writing a sentinel).
    missed_events = await event_stream.replay(run_id, last_event_index=last_event_index)
    head_frames = await astored_head_frames(team, run_id, session_id, user_id, last_event_index, missed_events)
    current_count = await event_stream.get_event_count(run_id)

    last_replayed_index = last_event_index if last_event_index is not None else -1

    if missed_events:
        meta = {
            "event": "catch_up",
            "run_id": run_id,
            "status": "running",
            "missed_events": len(head_frames) + len(missed_events),
            "current_event_count": current_count,
            "message": f"Catching up on {len(missed_events)} missed events.",
        }
        yield f"event: catch_up\ndata: {json.dumps(meta)}\n\n"

        for frame in head_frames:
            yield frame
        for ev_index, payload in missed_events:
            yield replayed_payload_to_sse(payload, ev_index, run_id)
            last_replayed_index = max(last_replayed_index, ev_index)

    # Confirm subscription for live events
    subscribed = {
        "event": "subscribed",
        "run_id": run_id,
        "status": "running",
        "current_event_count": current_count,
        "message": "Subscribed to team run. Receiving live events.",
    }
    yield f"event: subscribed\ndata: {json.dumps(subscribed)}\n\n"

    log_debug(f"SSE client subscribed to team run {run_id} (last_event_index: {last_event_index})")

    # queued_run_tail_streamer also ends on a settled ticket or a claim by another replica.
    async for frame in queued_run_tail_streamer(run_id, last_replayed_index, keepalive=": heartbeat\n\n"):
        yield frame


async def team_continue_response_streamer(
    team: Union[Team, RemoteTeam],
    run_id: str,
    requirements: List,
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    background_tasks: Optional[BackgroundTasks] = None,
    auth_token: Optional[str] = None,
    queue_worker: Optional[Any] = None,
    **kwargs: Any,
) -> AsyncGenerator:
    """Continue a paused team run and yield streaming response."""
    try:
        if auth_token and isinstance(team, RemoteTeam):
            kwargs["auth_token"] = auth_token

        if "stream_events" in kwargs:
            stream_events = kwargs.pop("stream_events")
        else:
            stream_events = True

        continue_response = team.acontinue_run(
            run_id=run_id,
            requirements=requirements or [],
            session_id=session_id,
            user_id=user_id,
            stream=True,
            stream_events=stream_events,
            background_tasks=background_tasks,
            **kwargs,
        )

        # Post-approval events must reach the event stream too (workflow
        # continue-streamer parity): this response is otherwise their only
        # copy - after an inline continue of a formerly-queued/streamed run,
        # /resume would replay just the pre-pause prefix and the stream
        # status would stay PAUSED forever. Skipped for remote teams (the
        # remote OS owns that run's stream) and for fork/regenerate (they
        # mint a NEW run_id; publishing under the original would corrupt
        # it). fork/regenerate ride **kwargs here - the streamer has no
        # typed params for them (agent-streamer parity gate).
        _sync_stream = not isinstance(team, RemoteTeam) and not kwargs.get("fork") and not kwargs.get("regenerate")
        if _sync_stream:
            await amark_continue_stream_running(run_id, component=team, session_id=session_id, user_id=user_id)
        try:
            async for run_response_chunk in continue_response:
                if _is_run_output_accumulator(run_response_chunk):
                    continue
                if _sync_stream and not isinstance(run_response_chunk, TeamRunOutput):
                    with contextlib.suppress(Exception):
                        await get_event_stream().add_event(run_id, run_response_chunk)
                yield format_sse_event(run_response_chunk)  # type: ignore
        finally:
            if _sync_stream:
                # Stream close + paused-ticket settle as one cancellation-
                # proof unit; under cancellation the final status is KNOWN -
                # see the agents twin for both hazards
                import sys

                _exc = sys.exc_info()[0]
                _cancelled = _exc is not None and issubclass(_exc, (asyncio.CancelledError, GeneratorExit))
                await afinalize_continue_stream(
                    team,
                    run_id,
                    session_id,
                    queue_worker=queue_worker,
                    final_status=RunStatus.cancelled if _cancelled else None,
                )
    except (InputCheckError, OutputCheckError) as e:
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type,
            error_id=e.error_id,
            additional_data=e.additional_data,
        )
        yield format_sse_event(error_response)

    except asyncio.CancelledError:
        # Sibling-streamer parity: every other streamer ends quietly on
        # client disconnect (the finalizer above already settled the stream)
        return
    except Exception as e:
        import traceback

        traceback.print_exc(limit=3)
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type if hasattr(e, "type") else None,
            error_id=e.error_id if hasattr(e, "error_id") else None,
        )
        yield format_sse_event(error_response)
        return


async def team_resumable_continue_response_streamer(
    team: Union[Team, RemoteTeam],
    run_id: str,
    requirements: Optional[List] = None,
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    background_tasks: Optional[BackgroundTasks] = None,
    auth_token: Optional[str] = None,
    **kwargs: Any,
) -> AsyncGenerator:
    """Resumable SSE generator for continue_run with background=True, stream=True.

    Delegates to team.acontinue_run(background=True, stream=True) which handles:
    - Running continue-run in a detached asyncio.Task (survives client disconnect)
    - Buffering events for reconnection via /resume
    - Publishing to SSE subscribers for resumed clients
    - Yielding SSE-formatted strings via a queue
    """
    if auth_token and isinstance(team, RemoteTeam):
        kwargs["auth_token"] = auth_token

    if background_tasks is not None:
        kwargs["background_tasks"] = background_tasks

    if "stream_events" in kwargs:
        stream_events = kwargs.pop("stream_events")
    else:
        stream_events = True

    try:
        async for sse_data in team.acontinue_run(
            run_id=run_id,
            requirements=requirements or [],
            session_id=session_id,
            user_id=user_id,
            stream=True,
            stream_events=stream_events,
            background=True,
            **kwargs,
        ):
            yield sse_data
    except (InputCheckError, OutputCheckError) as e:
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type,
            error_id=e.error_id,
            additional_data=e.additional_data,
        )
        yield format_sse_event(error_response)
    except asyncio.CancelledError:
        return
    except Exception as e:
        import traceback

        traceback.print_exc(limit=3)
        error_response = TeamRunErrorEvent(
            content=str(e),
            error_type=e.type if hasattr(e, "type") else None,
            error_id=e.error_id if hasattr(e, "error_id") else None,
        )
        yield format_sse_event(error_response)


def get_team_router(
    os: "AgentOS",
    settings: AgnoAPISettings = AgnoAPISettings(),
    registry: Optional[Registry] = None,
) -> APIRouter:
    """Create the team router with comprehensive OpenAPI documentation."""
    router = APIRouter(
        dependencies=[Depends(get_authentication_dependency(settings))],
        responses={
            400: {"description": "Bad Request", "model": BadRequestResponse},
            401: {"description": "Unauthorized", "model": UnauthenticatedResponse},
            404: {"description": "Not Found", "model": NotFoundResponse},
            422: {"description": "Validation Error", "model": ValidationErrorResponse},
            500: {"description": "Internal Server Error", "model": InternalServerErrorResponse},
        },
    )

    @router.post(
        "/teams/{team_id}/runs",
        tags=["Teams"],
        operation_id="create_team_run",
        response_model_exclude_none=True,
        summary="Create Team Run",
        description=(
            "Execute a team collaboration with multiple agents working together on a task.\n\n"
            "**Features:**\n"
            "- Text message input with optional session management\n"
            "- Multi-media support: images (PNG, JPEG, WebP), audio (WAV, MP3), video (MP4, WebM, etc.)\n"
            "- Document processing: PDF, CSV, DOCX, TXT, JSON\n"
            "- Real-time streaming responses with Server-Sent Events (SSE)\n"
            "- User and session context preservation\n\n"
            "**Streaming Response:**\n"
            "When `stream=true`, returns SSE events with `event` and `data` fields."
        ),
        responses={
            200: {
                "description": "Team run executed successfully",
                "content": {
                    "text/event-stream": {
                        "example": 'event: RunStarted\ndata: {"content": "Hello!", "run_id": "123..."}\n\n'
                    },
                },
            },
            400: {"description": "Invalid request or unsupported file type", "model": BadRequestResponse},
            404: {"description": "Team not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def create_team_run(
        team_id: str,
        request: Request,
        background_tasks: BackgroundTasks,
        message: str = Form(..., description="The input message or prompt to send to the team"),
        stream: bool = Form(True, description="Enable streaming responses via Server-Sent Events (SSE)"),
        monitor: bool = Form(True, description="Enable monitoring and logging for this run"),
        session_id: Optional[str] = Form(
            None, description="Session ID for conversation continuity. If not provided, a new session is created"
        ),
        user_id: Optional[str] = Form(None, description="User identifier for tracking and personalization"),
        files: Optional[List[UploadFile]] = File(
            None, description="Files to upload (images, audio, video, or documents)"
        ),
        files_metadata: Optional[str] = Form(
            None, description="JSON array of per-file metadata objects, matched to files[] by position"
        ),
        version: Optional[int] = Form(None, description="Team version to use for this run"),
        background: bool = Form(
            False, description="Run in background and return immediately with run metadata (requires database)"
        ),
        factory_input: Optional[str] = Form(
            None,
            description="JSON object with factory-specific parameters for dynamic team construction",
        ),
    ):
        kwargs = await get_request_kwargs(request, create_team_run)
        await arefuse_run_id_in_use(request, kwargs.get("run_id"))
        if await is_form_field_omitted(request, "stream"):
            stream = True
        if await is_form_field_omitted(request, "monitor"):
            monitor = True

        files_metadata_list = parse_files_metadata(files_metadata)

        # Scoped non-admin callers always get their JWT sub as user_id.
        # Admins and unscoped callers fall through to middleware/form values.
        scoped_user_id = get_scoped_user_id(request)
        state_user_id = getattr(request.state, "user_id", None)
        if scoped_user_id is not None:
            user_id = scoped_user_id
        elif state_user_id == INTERNAL_SCHEDULER_USER_ID:
            # Scheduler executor: the sentinel is the caller, not the owner. Keep the form-field
            # ``user_id``, which the executor leaves unset for an unowned schedule.
            pass
        elif state_user_id is not None:
            if user_id and user_id != state_user_id:
                log_warning("User ID parameter passed in both request state and kwargs, using request state")
            user_id = state_user_id
        # No-auth roster: an unauthenticated run's user_id still registers the person in the
        # directory (no-op when auth is on -- the middleware already provisioned/enforced).
        sync_directory_from_request(request, user_id)
        if hasattr(request.state, "session_id") and request.state.session_id is not None:
            if session_id and session_id != request.state.session_id:
                log_warning("Session ID parameter passed in both request state and kwargs, using request state")
            session_id = request.state.session_id
        if hasattr(request.state, "session_state") and request.state.session_state is not None:
            session_state = request.state.session_state
            if "session_state" in kwargs:
                log_warning("Session state parameter passed in both request state and kwargs, using request state")
            kwargs["session_state"] = session_state
        if hasattr(request.state, "dependencies") and request.state.dependencies is not None:
            dependencies = request.state.dependencies
            if "dependencies" in kwargs:
                log_warning("Dependencies parameter passed in both request state and kwargs, using request state")
            kwargs["dependencies"] = dependencies
        if hasattr(request.state, "metadata") and request.state.metadata is not None:
            metadata = request.state.metadata
            if "metadata" in kwargs:
                log_warning("Metadata parameter passed in both request state and kwargs, using request state")
            kwargs["metadata"] = metadata
        turn_from_run_route.set(True)

        # No raw message content in logs: user input can carry PII/secrets
        # and belongs in the run record, not the log stream
        logger.debug(
            f"Creating team run: {session_id=} {monitor=} {user_id=} {team_id=} "
            f"files={len(files) if files else 0} message_len={len(message) if message else 0}"
        )

        team = await resolve_team(
            team_id,
            os.teams,
            os.db,
            registry,
            version=version,
            request=request,
            user_id=user_id,
            session_id=session_id,
            factory_input=factory_input,
        )

        # Version-stable preview: an explicitly pinned version is recorded on
        # the run itself (run metadata), so the lifecycle routes can reload
        # the SAME version later instead of whatever is current by then.
        stamp_component_version(kwargs, version)

        # Member HITL needs member runs embedded on the team run (member_responses).
        # Without this, API continue cannot reliably reload member tool state from the DB.
        if not isinstance(team, RemoteTeam):
            team.store_member_responses = True

        # A run must not enter a session owned by someone else: the runs table has no
        # ownership predicate, so an unguarded write is replayed into the owner's history.
        # ``effective_user_id`` is what will actually stamp the session row - the route's
        # user_id, else the component's own default. Passing the raw ``user_id`` here would
        # 404 every second run of a component that sets one.
        effective_user_id = user_id or getattr(team, "user_id", None)
        await assert_session_writable(
            getattr(team, "db", None) or os.db,
            session_id,
            effective_user_id,
            session_type=SessionType.TEAM,
            is_admin=caller_is_admin(request),
        )

        if session_id is not None and session_id != "":
            logger.debug(f"Continuing session: {session_id}")
        else:
            logger.debug("Creating new session")
            session_id = str(uuid4())

        base64_images: List[Image] = []
        base64_audios: List[Audio] = []
        base64_videos: List[Video] = []
        document_files: List[FileMedia] = []

        if files:
            for idx, file in enumerate(files):
                file_meta = files_metadata_list[idx] if idx < len(files_metadata_list) else None
                file_category = classify_upload_file(file)
                if file_category == "image":
                    try:
                        base64_image = process_image(file, metadata=file_meta)
                        base64_images.append(base64_image)
                    except Exception:
                        logger.exception(f"Error processing image {file.filename}")
                        continue
                elif file_category == "audio":
                    try:
                        base64_audio = process_audio(file, metadata=file_meta)
                        base64_audios.append(base64_audio)
                    except Exception:
                        logger.exception(f"Error processing audio {file.filename}")
                        continue
                elif file_category == "video":
                    try:
                        base64_video = process_video(file, metadata=file_meta)
                        base64_videos.append(base64_video)
                    except Exception:
                        logger.exception(f"Error processing video {file.filename}")
                        continue
                elif file_category == "document":
                    # Agents parity: one unparseable document must not 500
                    # the whole submission - skip it, loudly
                    try:
                        document_file = process_document(file, metadata=file_meta)
                        if document_file is not None:
                            document_files.append(document_file)
                    except Exception as e:
                        logger.error(f"Error processing file {file.filename}: {str(e)}")
                        continue
                else:
                    raise HTTPException(status_code=400, detail="Unsupported file type")

        # Merge media passed as JSON form fields (sent by AgnoClient, e.g. when this team
        # is used as a remote member) with media from uploaded files.
        # Popped from kwargs since they are passed explicitly to the run methods below.
        for field, target in (
            ("images", base64_images),
            ("audio", base64_audios),
            ("videos", base64_videos),
            ("files", document_files),
        ):
            value = kwargs.pop(field, None)
            # Falsy means "not sent": a FormData builder emits an empty part for an unset field.
            if not value:
                continue
            if not isinstance(value, (list, tuple)):
                raise HTTPException(
                    status_code=422,
                    detail=f"'{field}' must be a JSON array. Upload binary content via 'files'",
                )
            target.extend(value)

        # Extract auth token for remote teams
        auth_token = get_auth_token_from_request(request)

        # Background execution
        if background:
            if isinstance(team, RemoteTeam):
                raise HTTPException(status_code=400, detail="Background execution is not supported for remote teams")
            # The db requirement gates BOTH shapes here: the non-stream
            # branch always 400ed, while the stream branch used to enter the
            # detached streamer and let arun(background=True) raise - the
            # same misconfiguration answered 200 + SSE error frame,
            # indistinguishable from a runtime failure.
            if not team.db:
                raise HTTPException(
                    status_code=400, detail="Background execution requires a database to be configured on the team"
                )

            if stream:
                # Durable queued streaming: the queue row is the acceptance,
                # execution happens on whichever worker claims it, and this
                # response tails the event stream. Durability attaches to the
                # RUN (complete output guaranteed via the run row); the live
                # stream is the best-effort view.
                queue_worker = getattr(request.app.state, "queue_worker", None)
                queued_stream_payload = {
                    "input": message,
                    "kwargs": kwargs,
                    "stream": True,
                    RUN_ROUTE_PAYLOAD_KEY: True,
                }
                stream_queueable = (
                    queue_worker is not None
                    and getattr(team, "db", None) is not None
                    and payload_is_queueable(queued_stream_payload)
                    and not (base64_images or base64_audios or base64_videos or document_files)
                    and component_is_queueable(team, team_id, os.teams, os.db)
                )
                if stream_queueable:
                    # 202/stream-accept must honor input_schema like the inline path (400)
                    validate_seam_input(team, message)
                    assert queue_worker is not None  # narrowed by stream_queueable
                    queued_run_id = _new_queued_run_id()
                    queued_session_id = session_id  # non-empty: defaulted at the top of the endpoint
                    queued_stream_payload["scope"] = resolve_queue_scope(
                        team_id,
                        os.teams,
                        os.db,
                        scoped_user_id,
                        version,
                        state=request.state,
                        context_user_id=user_id,
                        session_id=queued_session_id,
                        factory_input=factory_input,
                    )
                    queued_component_id = getattr(team, "id", None) or team_id
                    enqueue_result = await aaccept_queued_run(
                        queue_worker,
                        team,
                        "team",
                        queued_component_id,
                        run_id=queued_run_id,
                        session_id=queued_session_id,
                        user_id=user_id,
                        payload=queued_stream_payload,
                        idempotency_key=normalize_idempotency_key(request.headers.get("idempotency-key")),
                    )
                    if enqueue_result["reason"] == "queue_full":
                        raise HTTPException(status_code=429, detail="Job queue is full")
                    if enqueue_result["reason"] == "duplicate":
                        existing = enqueue_result["job"]
                        if existing is None:
                            raise HTTPException(
                                status_code=409,
                                detail="Idempotency-Key was already used but the original run could not be retrieved",
                            )
                        ensure_duplicate_matches_component(existing, "team", queued_component_id, version=version)
                        if not (existing.get("payload") or {}).get("stream"):
                            # The key was used by a NON-stream submission: its
                            # run never registers in the event stream, so a
                            # tail would close instantly and silently. Refuse
                            # honestly instead.
                            raise HTTPException(
                                status_code=409,
                                detail="Idempotency-Key was used by a non-streaming submission; "
                                f"poll run {existing['id']} instead of attaching a stream",
                            )
                        # Attach to the ORIGINAL run's stream. A terminal
                        # original (or one whose stream keys already expired)
                        # gets the full resume path - buffer or DB replay -
                        # instead of a blind tail that would close silently
                        # with zero events.
                        if existing.get("status") in ("queued", "running"):
                            return StreamingResponse(
                                queued_run_tail_streamer(existing["id"]), media_type="text/event-stream"
                            )
                        return StreamingResponse(
                            _resume_stream_generator(team, existing["id"], None, existing.get("session_id"), user_id),
                            media_type="text/event-stream",
                        )
                    return StreamingResponse(queued_run_tail_streamer(queued_run_id), media_type="text/event-stream")
                if queue_worker is not None:
                    log_warning(
                        "Streaming background run bypasses the durable queue (remote/factory/"
                        "media submissions are not queueable): bounded and "
                        "observable, but NOT durable."
                    )
                # background=True, stream=True: resumable SSE streaming
                # Team runs in a detached asyncio.Task that survives client disconnections.
                # Events are buffered for reconnection via /resume endpoint.
                return StreamingResponse(
                    team_resumable_response_streamer(
                        team,
                        message,
                        session_id=session_id,
                        user_id=user_id,
                        images=base64_images if base64_images else None,
                        audio=base64_audios if base64_audios else None,
                        videos=base64_videos if base64_videos else None,
                        files=document_files if document_files else None,
                        background_tasks=background_tasks,
                        auth_token=auth_token,
                        **kwargs,
                    ),
                    media_type="text/event-stream",
                )

            # background=True, stream=False: return 202 immediately with run
            # metadata (the db requirement was enforced at the top of the
            # background branch, for both shapes)
            # Durable queue path: acceptance is a committed row; whichever
            # replica's worker claims the job executes it, surviving crashes
            # and deploys. Client contract identical: 202 + poll.
            queue_worker = getattr(request.app.state, "queue_worker", None)
            # Queueable when the worker can re-resolve the team at claim
            # time: a plain registry instance, or a db-backed (components API
            # / version-pinned) team replayed from the scope on the ticket.
            # Factory-backed teams need request context and never queue.
            team_is_queueable = component_is_queueable(team, team_id, os.teams, os.db)
            queued_payload = {
                "input": message,
                "kwargs": kwargs,
                RUN_ROUTE_PAYLOAD_KEY: True,
            }
            if (
                queue_worker is not None
                and team_is_queueable
                and payload_is_queueable(queued_payload)
                # Media cannot ride the queue payload yet: fall back to the
                # bounded in-process path (parity with the stream seam)
                and not (base64_images or base64_audios or base64_videos or document_files)
            ):
                # 202 must honor input_schema exactly like the inline path (400)
                validate_seam_input(team, message)
                queued_run_id = _new_queued_run_id()
                queued_session_id = session_id  # non-empty: defaulted at the top of the endpoint
                queued_payload["scope"] = resolve_queue_scope(
                    team_id,
                    os.teams,
                    os.db,
                    scoped_user_id,
                    version,
                    state=request.state,
                    context_user_id=user_id,
                    session_id=queued_session_id,
                    factory_input=factory_input,
                )
                queued_component_id = getattr(team, "id", None) or team_id
                # Enqueue FIRST: the committed queue row is the acceptance.
                # Rejected or duplicate submissions must leave no phantom
                # PENDING run behind in the session. An accepted one gets its
                # PENDING run row so pollers find it; a worker that already
                # claimed the job wins.
                enqueue_result = await aaccept_queued_run(
                    queue_worker,
                    team,
                    "team",
                    queued_component_id,
                    run_id=queued_run_id,
                    session_id=queued_session_id,
                    user_id=user_id,
                    payload=queued_payload,
                    idempotency_key=normalize_idempotency_key(request.headers.get("idempotency-key")),
                )
                if enqueue_result["reason"] == "queue_full":
                    raise HTTPException(status_code=429, detail="Job queue is full")
                if enqueue_result["reason"] == "duplicate" and enqueue_result["job"] is not None:
                    existing = enqueue_result["job"]
                    ensure_duplicate_matches_component(existing, "team", queued_component_id, version=version)
                    return JSONResponse(
                        status_code=202,
                        content={
                            "run_id": existing["id"],
                            "session_id": existing["session_id"],
                            # Same vocabulary as the run poll: a duplicate of a
                            # failed run says ERROR (not an invented "FAILED"),
                            # and a running one says RUNNING (not PENDING).
                            "status": ticket_status_to_api(existing["status"]) or existing["status"].upper(),
                        },
                    )
                if enqueue_result["reason"] == "duplicate":
                    # Duplicate but the original row could not be retrieved:
                    # NEVER fall through to a 202 for a run that was not
                    # enqueued - that acceptance would be a lie
                    raise HTTPException(
                        status_code=409,
                        detail="Idempotency-Key was already used but the original run could not be retrieved",
                    )
                return JSONResponse(
                    status_code=202,
                    content={"run_id": queued_run_id, "session_id": queued_session_id, "status": "PENDING"},
                )
            elif queue_worker is not None:
                # EVERY bypass reason warns - a client gets its 202 either way
                # and must never silently believe acceptance was durable.
                if (
                    not payload_is_queueable(queued_payload)
                    or base64_images
                    or base64_audios
                    or base64_videos
                    or document_files
                ):
                    log_warning(
                        "Background run bypasses the durable queue: the submission carries media "
                        "uploads or values plain JSON cannot store (e.g. output_schema classes). "
                        "Executing on the accepting replica instead - bounded and observable, but NOT durable."
                    )
                else:
                    # Remote or factory-backed: the worker cannot re-resolve
                    # these at claim time (no request context), so they
                    # cannot ride the queue - previously this dropped to the
                    # non-durable path with no log line at all.
                    log_warning(
                        "Background run bypasses the durable queue: the team cannot be re-resolved "
                        "by the queue worker (remote or factory-backed teams need request context). "
                        "Executing on the accepting replica instead - bounded and observable, but NOT durable."
                    )

            # Same input-error contract as the inline path: schema violations
            # are refused up front (the dispatch's own schema ValueError is
            # indistinguishable from an internal one, so it is not caught -
            # internal failures keep their generic 500), and guardrail
            # refusals from the dispatch answer 400.
            validate_seam_input(team, message)
            try:
                run_response = await team.arun(  # type: ignore[misc]
                    input=message,
                    session_id=session_id,
                    user_id=user_id,
                    images=base64_images if base64_images else None,
                    audio=base64_audios if base64_audios else None,
                    videos=base64_videos if base64_videos else None,
                    files=document_files if document_files else None,
                    stream=False,
                    background=True,
                    **kwargs,
                )
            except InputCheckError as e:
                raise HTTPException(status_code=400, detail=str(e))
            return JSONResponse(
                status_code=202,
                content={
                    "run_id": run_response.run_id,
                    "session_id": run_response.session_id,
                    "status": run_response.status.value if run_response.status else "PENDING",
                },
            )

        if stream:
            return StreamingResponse(
                team_response_streamer(
                    team,
                    message,
                    session_id=session_id,
                    user_id=user_id,
                    images=base64_images if base64_images else None,
                    audio=base64_audios if base64_audios else None,
                    videos=base64_videos if base64_videos else None,
                    files=document_files if document_files else None,
                    background_tasks=background_tasks,
                    auth_token=auth_token,
                    **kwargs,
                ),
                media_type="text/event-stream",
            )
        else:
            # Pass auth_token for remote teams
            if auth_token and isinstance(team, RemoteTeam):
                kwargs["auth_token"] = auth_token

            # Schema violations are refused up front with the seams' shared
            # check: the dispatch's own schema ValueError is
            # indistinguishable from an internal one, so it is not caught -
            # internal failures keep their generic 500.
            validate_seam_input(team, message)
            try:
                run_response = await team.arun(  # type: ignore[misc]
                    input=message,
                    session_id=session_id,
                    user_id=user_id,
                    images=base64_images if base64_images else None,
                    audio=base64_audios if base64_audios else None,
                    videos=base64_videos if base64_videos else None,
                    files=document_files if document_files else None,
                    stream=False,
                    background_tasks=background_tasks,
                    **kwargs,
                )
                return public_payload(run_response.to_dict())

            except InputCheckError as e:
                raise HTTPException(status_code=400, detail=str(e))

    @router.post(
        "/teams/{team_id}/runs/{run_id}/edit",
        tags=["Teams"],
        operation_id="edit_queued_team_run",
        response_model_exclude_none=True,
        summary="Edit Queued Team Run",
        description=(
            "Replace the message of a team run that is still waiting in the durable queue. "
            "The run keeps its id and its place in the session's queue."
        ),
        responses={
            200: {"description": "Queued run updated"},
            400: {"description": "Invalid input", "model": BadRequestResponse},
            404: {"description": "Queued run not found", "model": NotFoundResponse},
            409: {"description": "Run has already started or settled, or was sent to a run as a steer"},
            501: {"description": "The queue store cannot edit a queued run"},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def edit_queued_team_run(
        request: Request,
        team_id: str,
        run_id: str,
        message: str = Form(..., description="The new input message for the queued run"),
        session_id: Optional[str] = Form(
            default=None,
            description="Session ID the run belongs to. Required for non-admin JWT users.",
        ),
    ):
        scoped_user_id = get_scoped_user_id(request)
        return await aedit_queued_run(
            getattr(request.app.state, "queue_worker", None),
            "team",
            team_id,
            run_id,
            message,
            session_id,
            scoped_user_id,
            user_scoped=scoped_user_id is not None,
        )

    @router.post(
        "/teams/{team_id}/runs/{run_id}/cancel",
        tags=["Teams"],
        operation_id="cancel_team_run",
        response_model_exclude_none=True,
        summary="Cancel Team Run",
        description=(
            "Cancel a currently executing team run. This will attempt to stop the team's execution gracefully.\n\n"
            "**Note:** Cancellation may not be immediate for all operations."
        ),
        responses={
            200: {},
            404: {"description": "Team not found", "model": NotFoundResponse},
            500: {"description": "Failed to cancel team run", "model": InternalServerErrorResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def cancel_team_run(
        request: Request,
        team_id: str,
        run_id: str,
        session_id: Optional[str] = Query(
            default=None,
            description="Session ID the run belongs to. Required for non-admin JWT users.",
        ),
    ):
        # Factory teams: cancel is static, no team instance needed.
        # Non-admin callers must still prove session ownership before we apply
        # a global cancellation intent keyed solely on run_id.
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            from agno.team._run import acancel_run

            scoped_user_id = get_scoped_user_id(request)
            if scoped_user_id is not None:
                if not session_id:
                    raise HTTPException(status_code=400, detail=SESSION_ID_REQUIRED)
                check_db = getattr(factory, "db", None) or os.db
                await verify_run_in_session_via_db(
                    check_db,
                    session_id,
                    run_id,
                    scoped_user_id,
                    component_type="teams",
                    component_id=team_id,
                )
            else:
                # RBAC without isolation: the run must still belong to the gated component.
                await verify_run_belongs_to_component(
                    request,
                    getattr(factory, "db", None) or os.db,
                    component_type="teams",
                    component_id=team_id,
                    run_id=run_id,
                    session_id=session_id,
                )

            # Tombstone a still-queued durable ticket first: intent alone
            # does not stop a job no task is executing yet
            queue_worker = getattr(request.app.state, "queue_worker", None)
            if queue_worker is not None:
                await queue_worker.acancel_queued(run_id)
            await acancel_run(run_id)
            return JSONResponse(content={}, status_code=200)

        try:
            team = get_team_by_id(
                team_id=team_id,
                teams=os.teams,
                db=os.db,
                registry=registry,
                create_fresh=True,
                user_id=get_scoped_user_id(request),
                strict=False,
                published_only=False,
            )  # type: ignore[assignment]
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error resolving team '{team_id}': {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")

        # Ownership check: non-admin JWT callers must supply a session_id and the
        # run must live in a session they own. Admins / unauthenticated bypass.
        scoped_user_id = get_scoped_user_id(request)
        if scoped_user_id is not None:
            if not session_id:
                raise HTTPException(status_code=400, detail=SESSION_ID_REQUIRED)
            await verify_run_in_session(
                team,
                session_id,
                run_id,
                scoped_user_id,
                component_type="teams",
                component_id=team_id,
            )
        else:
            # RBAC without isolation: the run must still belong to the gated component.
            await verify_run_belongs_to_component(
                request,
                getattr(team, "db", None) or os.db,
                component_type="teams",
                component_id=team_id,
                run_id=run_id,
                session_id=session_id,
            )

        # cancel_run always stores cancellation intent (even for not-yet-registered runs
        # in cancel-before-start scenarios), so we always return success.
        # Tombstone a still-queued durable ticket first: intent alone
        # does not stop a job no task is executing yet
        queue_worker = getattr(request.app.state, "queue_worker", None)
        if queue_worker is not None:
            await queue_worker.acancel_queued(run_id)
        await team.acancel_run(run_id=run_id)
        return JSONResponse(content={}, status_code=200)

    @router.post(
        "/teams/{team_id}/runs/{run_id}/steer",
        tags=["Teams"],
        operation_id="steer_team_run",
        response_model_exclude_none=True,
        summary="Steer Team Run",
        description=(
            "Send a message to a team run while it executes. The team leader takes it in after its current "
            "tool batch, or once it has answered when no tool is running, as a user message the next model "
            "call sees, and the run emits a `TeamRunSteered` event. A message taken in after an answer "
            "starts the answer over.\n\n"
            "With `interrupt=true` the run does not wait for the tool batch: it stops the model call or "
            "the tool calls it is in, gives each stopped call a result that says so, and takes the message in. "
            "A tool declared with `interruptible=False` is never stopped.\n\n"
            "To interrupt a steer that still waits, send the same `input` again with the returned "
            "`steer_id` and `interrupt=true`. The run takes the message in once.\n\n"
            "With `queued_run_id` the message is the input of a run that waits in the queue behind this one. "
            "That run is not removed: when this run took the message in, the queued run is cancelled without "
            "executing once its turn comes, and when it did not, the queued run executes as usual.\n\n"
            "**Note:** A run checks one last time when its model is about to stop. A message that arrives "
            "after that is not taken in and is dropped when the run completes: the run then ends without a "
            "`TeamRunSteered` event for it, and the message should be sent as a new run."
        ),
        responses={
            202: {"description": "Steer accepted. Returns the run_id and the steer_id."},
            400: {
                "description": "Empty input, or no session_id from a caller who needs one",
                "model": BadRequestResponse,
            },
            404: {"description": "Team or run not found", "model": NotFoundResponse},
            409: {
                "description": (
                    "The run is not executing, not in a process this one can steer, or the queued run no "
                    "longer waits behind it. A queued run stays in the queue and runs as its own run."
                )
            },
            422: {"description": "Invalid combination of input, steer_id and queued_run_id, or non-text queued input"},
            501: {"description": "This team does not support steer_run"},
            503: {"description": "The steer could not be held"},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def steer_team_run(
        request: Request,
        team_id: str,
        run_id: str,
        input: Optional[str] = Form(
            default=None, description="The message to send to the run. Send this or `queued_run_id`."
        ),
        steer_id: Optional[str] = Form(
            default=None,
            description=(
                "An id for `input`. Reuse it to replace a steer that still waits. "
                "It cannot be the id of a run in the queue: send that run with `queued_run_id`."
            ),
        ),
        queued_run_id: Optional[str] = Form(
            default=None,
            description=(
                "A run that waits in the queue behind this one in the same session. Its input is sent as "
                "the message and the `steer_id` is its run id. It stays in the queue: it is skipped when "
                "the run took the message in, and runs as its own run when it did not."
            ),
        ),
        interrupt: bool = Form(
            default=False,
            description=(
                "Stop the model call or the tool calls the run is in and take the message in at once, "
                "instead of waiting for the current tool batch to finish."
            ),
        ),
        session_id: Optional[str] = Query(
            default=None,
            description="Session ID the run belongs to. Required for non-admin JWT users.",
        ),
    ):
        # Factory teams: a steer is static, no team instance needed.
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            return await asteer_component_run(
                request,
                factory,
                getattr(factory, "db", None) or os.db,
                component_type="teams",
                component_id=team_id,
                run_id=run_id,
                session_id=session_id,
                input=input,
                steer_id=steer_id,
                queued_run_id=queued_run_id,
                interrupt=interrupt,
                is_factory=True,
            )

        try:
            team = get_team_by_id(
                team_id=team_id,
                teams=os.teams,
                db=os.db,
                registry=registry,
                create_fresh=True,
                user_id=get_scoped_user_id(request),
                strict=False,
                published_only=False,
            )  # type: ignore[assignment]
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error resolving team '{team_id}': {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")

        if not callable(getattr(team, "asteer_run", None)):
            raise HTTPException(status_code=501, detail="This team does not support steer_run")

        return await asteer_component_run(
            request,
            team,
            getattr(team, "db", None) or os.db,
            component_type="teams",
            component_id=team_id,
            run_id=run_id,
            session_id=session_id,
            input=input,
            steer_id=steer_id,
            queued_run_id=queued_run_id,
            interrupt=interrupt,
        )

    @router.post(
        "/teams/{team_id}/runs/{run_id}/resume",
        tags=["Teams"],
        operation_id="resume_team_run_stream",
        summary="Resume Team Run Stream",
        description=(
            "Resume an SSE stream for a team run after disconnection.\n\n"
            "Sends missed events since `last_event_index`, then continues streaming "
            "live events if the run is still active.\n\n"
            "**Three reconnection paths:**\n"
            "1. **Run still active**: Sends catch-up events + continues live streaming\n"
            "2. **Run completed (in buffer)**: Replays missed buffered events\n"
            "3. **Run completed (in database)**: Replays events from database\n\n"
            "A run submitted with `stream=false`, inline or with `background=true`, has no event stream: "
            "nothing is published while it runs and no events are stored with it. For such a run this "
            "endpoint sends one `replay` frame with `total_events: 0` and its current status; poll the "
            "run endpoint for the result instead.\n\n"
            "**Client usage:**\n"
            "Track `event_index` from each SSE event. On reconnection, pass the last "
            "received `event_index` as `last_event_index`."
        ),
        responses={
            200: {
                "description": "SSE stream of catch-up and/or live events",
                "content": {"text/event-stream": {}},
            },
            400: {"description": "Not supported for remote teams", "model": BadRequestResponse},
            404: {"description": "Team not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def resume_team_run_stream(
        request: Request,
        team_id: str,
        run_id: str,
        last_event_index: Optional[int] = Form(None, description="Index of last event received by client (0-based)"),
        session_id: Optional[str] = Form(None, description="Session ID for database fallback"),
    ):
        # Ownership check up-front (see resume_agent_run_stream for rationale).
        scoped_user_id = get_scoped_user_id(request)
        if scoped_user_id is not None:
            if not session_id:
                raise HTTPException(status_code=400, detail=SESSION_ID_REQUIRED)

        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            if scoped_user_id is not None:
                assert session_id is not None
                check_db = getattr(factory, "db", None) or os.db
                await verify_run_in_session_via_db(
                    check_db,
                    session_id,
                    run_id,
                    scoped_user_id,
                    component_type="teams",
                    component_id=team_id,
                )
            else:
                # RBAC without isolation: the run must still belong to the gated component.
                await verify_run_belongs_to_component(
                    request,
                    getattr(factory, "db", None) or os.db,
                    component_type="teams",
                    component_id=team_id,
                    run_id=run_id,
                    session_id=session_id,
                )
            raise HTTPException(
                status_code=400,
                detail="Stream resumption is not supported for factory teams",
            )

        team = get_team_by_id(
            team_id=team_id,
            teams=os.teams,
            db=os.db,
            registry=registry,
            create_fresh=True,
            user_id=get_scoped_user_id(request),
            strict=False,
            published_only=False,
        )
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")
        if isinstance(team, RemoteTeam):
            raise HTTPException(status_code=400, detail="Stream resumption is not supported for remote teams")

        if scoped_user_id is not None:
            assert session_id is not None
            await verify_run_in_session(
                team,
                session_id,
                run_id,
                scoped_user_id,
                component_type="teams",
                component_id=team_id,
            )
        else:
            # RBAC without isolation: the run must still belong to the gated component.
            await verify_run_belongs_to_component(
                request,
                getattr(team, "db", None) or os.db,
                component_type="teams",
                component_id=team_id,
                run_id=run_id,
                session_id=session_id,
            )

        return StreamingResponse(
            _resume_stream_generator(team, run_id, last_event_index, session_id, user_id=scoped_user_id),
            media_type="text/event-stream",
        )

    @router.post(
        "/teams/{team_id}/runs/{run_id}/continue",
        tags=["Teams"],
        operation_id="continue_team_run",
        response_model_exclude_none=True,
        summary="Continue Team Run",
        description=(
            "Continue a paused or incomplete team run with updated requirements.\n\n"
            "**Use Cases:**\n"
            "- Resume execution after tool approval/rejection\n"
            "- Provide manual tool execution results\n"
            "- Resume after admin approval (requirements can be empty; resolution fetched from DB)\n"
            "- Resume a run that stopped mid-flight. A run that rode the durable queue is resumed "
            "by a queue worker, with or without `background`. Without it the response waits for "
            "the run, or is a 202 if no worker starts it within 30 seconds\n\n"
            "**Requirements Parameter:**\n"
            "JSON string containing array of requirement objects with tool execution results.\n"
            "Can be empty when an admin-required approval has been resolved."
        ),
        responses={
            200: {
                "description": "Team run continued successfully",
                "content": {
                    "text/event-stream": {
                        "example": 'event: RunContent\ndata: {"created_at": 1757348314, "run_id": "123..."}\n\n'
                    },
                },
            },
            400: {
                "description": "Invalid JSON in requirements field or invalid requirement structure",
                "model": BadRequestResponse,
            },
            403: {"description": "Run has a pending admin approval and cannot be continued by the user yet."},
            404: {"description": "Team not found", "model": NotFoundResponse},
            409: {
                "description": (
                    "Continuation conflict: a durable queue ticket owns this run's continuation "
                    "(continue it with background=true), or a continuation is already queued or "
                    "executing. Runs in any state can be continued - a COMPLETED run forks into "
                    "a follow-up; RUNNING/ERROR runs resume."
                ),
            },
        },
        dependencies=[
            Depends(require_resource_access("teams", "run", "team_id")),
            Depends(require_approval_resolved(os.db)),
        ],
    )
    async def continue_team_run(
        team_id: str,
        run_id: str,
        request: Request,
        background_tasks: BackgroundTasks,
        requirements: str = Form(""),  # optional when admin approval resolved
        input: Optional[str] = Form(None),
        continue_from: str = Form(
            "end",
            description=("Continuation boundary. Use 'end', 'last_user', or a numeric message index."),
        ),
        fork: bool = Form(False),
        regenerate: bool = Form(False),
        replace_original: Optional[bool] = Form(None),
        additional_instructions: Optional[str] = Form(None),
        session_id: Optional[str] = Form(None),
        user_id: Optional[str] = Form(None),
        stream: bool = Form(True),
        background: bool = Form(False),
    ):
        kwargs = await get_request_kwargs(request, continue_team_run)
        if await is_form_field_omitted(request, "stream"):
            stream = True
        if await is_form_field_omitted(request, "replace_original"):
            replace_original = None

        if hasattr(request.state, "user_id") and request.state.user_id is not None:
            user_id = request.state.user_id
        if hasattr(request.state, "session_id") and request.state.session_id is not None:
            session_id = request.state.session_id
        if hasattr(request.state, "dependencies") and request.state.dependencies is not None:
            dependencies = request.state.dependencies
            if "dependencies" in kwargs:
                log_warning("Dependencies parameter passed in both request state and kwargs, using request state")
            kwargs["dependencies"] = dependencies
        if hasattr(request.state, "metadata") and request.state.metadata is not None:
            metadata = request.state.metadata
            if "metadata" in kwargs:
                log_warning("Metadata parameter passed in both request state and kwargs, using request state")
            kwargs["metadata"] = metadata
        # Work a continued turn starts records whether its client shows a finished-work report
        turn_from_run_route.set(True)

        # Parse the JSON string manually
        try:
            requirements_data = json.loads(requirements) if requirements else None
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid JSON in requirements field")

        # Factory teams: re-invoke factory to get a real team for continue
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            team = await resolve_team(  # type: ignore[assignment]
                team_id,
                os.teams,
                factory.db,
                request=request,
                user_id=user_id,
                session_id=session_id,
                published_only=False,
            )
        else:
            try:
                team = get_team_by_id(
                    team_id=team_id,
                    teams=os.teams,
                    db=os.db,
                    registry=registry,
                    create_fresh=True,
                    user_id=get_scoped_user_id(request),
                    published_only=False,
                )  # type: ignore[assignment]
            except ComponentRehydrationError as rehydration_error:
                raise HTTPException(status_code=rehydration_error.status_code, detail=str(rehydration_error))
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error resolving team '{team_id}': {e}")
                raise HTTPException(status_code=500, detail="Internal server error")
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")

        if not isinstance(team, RemoteTeam):
            team.store_member_responses = True

        if (session_id is None or session_id == "") and not isinstance(team, RemoteTeam):
            raise HTTPException(
                status_code=400,
                detail=SESSION_ID_REQUIRED,
            )

        # Ownership check before status validation — see continue_agent_run.
        scoped_user_id = get_scoped_user_id(request)
        if scoped_user_id is not None and not isinstance(team, RemoteTeam):
            assert session_id
            await verify_run_in_session(
                team,
                session_id,
                run_id,
                scoped_user_id,
                component_type="teams",
                component_id=team_id,
            )
        elif not isinstance(team, RemoteTeam):
            # RBAC without isolation: the run must still belong to the gated component.
            await verify_run_belongs_to_component(
                request,
                getattr(team, "db", None) or os.db,
                component_type="teams",
                component_id=team_id,
                run_id=run_id,
                session_id=session_id,
            )

        # Version-stable continuation: a run started with an explicitly pinned
        # version (draft preview) recorded it in its run metadata; continue on
        # THAT version, not whatever is published/current now. No stamp
        # (legacy or unpinned runs) keeps today's resolution. Factories build
        # per-request and remote teams resolve remotely, so both are exempt.
        if not factory and not isinstance(team, RemoteTeam):
            stamped_run = await team.aget_run_output(run_id, session_id=session_id, user_id=user_id)
            stamped_version = stamped_component_version(stamped_run)
            if stamped_version is not None:
                # Re-run the run-start preview gate before trusting the stamp:
                # a stamp naming a draft version this caller may not preview
                # must not resolve (defense against a forged/leaked stamp).
                # Same 404 the run-start route raises, so a denial is
                # indistinguishable from the component being absent.
                if not allow_draft_preview(os.db, team_id, stamped_version, *await adraft_preview_identity(request)):
                    raise HTTPException(status_code=404, detail="Team not found")
                try:
                    stamped_team = get_team_by_id(
                        team_id=team_id,
                        teams=os.teams,
                        db=os.db,
                        registry=registry,
                        version=stamped_version,
                        create_fresh=True,
                        user_id=scoped_user_id,
                        published_only=False,
                    )
                except ComponentRehydrationError as rehydration_error:
                    raise HTTPException(status_code=rehydration_error.status_code, detail=str(rehydration_error))
                if stamped_team is None or isinstance(stamped_team, RemoteTeam):
                    raise HTTPException(
                        status_code=404,
                        detail=f"Team version {stamped_version} recorded on run {run_id} is no longer available",
                    )
                # Member HITL needs member runs embedded on the team run,
                # exactly like the pre-stamp handle resolved above.
                stamped_team.store_member_responses = True
                team = stamped_team

        # Convert requirements dict to RunRequirement objects if provided
        updated_requirements = None
        if requirements_data:
            try:
                from agno.run.requirement import RunRequirement

                updated_requirements = [RunRequirement.from_dict(req) for req in requirements_data]
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"Invalid structure or content for requirements: {str(e)}")

        # Extract auth token for remote teams
        auth_token = get_auth_token_from_request(request)
        stripped_continue_from = continue_from.strip()
        continue_from_value: Union[int, Literal["end", "last_user"]]
        if stripped_continue_from.lstrip("-").isdigit():
            continue_from_value = int(stripped_continue_from)
        elif stripped_continue_from == "end":
            continue_from_value = "end"
        elif stripped_continue_from == "last_user":
            continue_from_value = "last_user"
        else:
            raise HTTPException(
                status_code=400,
                detail="Invalid continue_from. Use 'end', 'last_user', or a numeric message index.",
            )

        queue_worker = getattr(request.app.state, "queue_worker", None)
        continue_payload = {
            "requirements": requirements_data,
            "input": input,
            "continue_from": continue_from_value,
            "kwargs": kwargs,
        }
        continues_on_queue = (
            queue_worker is not None
            # LIVE, unlike the submit gates' dead twin: the teams continue
            # endpoint has no up-front remote rejection, so this is what
            # routes remote teams past the durable branch (and narrows
            # the union for the row read below)
            and not isinstance(team, RemoteTeam)
            and not fork
            and not regenerate
            and component_is_queueable(team, team_id, os.teams, os.db)
            and payload_is_queueable(continue_payload)
        )
        if continues_on_queue and not isinstance(team, RemoteTeam):
            # A run that rode the queue and stopped mid-flight goes back on its ticket, whatever
            # background says: background only decides what this response carries.
            after_failure = await acontinue_after_failure(
                queue_worker,
                team,
                "team",
                getattr(team, "id", None) or team_id,
                run_id,
                session_id,
                user_id,
                continue_payload,
                stream_requested=stream,
                replace_original=replace_original,
                additional_instructions=additional_instructions,
            )
            if after_failure is not None:
                if stream:
                    return StreamingResponse(
                        queued_run_tail_streamer(run_id, from_index=after_failure.get("tail_from")),
                        media_type="text/event-stream",
                    )
                if background or not await await_continued_leg(
                    queue_worker, team, run_id, session_id, user_id, request=request
                ):
                    return JSONResponse(
                        status_code=202,
                        # Like a queued run that has not started, with the turn it waits behind.
                        content=await aattach_waiting_on(
                            queue_worker, run_id, {"run_id": run_id, "session_id": session_id, "status": "PENDING"}
                        ),
                    )
                continued = await team.aget_run_output(run_id, session_id=session_id, user_id=user_id)
                if continued is None:
                    raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
                return public_payload(continued.to_dict())

        if background:
            # Durable continue: CAS the run's EXISTING paused ticket back to
            # queued (same row, same run_id) so the continuation leg survives
            # crashes and executes on whichever worker claims it. Scope: plain
            # paused-HITL continues only - fork/regenerate mint a NEW run_id
            # inside acontinue_run (unknowable at 202 time) and runs that
            # never rode the queue have no ticket to transition; both keep
            # the detached path below.
            if continues_on_queue and not isinstance(team, RemoteTeam):
                run_row = await team.aget_run_output(run_id, session_id=session_id, user_id=user_id)
                if run_row is not None and getattr(run_row, "status", None) == RunStatus.paused:
                    continue_outcome = await acontinue_via_queue(
                        queue_worker,
                        run_id,
                        continue_payload,
                        stream_requested=stream,
                        component_type="team",
                        component_id=getattr(team, "id", None) or team_id,
                    )
                    if continue_outcome is not None:
                        outcome, ticket = continue_outcome["outcome"], continue_outcome.get("job")
                        if outcome == "stream_mismatch":
                            # Pre-CAS refusal: nothing was accepted behind
                            # this 409 (submit-seam duplicate parity)
                            raise HTTPException(
                                status_code=409,
                                detail="Run was submitted non-streaming; "
                                f"poll run {run_id} instead of attaching a stream",
                            )
                        if outcome == "settling":
                            raise HTTPException(
                                status_code=409,
                                detail="Run is settling between execution legs; retry in a moment",
                                headers={"Retry-After": "1"},
                            )
                        if outcome == "conflict":
                            ticket_status = (ticket or {}).get("status", "unknown")
                            raise HTTPException(
                                status_code=409,
                                detail=f"Run is not continuable (ticket status: {ticket_status})",
                            )
                        # queued (accepted) or attach (double-click): same
                        # response shape as the submit seam
                        if stream:
                            # Tail from the PRE-ACCEPT index (captured by the
                            # helper before the CAS): the continue response
                            # carries post-approval events only, exactly like
                            # the detached continue streamer; earlier history
                            # belongs to /resume
                            return StreamingResponse(
                                queued_run_tail_streamer(run_id, from_index=continue_outcome.get("tail_from")),
                                media_type="text/event-stream",
                            )
                        return JSONResponse(
                            status_code=202,
                            content={"run_id": run_id, "session_id": session_id, "status": "PENDING"},
                        )
                    log_warning(
                        "Background continue bypasses the durable queue (no paused ticket for "
                        "this run): executing on the accepting replica instead - bounded and "
                        "observable, but NOT durable."
                    )

        if not fork and not regenerate:
            # Inline-door admission gate: a paused/queued/running durable
            # ticket OWNS this run's continuation - every non-queue door
            # (inline sync, inline SSE, detached-resumable fallback) must
            # refuse, or the cross-door double-execution race reopens.
            # fork/regenerate are exempt: they mint a NEW run and never
            # touch the ticket. 409/503 raise from the helper.
            await araise_if_ticket_owns_continue(
                getattr(request.app.state, "queue_worker", None),
                run_id,
                component_type="team",
                component_id=getattr(team, "id", None) or team_id,
            )

        if stream and background:
            # background=True, stream=True: resumable SSE streaming
            # Continue-run runs in a detached asyncio.Task that survives client disconnections.
            # Events are buffered for reconnection via /resume endpoint.
            if isinstance(team, RemoteTeam):
                raise HTTPException(status_code=400, detail="Background execution is not supported for remote teams")
            return StreamingResponse(
                team_resumable_continue_response_streamer(
                    team,
                    run_id=run_id,
                    requirements=updated_requirements or [],
                    input=input,
                    continue_from=continue_from_value,
                    fork=fork,
                    regenerate=regenerate,
                    replace_original=replace_original,
                    additional_instructions=additional_instructions,
                    session_id=session_id,
                    user_id=user_id,
                    background_tasks=background_tasks,
                    auth_token=auth_token,
                    **kwargs,
                ),
                media_type="text/event-stream",
            )
        elif stream:
            return StreamingResponse(
                team_continue_response_streamer(
                    team,
                    run_id=run_id,
                    requirements=updated_requirements or [],
                    input=input,
                    continue_from=continue_from_value,
                    fork=fork,
                    regenerate=regenerate,
                    replace_original=replace_original,
                    additional_instructions=additional_instructions,
                    session_id=session_id,
                    user_id=user_id,
                    background_tasks=background_tasks,
                    auth_token=auth_token,
                    queue_worker=getattr(request.app.state, "queue_worker", None),
                    **kwargs,
                ),
                media_type="text/event-stream",
            )
        else:
            if background:
                # background=true + stream=false reached the NON-durable path:
                # legacy inline-blocking fallthrough kept for back-compat -
                # see the agent twin for the full rationale
                log_warning(
                    f"background=true continue for run {run_id} has no durable ticket: executing "
                    "INLINE-BLOCKING on this replica (legacy behavior; does not survive client "
                    "disconnect). Enable QueueConfig(durable=True) for durable background continuation."
                )
            # Build extra kwargs for remote team auth
            extra_kwargs: dict = {}
            if auth_token and isinstance(team, RemoteTeam):
                extra_kwargs["auth_token"] = auth_token

            try:
                run_response_obj = await team.acontinue_run(  # type: ignore
                    run_id=run_id,
                    requirements=updated_requirements or [],
                    input=input,
                    continue_from=continue_from_value,
                    fork=fork,
                    regenerate=regenerate,
                    replace_original=replace_original,
                    additional_instructions=additional_instructions,
                    session_id=session_id,
                    user_id=user_id,
                    stream=False,
                    background_tasks=background_tasks,
                    **extra_kwargs,
                    **kwargs,
                )
                # Status-only stream sync (deliberate scope): a non-stream
                # continue has no events to publish, but a formerly-queued/
                # streamed run's stream view must stop saying PAUSED once the
                # continue settles - only_if_tracked leaves never-streamed
                # runs alone. Skipped for remote teams and fork/regenerate
                # (they mint a NEW run_id).
                if not isinstance(team, RemoteTeam) and not fork and not regenerate:
                    # Stream close + paused-ticket settle as one
                    # cancellation-proof unit (see the streaming twin)
                    await afinalize_continue_stream(
                        team,
                        run_id,
                        session_id,
                        queue_worker=getattr(request.app.state, "queue_worker", None),
                        only_if_tracked=True,
                        final_status=getattr(run_response_obj, "status", None),
                    )
                return public_payload(run_response_obj.to_dict())

            except RunNotFoundError as e:
                raise HTTPException(status_code=404, detail=str(e))
            except RunNotContinuableError as e:
                raise HTTPException(status_code=409, detail=str(e))
            except (InputCheckError, ValueError) as e:
                raise HTTPException(status_code=400, detail=str(e))

    @router.post(
        "/teams/{team_id}/sessions/{session_id}/fork",
        tags=["Teams"],
        operation_id="fork_team_session",
        summary="Fork Team Session",
        description=(
            "Deep-copy a team session into a new independent session. Every run is copied with a "
            "fresh ``run_id``; the new session has a fresh ``session_id``. The original is "
            "untouched. Use to explore alternative conversation paths without mutating the "
            "source.\n\n"
            "Distinct from ``/continue?fork=true``: that creates a sibling **run** inside the "
            "**same** session. This creates a sibling **session**."
        ),
        responses={
            200: {"description": "Session forked successfully"},
            400: {"description": "Source session is empty or missing", "model": BadRequestResponse},
            404: {"description": "Team not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def fork_team_session(
        team_id: str,
        session_id: str,
        request: Request,
        user_id: Optional[str] = None,
    ):
        if hasattr(request.state, "user_id") and request.state.user_id is not None:
            user_id = request.state.user_id

        try:
            team = get_team_by_id(
                team_id=team_id,
                teams=os.teams,
                db=os.db,
                registry=registry,
                create_fresh=True,
                user_id=get_scoped_user_id(request),
                strict=False,
                published_only=False,
            )
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error resolving team '{team_id}': {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")

        # Scope source-session read to the caller's user_id to prevent
        # cross-user forking.
        scoped_user_id = get_scoped_user_id(request)
        effective_user_id = scoped_user_id or user_id

        # The source session must belong to this team: the per-resource gate authorised
        # team_id, not whichever session id the client named.
        await verify_run_belongs_to_component(
            request,
            getattr(team, "db", None) or os.db,
            component_type="teams",
            component_id=team_id,
            session_id=session_id,
        )

        try:
            new_session_id = await team.afork_session(  # type: ignore[union-attr]
                source_session_id=session_id,
                user_id=effective_user_id,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        return {"session_id": new_session_id, "forked_from_session_id": session_id}

    @router.post(
        "/teams/{team_id}/sessions/{session_id}/compact",
        tags=["Teams"],
        operation_id="compact_team_session",
        summary="Compact Team Session",
        description=(
            "Fold the older history of the team leader's conversation in this session into a summary "
            "now, without waiting for the context to reach ``compact_at_tokens``. Only the leader's "
            "conversation is folded; a member's own history is left as it is. The stored transcript "
            "is never modified - compaction shortens what is sent to the model, not the record.\n\n"
            "A compaction can legitimately decline, which is reported rather than raised. Check "
            "``compacted``, and show ``message`` to the user:\n"
            "- ``compacted`` - the fold happened; ``record`` carries the token counts\n"
            "- ``not_worth_it`` - with ``enforce_min_fold_ratio``, the span is too small to pay for "
            "the summary replacing it, so folding would leave the context bigger\n"
            "- ``nothing_to_fold`` - the kept tail covers the whole conversation\n"
            "- ``already_compacted`` - a previous fold already covers everything up to the only "
            "safe cut point\n"
            "- ``no_history`` - the session exists but has no stored history yet\n"
            "- ``not_enabled`` - compaction is not configured on this team\n"
            "- ``summary_failed`` - the summarizer returned nothing"
        ),
        responses={
            200: {
                "description": "Compaction attempted; see status for the outcome",
                "content": {
                    "application/json": {
                        "examples": {
                            "compacted": {
                                "summary": "The fold happened",
                                "value": {
                                    "status": "compacted",
                                    "message": "Compacted 18 messages (15864 -> 3981 tokens).",
                                    "compacted": True,
                                    "record": {
                                        "messages_compacted": 18,
                                        "tokens_before": 15864,
                                        "tokens_after": 3981,
                                        "owner_id": "support-team",
                                    },
                                },
                            },
                            "declined": {
                                "summary": "Declined - nothing to fold yet",
                                "value": {
                                    "status": "no_history",
                                    "message": "This session has no stored history yet.",
                                    "compacted": False,
                                    "record": None,
                                },
                            },
                        }
                    }
                },
            },
            400: {"description": "Compaction is not supported for remote teams", "model": BadRequestResponse},
            404: {"description": "Team or session not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def compact_team_session(
        team_id: str,
        session_id: str,
        request: Request,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        if hasattr(request.state, "user_id") and request.state.user_id is not None:
            user_id = request.state.user_id

        try:
            team = get_team_by_id(
                team_id=team_id,
                teams=os.teams,
                db=os.db,
                registry=registry,
                create_fresh=True,
                user_id=get_scoped_user_id(request),
                strict=False,
                published_only=False,
            )
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error resolving team '{team_id}': {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")
        if isinstance(team, RemoteTeam):
            raise HTTPException(status_code=400, detail="Compaction is not supported for remote teams")

        # Scope the session read to the caller, so one user cannot compact another's session.
        scoped_user_id = get_scoped_user_id(request)
        effective_user_id = scoped_user_id or user_id

        # The session must belong to this team: the per-resource gate authorised team_id, not
        # whichever session id the client named.
        await verify_run_belongs_to_component(
            request,
            getattr(team, "db", None) or os.db,
            component_type="teams",
            component_id=team_id,
            session_id=session_id,
        )
        # A missing session is a 404, as on the other session routes. no_history is kept for a
        # session that exists but has nothing to fold yet.
        if await team.aget_session(session_id=session_id, user_id=effective_user_id) is None:
            raise HTTPException(status_code=404, detail=SESSION_NOT_FOUND)

        result = await team.acompact(session_id=session_id, user_id=effective_user_id)
        return result.to_dict()

    @router.get(
        "/teams",
        response_model=Union[List[TeamResponse], PaginatedResponse[TeamResponse]],
        response_model_exclude_none=True,
        tags=["Teams"],
        operation_id="get_teams",
        summary="List All Teams",
        description=(
            "Retrieve a comprehensive list of all teams configured in this OS instance.\n\n"
            "**Returns team information including:**\n"
            "- Team metadata (ID, name, description, execution mode)\n"
            "- Model configuration for team coordination\n"
            "- Team member roster with roles and capabilities\n"
            "- Knowledge sharing and memory configurations\n\n"
            "**Filtering:** `source=code` lists only teams defined in code, `source=studio` only "
            "stored (Studio-built) components. Default and `source=all`: both. `published_only=true` leaves "
            "out stored components that have no published version.\n\n"
            "**Pagination (opt-in):** pass `page` and/or `limit` to get a `PaginatedResponse` "
            "(`{data, meta}`). Without them the full list is returned as a plain array. At most 1000 "
            "stored components are listed, so `total_count` stops there."
        ),
        responses={
            200: {
                "description": "List of teams retrieved successfully",
                "content": {
                    "application/json": {
                        "example": [
                            {
                                "team_id": "basic-team",
                                "name": "Basic Team",
                                "mode": "coordinate",
                                "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI"},
                                "tools": [
                                    {
                                        "name": "transfer_task_to_member",
                                        "description": "Use this function to transfer a task to the selected team member.\nYou must provide a clear and concise description of the task the member should achieve AND the expected output.",
                                        "parameters": {
                                            "type": "object",
                                            "properties": {
                                                "member_id": {
                                                    "type": "string",
                                                    "description": "(str) The ID of the member to transfer the task to. Use only the ID of the member, not the ID of the team followed by the ID of the member.",
                                                },
                                                "task_description": {
                                                    "type": "string",
                                                    "description": "(str) A clear and concise description of the task the member should achieve.",
                                                },
                                                "expected_output": {
                                                    "type": "string",
                                                    "description": "(str) The expected output from the member (optional).",
                                                },
                                            },
                                            "additionalProperties": False,
                                            "required": ["member_id", "task_description"],
                                        },
                                    }
                                ],
                                "members": [
                                    {
                                        "agent_id": "basic-agent",
                                        "name": "Basic Agent",
                                        "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI gpt-4o"},
                                        "memory": {
                                            "app_name": "Memory",
                                            "app_url": None,
                                            "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI"},
                                        },
                                        "session_table": "agno_sessions",
                                        "memory_table": "agno_memories",
                                    }
                                ],
                                "enable_agentic_context": False,
                                "memory": {
                                    "app_name": "agno_memories",
                                    "app_url": "/memory/1",
                                    "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI"},
                                },
                                "async_mode": False,
                                "session_table": "agno_sessions",
                                "memory_table": "agno_memories",
                            }
                        ]
                    }
                },
            }
        },
    )
    async def get_teams(
        request: Request,
        source: Optional[ListSource] = Query(
            default=None, description="`code`, `studio` or `all` (default): which teams to list."
        ),
        page: Optional[int] = Query(default=None, ge=1, description="Page number (1-indexed). Opt-in pagination."),
        limit: Optional[int] = Query(default=None, ge=1, le=100, description="Teams per page. Opt-in pagination."),
        published_only: bool = Query(
            default=False, description="Leave out stored components that have no published version."
        ),
    ) -> Union[List[TeamResponse], PaginatedResponse[TeamResponse]]:
        """Return the list of all Teams present in the contextual OS"""
        # Filter teams based on user's scopes (only if authorization is enabled)
        if getattr(request.state, "authorization_enabled", False):
            from agno.os.auth import (
                afilter_resources_by_access,
                aget_accessible_resources,
                build_insufficient_permissions_detail,
            )

            # Check if user has any team scopes at all
            accessible_ids = await aget_accessible_resources(request, "teams")
            if not accessible_ids:
                required_scopes = getattr(request.state, "required_scopes", None)
                raise HTTPException(
                    status_code=403,
                    detail=build_insufficient_permissions_detail(required_scopes),
                )

            accessible_teams = await afilter_resources_by_access(request, os.teams or [], "teams")
        else:
            accessible_teams = os.teams or []

        # Code teams first, then stored ones: one ordered list, filtered by
        # source before slicing, so a page never overlaps or skips across the
        # two and total_count only counts what the route renders.
        entries: List[Any] = []
        if source != "studio":
            entries.extend(team for team in accessible_teams if isinstance(team, (Team, TeamFactory, RemoteTeam)))

        # Also list teams from database
        scoped_user_id = get_scoped_user_id(request)
        if source != "code" and os.db and isinstance(os.db, BaseDb):
            from agno.team.team import list_team_components

            # Exclude the ids this OS serves, which is what the code half
            # above renders. The registry is a superset - it also carries
            # rehydration context this route never lists - so subtracting it
            # would drop a stored team with nothing left to list it back.
            exclude_ids = {tid for t in os.teams or [] if (tid := getattr(t, "id", None)) is not None}
            # A stored component is published once it has a current version; code ones always list.
            stored = [
                StoredComponentRef(id=row["component_id"], row=row)
                for row in list_team_components(
                    db=os.db,
                    exclude_component_ids=exclude_ids or None,
                    user_id=scoped_user_id,
                )
                if not published_only or row.get("current_version") is not None
            ]
            # Apply the same RBAC filtering to stored teams: without it, a
            # caller whose scope excludes a team still saw its config here
            # (the agents endpoint already filters)
            if stored and getattr(request.state, "authorization_enabled", False):
                stored = await afilter_resources_by_access(request, stored, "teams")
            entries.extend(stored)

        # Slice before rebuilding or building responses: a stored team costs a
        # config read and a rehydration, and a RemoteTeam a network fetch.
        page_entries, meta = paginate_list(entries, page, limit)

        page_teams: List[Tuple[Any, bool]] = [
            (entry, False) for entry in page_entries if not isinstance(entry, StoredComponentRef)
        ]
        page_rows = [entry.row for entry in page_entries if isinstance(entry, StoredComponentRef)]
        if page_rows and isinstance(os.db, BaseDb):
            from agno.team.team import get_teams_from_components

            db_teams = get_teams_from_components(
                db=os.db, components=page_rows, registry=registry, user_id=scoped_user_id
            )
            page_teams.extend((db_team, True) for db_team in db_teams)

        teams: List[TeamResponse] = []
        for team, is_component in page_teams:
            if isinstance(team, Team):
                teams.append(await TeamResponse.from_team(team=team, is_component=is_component))
            elif isinstance(team, TeamFactory):
                teams.append(TeamResponse.from_factory(team))
            elif isinstance(team, RemoteTeam):
                teams.append(await team.get_team_config())

        if meta is None:
            return teams
        return PaginatedResponse(data=teams, meta=meta)

    @router.get(
        "/teams/{team_id}",
        response_model=TeamResponse,
        response_model_exclude_none=True,
        tags=["Teams"],
        operation_id="get_team",
        summary="Get Team Details",
        description=("Retrieve detailed configuration and member information for a specific team."),
        responses={
            200: {
                "description": "Team details retrieved successfully",
                "content": {
                    "application/json": {
                        "example": {
                            "team_id": "basic-team",
                            "name": "Basic Team",
                            "description": None,
                            "mode": "coordinate",
                            "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI"},
                            "tools": [
                                {
                                    "name": "transfer_task_to_member",
                                    "description": "Use this function to transfer a task to the selected team member.\nYou must provide a clear and concise description of the task the member should achieve AND the expected output.",
                                    "parameters": {
                                        "type": "object",
                                        "properties": {
                                            "member_id": {
                                                "type": "string",
                                                "description": "(str) The ID of the member to transfer the task to. Use only the ID of the member, not the ID of the team followed by the ID of the member.",
                                            },
                                            "task_description": {
                                                "type": "string",
                                                "description": "(str) A clear and concise description of the task the member should achieve.",
                                            },
                                            "expected_output": {
                                                "type": "string",
                                                "description": "(str) The expected output from the member (optional).",
                                            },
                                        },
                                        "additionalProperties": False,
                                        "required": ["member_id", "task_description"],
                                    },
                                }
                            ],
                            "instructions": None,
                            "members": [
                                {
                                    "agent_id": "basic-agent",
                                    "name": "Basic Agent",
                                    "description": None,
                                    "instructions": None,
                                    "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI gpt-4o"},
                                    "tools": None,
                                    "memory": {
                                        "app_name": "Memory",
                                        "app_url": None,
                                        "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI"},
                                    },
                                    "knowledge": None,
                                    "session_table": "agno_sessions",
                                    "memory_table": "agno_memories",
                                    "knowledge_table": None,
                                }
                            ],
                            "expected_output": None,
                            "dependencies": None,
                            "enable_agentic_context": False,
                            "memory": {
                                "app_name": "Memory",
                                "app_url": None,
                                "model": {"name": "OpenAIChat", "model": "gpt-4o", "provider": "OpenAI"},
                            },
                            "knowledge": None,
                            "async_mode": False,
                            "session_table": "agno_sessions",
                            "memory_table": "agno_memories",
                            "knowledge_table": None,
                        }
                    }
                },
            },
            404: {"description": "Team not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "read", "team_id"))],
    )
    async def get_team(team_id: str, request: Request) -> TeamResponse:
        # Factory teams: return factory metadata directly
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            return TeamResponse.from_factory(factory)

        try:
            team = get_team_by_id(
                team_id=team_id,
                teams=os.teams,
                db=os.db,
                registry=registry,
                create_fresh=True,
                user_id=get_scoped_user_id(request),
                published_only=False,
            )  # type: ignore[assignment]
        except ComponentRehydrationError as rehydration_error:
            raise HTTPException(status_code=rehydration_error.status_code, detail=str(rehydration_error))
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"Error resolving team '{team_id}': {e}")
            raise HTTPException(status_code=500, detail="Internal server error")
        if team is None:
            raise HTTPException(status_code=404, detail="Team not found")

        if isinstance(team, RemoteTeam):
            return await team.get_team_config()
        else:
            # As in the listing: one this OS was given is not a component, even when it was loaded from the db.
            return await TeamResponse.from_team(team=team, is_component=not is_served_from_code(team_id, os.teams))

    @router.get(
        "/teams/{team_id}/runs/{run_id}",
        tags=["Teams"],
        operation_id="get_team_run",
        summary="Get Team Run",
        description=(
            "Retrieve the status and output of a team run. Use this to poll for background run completion.\n\n"
            "Requires the `session_id` that was returned when the run was created."
        ),
        responses={
            200: {"description": "Run output retrieved successfully"},
            404: {"description": "Team or run not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def get_team_run(
        request: Request,
        team_id: str,
        run_id: str,
        session_id: str = Query(..., description="Session ID for the run"),
    ):
        # Factory teams
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            team = factory_row_handle(factory)  # type: ignore[assignment]
        else:
            try:
                team = get_team_by_id(
                    team_id=team_id,
                    teams=os.teams,
                    db=os.db,
                    registry=registry,
                    create_fresh=True,
                    user_id=get_scoped_user_id(request),
                    strict=False,
                    published_only=False,
                )  # type: ignore[assignment]
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error resolving team '{team_id}': {e}")
                raise HTTPException(status_code=500, detail="Internal server error")
            if team is None:
                raise HTTPException(status_code=404, detail="Team not found")
            if isinstance(team, RemoteTeam):
                raise HTTPException(status_code=400, detail="Run polling is not supported for remote teams")

        user_id = get_scoped_user_id(request)

        # Verify session belongs to this team BEFORE loading the run. See
        # get_agent_run for the cross-component bypass this blocks.
        if hasattr(team, "aget_session"):
            session = await team.aget_session(session_id=session_id, user_id=user_id)  # type: ignore[union-attr]
            if session is None:
                # The acceptance is the committed ticket; the run row (and on
                # a fresh session, the session row) lands a beat later. A 404
                # inside that beat reports an accepted run as nonexistent -
                # answer from the ticket instead, tenant-checked, fail-closed.
                ticket_view = await aticket_poll_fallback(
                    getattr(request.app.state, "queue_worker", None),
                    run_id,
                    session_id,
                    "team",
                    team_id,
                    user_id,
                    user_scoped=user_id is not None,
                )
                if ticket_view is not None:
                    return ticket_view
                raise HTTPException(status_code=404, detail="Run not found")
            assert_session_matches_component(session, "teams", team_id, not_found_detail="Run not found")

        run_output = await team.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)  # type: ignore[union-attr]
        if run_output is None:
            ticket_view = await aticket_poll_fallback(
                getattr(request.app.state, "queue_worker", None),
                run_id,
                session_id,
                "team",
                team_id,
                user_id,
                user_scoped=user_id is not None,
            )
            if ticket_view is not None:
                return ticket_view
            raise HTTPException(status_code=404, detail="Run not found")

        # Per-resource RBAC: the run must explicitly belong to the path team.
        # Fail closed when team_id is missing (e.g. a nested agent run within
        # the team's session).
        if not run_matches_component(run_output, "teams", team_id):
            raise HTTPException(status_code=404, detail="Run not found")

        queue_worker = getattr(request.app.state, "queue_worker", None)
        body = await areport_live_ticket(queue_worker, run_id, public_payload(run_output.to_dict()))
        return await aattach_waiting_on(queue_worker, run_id, body)

    @router.get(
        "/teams/{team_id}/runs/{run_id}/checkpoints",
        tags=["Teams"],
        operation_id="list_team_run_checkpoints",
        summary="List Team Run Checkpoints",
        description=(
            "List FE-friendly continuation boundaries derived from the current stored team run. "
            "No separate checkpoint table is used; entries are inferred from message-level "
            "checkpoint markers and the terminal end of the transcript."
        ),
        responses={
            200: {"description": "Run checkpoints retrieved successfully"},
            404: {"description": "Team or run not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def list_team_run_checkpoints(
        request: Request,
        team_id: str,
        run_id: str,
        session_id: str = Query(..., description="Session ID for the run"),
    ):
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            team = factory_row_handle(factory)  # type: ignore[assignment]
        else:
            try:
                team = get_team_by_id(
                    team_id=team_id,
                    teams=os.teams,
                    db=os.db,
                    registry=registry,
                    create_fresh=True,
                    user_id=get_scoped_user_id(request),
                    strict=False,
                    published_only=False,
                )  # type: ignore[assignment]
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error resolving team '{team_id}': {e}")
                raise HTTPException(status_code=500, detail="Internal server error")
            if team is None:
                raise HTTPException(status_code=404, detail="Team not found")
            if isinstance(team, RemoteTeam):
                raise HTTPException(status_code=400, detail="Checkpoint listing is not supported for remote teams")

        user_id = get_scoped_user_id(request)
        if hasattr(team, "aget_session"):
            session = await team.aget_session(session_id=session_id, user_id=user_id)  # type: ignore[union-attr]
            if session is None:
                raise HTTPException(status_code=404, detail="Run not found")
            assert_session_matches_component(session, "teams", team_id, not_found_detail="Run not found")

        run_output = await team.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)  # type: ignore[union-attr]
        if run_output is None or not run_matches_component(run_output, "teams", team_id):
            raise HTTPException(status_code=404, detail="Run not found")

        return {
            "run_id": run_id,
            "session_id": session_id,
            "checkpoints": list_run_checkpoints(run_output),
        }

    @router.get(
        "/teams/{team_id}/runs/{run_id}/checkpoints/{message_index}",
        tags=["Teams"],
        operation_id="get_team_run_checkpoint_snapshot",
        summary="Get Team Run Checkpoint Snapshot",
        description=(
            "Return a derived team run snapshot truncated at a message boundary. "
            "Use the returned message_index as `continue_from` when continuing this run."
        ),
        responses={
            200: {"description": "Run checkpoint snapshot retrieved successfully"},
            400: {"description": "Invalid checkpoint message index", "model": BadRequestResponse},
            404: {"description": "Team or run not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def get_team_run_checkpoint_snapshot(
        request: Request,
        team_id: str,
        run_id: str,
        message_index: int,
        session_id: str = Query(..., description="Session ID for the run"),
    ):
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            team = factory_row_handle(factory)  # type: ignore[assignment]
        else:
            try:
                team = get_team_by_id(
                    team_id=team_id,
                    teams=os.teams,
                    db=os.db,
                    registry=registry,
                    create_fresh=True,
                    user_id=get_scoped_user_id(request),
                    strict=False,
                    published_only=False,
                )  # type: ignore[assignment]
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error resolving team '{team_id}': {e}")
                raise HTTPException(status_code=500, detail="Internal server error")
            if team is None:
                raise HTTPException(status_code=404, detail="Team not found")
            if isinstance(team, RemoteTeam):
                raise HTTPException(status_code=400, detail="Checkpoint snapshots are not supported for remote teams")

        user_id = get_scoped_user_id(request)
        if hasattr(team, "aget_session"):
            session = await team.aget_session(session_id=session_id, user_id=user_id)  # type: ignore[union-attr]
            if session is None:
                raise HTTPException(status_code=404, detail="Run not found")
            assert_session_matches_component(session, "teams", team_id, not_found_detail="Run not found")

        run_output = await team.aget_run_output(run_id=run_id, session_id=session_id, user_id=user_id)  # type: ignore[union-attr]
        if run_output is None or not run_matches_component(run_output, "teams", team_id):
            raise HTTPException(status_code=404, detail="Run not found")

        try:
            return build_run_checkpoint_snapshot(run_output, message_index)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

    @router.get(
        "/teams/{team_id}/runs",
        tags=["Teams"],
        operation_id="list_team_runs",
        summary="List Team Runs",
        description=(
            "List runs for a team within a session, optionally filtered by status.\n\n"
            "Useful for monitoring background runs and viewing run history."
        ),
        responses={
            200: {"description": "List of runs retrieved successfully"},
            404: {"description": "Team not found", "model": NotFoundResponse},
        },
        dependencies=[Depends(require_resource_access("teams", "run", "team_id"))],
    )
    async def list_team_runs(
        request: Request,
        team_id: str,
        session_id: str = Query(..., description="Session ID to list runs for"),
        status: Optional[str] = Query(None, description="Filter by run status (PENDING, RUNNING, COMPLETED, ERROR)"),
    ):
        from agno.os.schema import TeamRunSchema

        # Factory teams
        factory = find_factory_by_id(team_id, os.teams)
        if factory:
            team = factory_row_handle(factory)  # type: ignore[assignment]
        else:
            try:
                team = get_team_by_id(
                    team_id=team_id,
                    teams=os.teams,
                    db=os.db,
                    registry=registry,
                    create_fresh=True,
                    user_id=get_scoped_user_id(request),
                    strict=False,
                    published_only=False,
                )  # type: ignore[assignment]
            except HTTPException:
                raise
            except Exception as e:
                logger.error(f"Error resolving team '{team_id}': {e}")
                raise HTTPException(status_code=500, detail="Internal server error")
            if team is None:
                raise HTTPException(status_code=404, detail="Team not found")
            if isinstance(team, RemoteTeam):
                raise HTTPException(status_code=400, detail="Run listing is not supported for remote teams")

        # Read-only session lookup so we don't manufacture a session for a
        # user/team that shouldn't own it.
        user_id = get_scoped_user_id(request)
        if not hasattr(team, "aget_session"):
            raise HTTPException(status_code=501, detail="This team does not support run listing")
        session = await team.aget_session(session_id=session_id, user_id=user_id)  # type: ignore[union-attr]
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found")

        # Per-resource RBAC: the session must explicitly belong to this team.
        # Fail closed when team_id is missing — an agent/workflow session
        # must not be reachable through a team route.
        assert_session_matches_component(session, "teams", team_id)

        runs = session.runs or []

        # Filter to runs that belong to this team. Team sessions can contain
        # nested agent runs from members, so fail closed when the run's
        # team_id doesn't explicitly match the path team.
        result = []
        for run in runs:
            if not run_matches_component(run, "teams", team_id):
                continue
            run_dict = public_payload(run.to_dict())
            if status and run_dict.get("status") != status:
                continue
            result.append(TeamRunSchema.from_dict(run_dict))

        return result

    return router
