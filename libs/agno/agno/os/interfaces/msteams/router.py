import asyncio
from time import time, time_ns
from typing import Any, Literal, NamedTuple, Optional, Type, Union
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel, Field

from agno.agent.agent import Agent
from agno.agent.remote import RemoteAgent
from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.os.interfaces.msteams.helpers import (
    MSTeamsConfig,
    _ActivityDeduplicator,
    _format_exception,
    _markdown_blocks,
    build_conversation_ref,
    download_attachments_async,
    extract_activity_content,
    merge_conversation_ref,
    send_teams_message_async,
    typing_indicator_async,
)
from agno.os.interfaces.msteams.security import _matches_teams_tenant, validate_bot_framework_jwt
from agno.session.agent import AgentSession
from agno.session.team import TeamSession
from agno.session.workflow import WorkflowSession
from agno.team.remote import RemoteTeam
from agno.team.team import Team
from agno.utils.log import log_error, log_info, log_warning
from agno.workflow import RemoteWorkflow, Workflow

_ERROR_MESSAGE = "Sorry, there was an error processing your message. Please try again later."
_SESSION_RESET_MESSAGE = "New conversation started!"
_UNREADABLE_FILE_MESSAGE = "I couldn't read that file. Please attach a fresh copy from your device in this chat."
_SHARED_FILE_MESSAGE = (
    "I can't read files attached in channels or group chats. "
    "Please attach the file from your device in a private chat with me, or paste the text here."
)

_REASONING_SKIP_PREFIXES = ("Action:", "Next Action:", "Confidence:")


class _SessionConfig(NamedTuple):
    session_type: SessionType
    session_class: Type[Any]
    id_field: str
    db: Any
    has_db: bool
    is_async_db: bool


_SESSION_DISPATCH = {
    "agent": (SessionType.AGENT, AgentSession, "agent_id"),
    "team": (SessionType.TEAM, TeamSession, "team_id"),
    "workflow": (SessionType.WORKFLOW, WorkflowSession, "workflow_id"),
}


def _resolve_session_config(entity: Any, entity_type: str) -> _SessionConfig:
    session_type, session_class, id_field = _SESSION_DISPATCH[entity_type]
    db = getattr(entity, "db", None)
    return _SessionConfig(
        session_type=session_type,
        session_class=session_class,
        id_field=id_field,
        db=db,
        has_db=isinstance(db, (BaseDb, AsyncBaseDb)),
        is_async_db=isinstance(db, AsyncBaseDb),
    )


def _format_reasoning(text: str) -> str:
    lines = []
    for block, fenced in _markdown_blocks(text):
        if fenced:
            lines.append(block)
            continue
        for line in block.splitlines(keepends=True):
            stripped = line.strip()
            if line.startswith(("    ", "\t")) or (
                stripped not in ("—", "---") and not stripped.startswith(_REASONING_SKIP_PREFIXES)
            ):
                lines.append(line)
    return "".join(lines)


class MSTeamsWebhookResponse(BaseModel):
    status: str = Field(default="ok", description="Processing status")


def attach_routes(
    router: APIRouter,
    agent: Optional[Union[Agent, RemoteAgent]] = None,
    team: Optional[Union[Team, RemoteTeam]] = None,
    workflow: Optional[Union[Workflow, RemoteWorkflow]] = None,
    show_reasoning: bool = False,
    send_user_id_to_context: bool = False,
    app_id: Optional[str] = None,
    app_password: Optional[str] = None,
    tenant_id: Optional[str] = None,
    request_timeout: int = 30,
    config: Optional[MSTeamsConfig] = None,
    max_file_size: int = 1_073_741_824,
) -> APIRouter:
    if agent is None and team is None and workflow is None:
        raise ValueError("Either agent, team, or workflow must be provided.")

    entity = agent or team or workflow
    entity_type: Literal["agent", "team", "workflow"] = "agent" if agent else "team" if team else "workflow"
    raw_name = getattr(entity, "name", None)
    entity_name = raw_name if isinstance(raw_name, str) else entity_type
    op_suffix = entity_name.lower().replace(" ", "_")
    entity_id = getattr(entity, "id", None) or entity_name

    session_config = _resolve_session_config(entity, entity_type)
    deduplicator = _ActivityDeduplicator()

    # The interface passes its own config so the cached bot token is shared with
    # the proactive-alert path; built here only when the router is used directly.
    if config is None:
        config = MSTeamsConfig.init(
            app_id=app_id,
            app_password=app_password,
            tenant_id=tenant_id,
            request_timeout=request_timeout,
        )

    @router.get("/status", operation_id=f"msteams_status_{op_suffix}")
    async def status():
        return {"status": "available"}

    @router.post(
        "/messages",
        operation_id=f"msteams_webhook_{op_suffix}",
        name="msteams_webhook",
        description="Process inbound Microsoft Teams Bot Framework activities",
        response_model=MSTeamsWebhookResponse,
        responses={
            200: {"description": "Activity accepted"},
            403: {"description": "Invalid Bot Framework JWT or unauthorized Teams activity"},
        },
    )
    async def webhook(request: Request, background_tasks: BackgroundTasks):
        try:
            activity = await request.json()
        except Exception as e:
            log_warning(f"Malformed activity payload: {_format_exception(e)}", exc_info=False)
            raise HTTPException(status_code=400, detail="Invalid JSON body")

        if not isinstance(activity, dict):
            raise HTTPException(status_code=400, detail="Activity must be a JSON object")

        claims = await validate_bot_framework_jwt(
            request.headers.get("Authorization"), config.app_id, activity.get("serviceUrl"), activity.get("channelId")
        )
        if claims is None:
            log_warning("Rejected inbound Teams activity: JWT validation failed")
            raise HTTPException(status_code=403, detail="Invalid Bot Framework token")

        if config.app_id and not _matches_teams_tenant(activity, config.tenant_id):
            log_warning("Rejected inbound Teams activity: channel or tenant not allowed")
            raise HTTPException(status_code=403, detail="Invalid Bot Framework token")

        activity_id = activity.get("id")
        conversation = activity.get("conversation")
        conversation_id = conversation.get("id") if isinstance(conversation, dict) else None
        if (
            isinstance(conversation_id, str)
            and conversation_id.strip()
            and isinstance(activity_id, str)
            and activity_id.strip()
            and deduplicator.is_duplicate(conversation_id, activity_id)
        ):
            return MSTeamsWebhookResponse(status="duplicate")

        background_tasks.add_task(process_activity, activity)
        return MSTeamsWebhookResponse(status="processing")

    async def process_activity(activity: dict):
        activity_type = activity.get("type")
        service_url = activity.get("serviceUrl")
        conversation = activity.get("conversation")
        conversation = conversation if isinstance(conversation, dict) else {}
        conversation_id = conversation.get("id")
        activity_id = activity.get("id")
        sender = activity.get("from")
        sender = sender if isinstance(sender, dict) else {}
        user_id = sender.get("aadObjectId") or sender.get("id")
        recipient = activity.get("recipient")
        bot_identity: Optional[dict] = recipient if isinstance(recipient, dict) else None

        if activity_type in ("conversationUpdate", "contactRelationUpdate"):
            return

        if activity_type != "message":
            log_info("Ignoring non-message activity")
            return

        if (
            not isinstance(service_url, str)
            or not service_url
            or not isinstance(conversation_id, str)
            or not conversation_id
            or not isinstance(user_id, str)
            or not user_id
        ):
            log_warning("Activity missing serviceUrl / conversation.id / from.id, skipping")
            return

        try:
            await typing_indicator_async(service_url, conversation_id, config, activity_id, bot_identity=bot_identity)

            parsed = extract_activity_content(activity)
            if parsed is None or not (
                parsed.text or parsed.image_attachments or parsed.file_attachments or parsed.has_html_attachment
            ):
                await send_teams_message_async(
                    service_url,
                    conversation_id,
                    "Sorry, that message type isn't supported yet." if parsed is None else "Hi! How can I help?",
                    config,
                    reply_to_activity_id=activity_id,
                    bot_identity=bot_identity,
                    mention_ids=parsed.mention_ids if parsed else None,
                )
                return

            session_scope = f"msteams:{entity_id}:{conversation_id}:{user_id}"
            if parsed.text.lower() == "/new":
                if not session_config.has_db:
                    await send_teams_message_async(
                        service_url,
                        conversation_id,
                        "Session reset requires storage to be configured.",
                        config,
                        reply_to_activity_id=activity_id,
                        bot_identity=bot_identity,
                    )
                    return
                try:
                    new_session_id = f"{session_scope}:{time_ns() // 1_000_000:013d}{uuid4().hex[:4]}"
                    now = int(time())
                    new_session = session_config.session_class(
                        session_id=new_session_id,
                        user_id=user_id,
                        created_at=now,
                        updated_at=now,
                        **{session_config.id_field: entity_id},
                    )
                    if session_config.is_async_db:
                        await session_config.db.upsert_session(new_session)
                    else:
                        await asyncio.to_thread(session_config.db.upsert_session, new_session)
                    await send_teams_message_async(
                        service_url,
                        conversation_id,
                        _SESSION_RESET_MESSAGE,
                        config,
                        reply_to_activity_id=activity_id,
                        bot_identity=bot_identity,
                    )
                except Exception as e:
                    log_warning(f"Failed to persist /new session: {_format_exception(e)}", exc_info=False)
                    await send_teams_message_async(
                        service_url,
                        conversation_id,
                        _ERROR_MESSAGE,
                        config,
                        reply_to_activity_id=activity_id,
                        bot_identity=bot_identity,
                    )
                return

            log_info("Processing Teams message")

            session_id = session_scope
            if session_config.has_db:
                try:
                    session_filter = dict(
                        session_type=session_config.session_type,
                        user_id=user_id,
                        component_id=entity_id,
                        # created_at, not updated_at: upsert rewrites updated_at on every
                        # save, so a run still in flight when `/new` arrives re-stamps the
                        # old session to that same second and re-entrenches it.
                        sort_by="created_at",
                        sort_order="desc",
                        deserialize=False,
                    )
                    page = 1
                    page_size = 50
                    newest: Optional[tuple[int, str]] = None
                    while True:
                        if session_config.is_async_db:
                            results = await session_config.db.get_sessions(**session_filter, limit=page_size, page=page)
                        else:
                            results = await asyncio.to_thread(
                                session_config.db.get_sessions, **session_filter, limit=page_size, page=page
                            )
                        rows, total = results if isinstance(results, tuple) else (results, len(results))
                        for row in rows:
                            created_at, candidate = row["created_at"], row["session_id"]
                            if newest is not None and created_at < newest[0]:
                                break
                            if candidate == session_scope or candidate.startswith(session_scope + ":"):
                                # Reset IDs sort chronologically among same-second rows, even across pages.
                                newest = max(newest, (created_at, candidate)) if newest else (created_at, candidate)
                        if not rows or page * page_size >= total or (newest and rows[-1]["created_at"] < newest[0]):
                            break
                        page += 1
                    if newest is not None:
                        session_id = newest[1]
                except Exception as e:
                    log_warning(f"Session lookup failed, using default: {_format_exception(e)}", exc_info=False)

            media_kwargs, skipped_media = await download_attachments_async(
                parsed, config, service_url=service_url, max_file_size=max_file_size
            )
            if parsed.has_html_attachment or skipped_media:
                scope = conversation.get("conversationType")
                if parsed.has_html_attachment or scope in ("channel", "groupChat"):
                    notice = _SHARED_FILE_MESSAGE
                else:
                    notice = _UNREADABLE_FILE_MESSAGE
                await send_teams_message_async(
                    service_url,
                    conversation_id,
                    notice,
                    config,
                    reply_to_activity_id=activity_id,
                    bot_identity=bot_identity,
                )
                if not parsed.text:
                    return

            run_kwargs: dict = {
                "user_id": user_id,
                "session_id": session_id,
                **media_kwargs,
            }

            if send_user_id_to_context:
                run_kwargs["dependencies"] = {
                    "Teams user id": user_id,
                    "Teams conversation id": conversation_id,
                }
                run_kwargs["add_dependencies_to_context"] = True

            async def _keep_typing():
                try:
                    while True:
                        await asyncio.sleep(15)
                        await typing_indicator_async(
                            service_url, conversation_id, config, activity_id, bot_identity=bot_identity
                        )
                except asyncio.CancelledError:
                    pass

            typing_task = asyncio.create_task(_keep_typing())
            try:
                response = await entity.arun(parsed.text, stream=False, **run_kwargs)  # type: ignore[union-attr]
            finally:
                typing_task.cancel()

            if session_config.has_db and conversation.get("conversationType") == "personal":
                try:
                    # By exact session_id, not latest-by-user: concurrent messages
                    # from one user would otherwise land the ref on the other run's
                    # session. `or session_id` covers the cancellation path, whose
                    # RunOutput carries none.
                    run_session_id = response.session_id or session_id
                    current = await entity.aget_session(session_id=run_session_id)  # type: ignore[union-attr]
                    if current is not None:
                        ref = build_conversation_ref(service_url, conversation_id, bot_identity)
                        current.session_data = merge_conversation_ref(current.session_data, ref)
                        # aget_session returns the session union; each entity's
                        # asave_session narrows to its own type, which mypy cannot see.
                        await entity.asave_session(current)  # type: ignore[union-attr, arg-type]
                except Exception as e:
                    log_warning(
                        f"Could not persist conversation reference (non-fatal): {_format_exception(e)}", exc_info=False
                    )

            if response.status in ("ERROR", "CANCELLED"):
                await send_teams_message_async(
                    service_url,
                    conversation_id,
                    _ERROR_MESSAGE,
                    config,
                    reply_to_activity_id=activity_id,
                    bot_identity=bot_identity,
                )
                log_warning("MSTeams run did not complete")
                return

            if getattr(response, "is_paused", False):
                log_warning("MSTeams run needs approval")
                await send_teams_message_async(
                    service_url,
                    conversation_id,
                    "This request needs an approval step, which isn't available in Microsoft Teams yet.",
                    config,
                    reply_to_activity_id=activity_id,
                    bot_identity=bot_identity,
                )
                return

            if show_reasoning and hasattr(response, "reasoning_content") and response.reasoning_content:
                reasoning = _format_reasoning(response.reasoning_content)
                if reasoning:
                    await send_teams_message_async(
                        service_url,
                        conversation_id,
                        reasoning,
                        config,
                        reply_to_activity_id=activity_id,
                        italics=True,
                        bot_identity=bot_identity,
                    )

            if response.content:
                try:
                    await send_teams_message_async(
                        service_url,
                        conversation_id,
                        response.content,
                        config,
                        reply_to_activity_id=activity_id,
                        bot_identity=bot_identity,
                        mention_ids=parsed.mention_ids,
                    )
                except Exception as e:
                    log_error(f"Final Teams reply failed: {_format_exception(e)}", exc_info=False)
                    try:
                        await send_teams_message_async(
                            service_url,
                            conversation_id,
                            "Sorry, I couldn't deliver my reply. Please ask again.",
                            config,
                            reply_to_activity_id=activity_id,
                            bot_identity=bot_identity,
                            retry=False,
                        )
                    except Exception as notice_error:
                        log_error(f"Teams delivery notice failed: {_format_exception(notice_error)}", exc_info=False)

        except Exception as e:
            log_error(f"Error processing Teams activity: {_format_exception(e)}", exc_info=False)
            try:
                await send_teams_message_async(
                    service_url,
                    conversation_id,
                    _ERROR_MESSAGE,
                    config,
                    reply_to_activity_id=activity_id,
                    bot_identity=bot_identity,
                )
            except Exception as send_error:
                log_error(f"Error sending error message: {_format_exception(send_error)}", exc_info=False)

    return router
