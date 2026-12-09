import asyncio
from collections import OrderedDict
from contextlib import nullcontext
from time import monotonic, time, time_ns
from typing import Any, Dict, Literal, NamedTuple, Optional, Tuple, Type, Union
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from agno.agent.agent import Agent
from agno.agent.remote import RemoteAgent
from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.os.interfaces.msteams.helpers import (
    MSTeamsConfig,
    _ActivityDeduplicator,
    _format_exception,
    _markdown_blocks,
    _matches_mention,
    _MemberCache,
    _message_text,
    _with_image_skip_note,
    build_address,
    build_conversation_ref,
    create_conversation_async,
    download_attachments_async,
    extract_activity_content,
    find_destinations,
    get_member_async,
    images_to_attachments,
    merge_conversation_ref,
    save_conversation_ref,
    send_teams_message_async,
    typing_indicator_async,
    validate_member,
)
from agno.os.interfaces.msteams.security import (
    UserDirectoryUnavailableError,
    UserDisabledError,
    _matches_teams_tenant,
    get_or_provision_sender,
    resolve_principal_authorization,
    sender_roles,
    validate_bot_framework_jwt,
)
from agno.os.interfaces.msteams.stream import MSTeamsStream
from agno.os.middleware.jwt import is_reserved_principal
from agno.run.agent import RunEvent, RunOutput
from agno.run.authorization import RunAuthorization, authorization_scope
from agno.run.team import TeamRunEvent, TeamRunOutput
from agno.session.agent import AgentSession
from agno.session.team import TeamSession
from agno.session.workflow import WorkflowSession
from agno.team.remote import RemoteTeam
from agno.team.team import Team
from agno.utils.log import log_error, log_info, log_warning
from agno.workflow import RemoteWorkflow, Workflow

_ERROR_MESSAGE = "Sorry, there was an error processing your message. Please try again later."
_APPROVAL_MESSAGE = "This request needs an approval step, which isn't available in Microsoft Teams yet."
_SESSION_RESET_MESSAGE = "New conversation started!"
_UNREADABLE_FILE_MESSAGE = "I couldn't read that file. Please attach a fresh copy from your device in this chat."
_SHARED_FILE_MESSAGE = (
    "I can't read files attached in channels or group chats. "
    "Please attach the file from your device in a private chat with me, or paste the text here."
)
_ROSTER_UNAVAILABLE = "Teams could not be reached to check your account. Please try again."
_DIRECTORY_UNAVAILABLE = "The user directory is unavailable. Please try again later."
_OUTSIDER = "Your Teams account needs approval. Ask your admin to enable it on this AgentOS."
_DISABLED = "Your account on this AgentOS is disabled. Ask your admin to enable it."
_NO_ACCESS = "You don't have access to run this on AgentOS. Ask your admin for access."
_GENERIC_REFUSAL = "I can't run this for you. Check your private chat with me, or ask your admin."

_REASONING_SKIP_PREFIXES = ("Action:", "Next Action:", "Confidence:")


class _EngagedThreads:
    TTL_SECONDS = 24 * 60 * 60
    MAX_ENTRIES = 4096

    def __init__(self) -> None:
        self._threads: OrderedDict[Tuple[str, str], float] = OrderedDict()

    def engage(self, key: Tuple[str, str]) -> None:
        self._threads[key] = monotonic() + self.TTL_SECONDS
        self._threads.move_to_end(key)
        if len(self._threads) > self.MAX_ENTRIES:
            self._threads.popitem(last=False)

    def contains(self, key: Tuple[str, str]) -> bool:
        expires_at = self._threads.get(key)
        if expires_at is None:
            return False
        if expires_at <= monotonic():
            del self._threads[key]
            return False
        return True


def _mentions_bot(activity: dict) -> bool:
    recipient = activity.get("recipient")
    bot_id = recipient.get("id") if isinstance(recipient, dict) else None
    entities = activity.get("entities")
    return (
        isinstance(bot_id, str)
        and bool(bot_id)
        and isinstance(entities, list)
        and any(_matches_mention(entity, bot_id) for entity in entities)
    )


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
    streaming: bool = True,
    app_id: Optional[str] = None,
    app_password: Optional[str] = None,
    tenant_id: Optional[str] = None,
    request_timeout: int = 30,
    config: Optional[MSTeamsConfig] = None,
    max_file_size: int = 1_073_741_824,
    authorize_senders: bool = True,
    default_role: Optional[str] = None,
    users: Optional[Dict[str, str]] = None,
    resolve_user_identity: bool = False,
    reply_to_thread_after_mention: bool = False,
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
    member_cache = _MemberCache()
    engaged_threads = _EngagedThreads()
    mapped_users = users or {}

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

        background_tasks.add_task(process_activity, activity, request.app)
        return MSTeamsWebhookResponse(status="processing")

    async def _deliver_refusal(
        service_url: str,
        conversation_id: str,
        activity_id: Optional[str],
        bot_identity: Optional[dict],
        personal: bool,
        reason: str,
        principal: Optional[str] = None,
        recipient: Optional[dict] = None,
    ) -> None:
        if not personal and principal is not None and recipient is not None and session_config.has_db:
            try:
                ref, address, source_id = await find_destinations(
                    session_config.db, session_config.session_type, entity_id, principal, config, recipient=recipient
                )
                if ref is None and address is not None:
                    created = await create_conversation_async(address, config)
                    if created is not None:
                        created_id, created_url = created
                        ref = build_conversation_ref(created_url, created_id, address["bot_identity"], recipient)
                if ref is not None:
                    await send_teams_message_async(
                        ref["service_url"], ref["conversation_id"], reason, config, bot_identity=ref["bot_identity"]
                    )
                    if source_id:
                        await save_conversation_ref(
                            session_config.db, session_config.session_type, source_id, principal, ref
                        )
                    return
            except Exception as e:
                log_warning(f"Teams private refusal failed: {_format_exception(e)}", exc_info=False)
        await send_teams_message_async(
            service_url,
            conversation_id,
            reason if personal else _GENERIC_REFUSAL,
            config,
            reply_to_activity_id=activity_id,
            bot_identity=bot_identity,
        )

    async def _authorize_sender(
        app: FastAPI,
        sender: dict,
        service_url: str,
        conversation_id: str,
        activity_id: Optional[str],
        bot_identity: Optional[dict],
        personal: bool,
    ) -> Optional[Tuple[str, Optional[RunAuthorization], dict]]:
        from_id = sender.get("id")
        if not isinstance(from_id, str) or not from_id:
            await _deliver_refusal(
                service_url, conversation_id, activity_id, bot_identity, personal, _ROSTER_UNAVAILABLE
            )
            return None
        key = (service_url, conversation_id, from_id)
        cached = member_cache.get(key)
        member = cached if cached is not None else await get_member_async(service_url, conversation_id, from_id, config)
        validated = validate_member(member, from_id, sender.get("aadObjectId"))
        if cached is None:
            member_cache.set(key, validated)
        if validated is None:
            await _deliver_refusal(
                service_url, conversation_id, activity_id, bot_identity, personal, _ROSTER_UNAVAILABLE
            )
            return None

        tid, oid, member = validated
        identity = {"tenant_id": tid, "aad_object_id": oid}
        teams_user = f"{tid}:{oid}"
        mapped = mapped_users.get(teams_user)
        outsider = member.get("userRole") != "user" or tid.casefold() != config.tenant_id.casefold()
        upn = member.get("userPrincipalName")
        email = upn if not outsider and isinstance(upn, str) and upn.strip() else None
        principal = mapped if mapped is not None else (email if resolve_user_identity and email else teams_user)
        if is_reserved_principal(principal):
            log_warning("Teams sender refused: PermissionError")
            return None

        reason = None
        if mapped is None:
            name = member.get("name")
            try:
                row = await get_or_provision_sender(
                    app, principal, email=email, name=name if isinstance(name, str) else None, outsider=outsider
                )
            except Exception as e:
                log_warning(f"Teams sender provisioning failed: {_format_exception(e)}", exc_info=False)
                if outsider or getattr(app.state, "user_directory_fail_closed", False):
                    reason = _DIRECTORY_UNAVAILABLE
                row = None
            if reason is None and outsider and (row is None or row.get("disabled")):
                reason = _OUTSIDER

        if reason is None:
            try:
                roles = None if mapped is not None else await sender_roles(app, default_role, principal)
                authority = await resolve_principal_authorization(app, principal, f"{entity_type}s", entity_id, roles)
                return principal, authority, identity
            except UserDirectoryUnavailableError:
                reason = _DIRECTORY_UNAVAILABLE
            except UserDisabledError:
                reason = _DISABLED
            except PermissionError:
                reason = _NO_ACCESS

        await _deliver_refusal(
            service_url, conversation_id, activity_id, bot_identity, personal, reason, principal, identity
        )
        return None

    async def process_activity(activity: dict, app: FastAPI):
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
            or (not authorize_senders and (not isinstance(user_id, str) or not user_id))
        ):
            log_warning("Activity missing serviceUrl / conversation.id / from.id, skipping")
            return

        bot_id = bot_identity.get("id") if bot_identity else None
        if sender.get("role") == "bot" or (bot_id and sender.get("id") == bot_id):
            return
        chat_type = conversation.get("conversationType")
        personal = chat_type == "personal"
        if not personal:
            is_thread = chat_type == "channel" and ";messageid=" in conversation_id
            thread_key = (service_url, conversation_id)
            if _mentions_bot(activity):
                if reply_to_thread_after_mention and is_thread:
                    engaged_threads.engage(thread_key)
            elif not (reply_to_thread_after_mention and is_thread and engaged_threads.contains(thread_key)):
                return

        async def _keep_typing() -> None:
            while True:
                await typing_indicator_async(
                    service_url, conversation_id, config, activity_id, bot_identity=bot_identity
                )
                await asyncio.sleep(15)

        typing_task = None
        stream: Optional[MSTeamsStream] = None
        try:
            typing_task = asyncio.create_task(_keep_typing())

            identity = None
            authority = None
            if authorize_senders:
                checked = await _authorize_sender(
                    app, sender, service_url, conversation_id, activity_id, bot_identity, personal
                )
                if checked is None:
                    return
                user_id, authority, identity = checked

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

            inbound_image_ids = {image.id for image in media_kwargs.get("images", ()) if image.id}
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

            # Reasoning goes before the answer, and tags for people the message names need the whole reply
            tags_people = any(person_id != sender.get("id") for person_id in parsed.mention_ids.values())
            streaming_entity = (
                entity
                if streaming and not show_reasoning and not tags_people and isinstance(entity, (Agent, Team))
                else None
            )
            if streaming_entity is not None:
                stream = MSTeamsStream(
                    service_url,
                    conversation_id,
                    config,
                    reply_to_activity_id=activity_id,
                    bot_identity=bot_identity,
                )
            with authorization_scope(lambda: authority) if authority is not None else nullcontext():
                if streaming_entity is None or stream is None:
                    response = await entity.arun(parsed.text, stream=False, **run_kwargs)  # type: ignore[union-attr]
                else:
                    final: Optional[Union[RunOutput, TeamRunOutput]] = None
                    run_error = None
                    async for event in streaming_entity.arun(
                        parsed.text, stream=True, stream_events=True, yield_run_output=True, **run_kwargs
                    ):
                        if isinstance(event, (RunOutput, TeamRunOutput)):
                            final = event
                            continue
                        # A Team's members, and nested Teams, stream their own events; only the leader's are the reply
                        member = isinstance(streaming_entity, Team) and (
                            getattr(event, "team_id", None) is None or getattr(event, "parent_run_id", None) is not None
                        )
                        if event.event in (RunEvent.tool_call_started.value, TeamRunEvent.tool_call_started.value):
                            tool = getattr(event, "tool", None)
                            tool_name = tool.tool_name if tool is not None else None
                            # The leader's hand-off to a member is shown by the member's own tools
                            if tool_name and not tool_name.startswith("delegate_task_to_member"):
                                name = getattr(event, "agent_name", None) if member else None
                                # Text written before a tool runs is shown before the tool's wait
                                await stream.flush()
                                await stream.inform(f"Running {name}: {tool_name}" if name else f"Running {tool_name}")
                        elif member:
                            continue
                        elif event.event in (RunEvent.run_content.value, TeamRunEvent.run_content.value):
                            content = getattr(event, "content", None)
                            if isinstance(content, str) and content:
                                typing_task.cancel()
                                await stream.append(content)
                        elif event.event in (RunEvent.run_error.value, TeamRunEvent.run_error.value):
                            run_error = event
                    if final is None and run_error is not None:
                        await stream.stop(notice=_ERROR_MESSAGE)
                        log_warning("MSTeams run did not complete")
                        return
                    if final is None:
                        raise RuntimeError("Streamed run ended without its run output")
                    response = final

            address = (
                build_address(service_url, bot_identity, **identity)
                if identity is not None
                and bot_identity
                and isinstance(bot_identity.get("id"), str)
                and bot_identity["id"]
                else None
            )
            if session_config.has_db and (personal or address is not None):
                try:
                    # By exact session_id, not latest-by-user: concurrent messages
                    # from one user would otherwise land the ref on the other run's
                    # session. `or session_id` covers the cancellation path, whose
                    # RunOutput carries none.
                    run_session_id = response.session_id or session_id
                    current = await entity.aget_session(session_id=run_session_id)  # type: ignore[union-attr]
                    if current is not None:
                        data = dict(current.session_data or {})
                        if personal:
                            ref = build_conversation_ref(service_url, conversation_id, bot_identity, identity)
                            data = merge_conversation_ref(data, ref)
                        if address is not None:
                            data["msteams_address"] = address
                        current.session_data = data
                        # aget_session returns the session union; each entity's
                        # asave_session narrows to its own type, which mypy cannot see.
                        await entity.asave_session(current)  # type: ignore[union-attr, arg-type]
                except Exception as e:
                    log_warning(
                        f"Could not persist conversation reference (non-fatal): {_format_exception(e)}", exc_info=False
                    )

            if response.status in ("ERROR", "CANCELLED"):
                if stream is not None:
                    await stream.stop(notice=_ERROR_MESSAGE)
                else:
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
                if stream is not None:
                    await stream.stop(notice=_APPROVAL_MESSAGE)
                else:
                    await send_teams_message_async(
                        service_url,
                        conversation_id,
                        _APPROVAL_MESSAGE,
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

            attachments, skipped_images = await images_to_attachments(
                getattr(response, "images", None),
                inbound_image_ids,
                allow_filepath=not isinstance(entity, (RemoteAgent, RemoteTeam, RemoteWorkflow)),
            )
            reply = response.content if stream is None else None
            if skipped_images:
                reply = _with_image_skip_note(reply)
            if stream is not None or reply or attachments:
                try:
                    if stream is not None:
                        await stream.stop(_message_text(response.content) or None)
                    if reply or attachments:
                        await send_teams_message_async(
                            service_url,
                            conversation_id,
                            reply,
                            config,
                            reply_to_activity_id=activity_id,
                            bot_identity=bot_identity,
                            mention_ids=parsed.mention_ids,
                            attachments=attachments,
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
                if stream is not None and not stream.closed:
                    await stream.stop(notice=_ERROR_MESSAGE)
                    return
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
        finally:
            if stream is not None:
                stream.close()
            if typing_task is not None:
                typing_task.cancel()
                await asyncio.gather(typing_task, return_exceptions=True)

    return router
