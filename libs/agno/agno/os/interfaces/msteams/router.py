import asyncio
from contextlib import nullcontext
from typing import Any, Awaitable, Callable, Dict, Literal, Optional, Set, Tuple, Union

from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from agno.agent.agent import Agent
from agno.agent.remote import RemoteAgent
from agno.os.interfaces.msteams.formatting import _format_reasoning
from agno.os.interfaces.msteams.helpers import (
    MSTeamsConfig,
    _format_exception,
    _maybe_delivered,
    _plain_code,
    download_attachments_async,
    extract_activity_content,
    get_member,
    images_to_attachments,
    send_teams_message_async,
    typing_indicator_async,
    with_image_skip_note,
)
from agno.os.interfaces.msteams.security import (
    UserDirectoryUnavailableError,
    UserDisabledError,
    _matches_teams_tenant,
    get_or_provision_sender,
    resolve_principal_authorization,
    sender_roles,
    token_matches_activity,
    validate_member,
    verify_bot_framework_token,
)
from agno.os.interfaces.msteams.state import (
    _ActivityDeduplicator,
    _MemberCache,
    _entity_id,
    _resolve_session_config,
    build_conversation_ref,
    find_chat_session,
    save_conversation_ref,
    start_new_session,
)
from agno.os.interfaces.msteams.stream import _MSTeamsStream
from agno.os.middleware.jwt import is_reserved_principal
from agno.run.agent import RunEvent, RunOutput
from agno.run.authorization import RunAuthorization, authorization_scope
from agno.run.base import RunStatus
from agno.run.team import TeamRunEvent, TeamRunOutput
from agno.run.workflow import WorkflowRunEvent, WorkflowRunOutput
from agno.team.remote import RemoteTeam
from agno.team.team import Team
from agno.utils.log import log_debug, log_error, log_info, log_warning
from agno.workflow import RemoteWorkflow, Workflow

_ERROR_MESSAGE = "Sorry, there was an error processing your message. Please try again later."
_APPROVAL_MESSAGE = "This request needs an approval step, which isn't available in Microsoft Teams yet."
_SESSION_RESET_MESSAGE = "New conversation started!"
_NEW_UNAVAILABLE_MESSAGE = "Starting a new conversation isn't available for this bot."
_PERSONAL_CHAT_ONLY_MESSAGE = "I only work in personal chats for now. Please message me directly."
_UNREADABLE_FILE_MESSAGE = "I couldn't read that file. Please attach a fresh copy from your device in this chat."
_TOO_LARGE_FILE_MESSAGE = (
    "That file is too large for me to read (limit: {limit}). Please send a smaller file, or paste the part you need."
)
# Why a sender is not run; never their account, roles or an error
_ROSTER_UNAVAILABLE = "Teams could not be reached to check your account. Please try again."
_DIRECTORY_UNAVAILABLE = "The user directory is unavailable. Please try again later."
_OUTSIDER = "Your Teams account needs approval. Ask your admin to enable it on this AgentOS."
_DISABLED = "Your account on this AgentOS is disabled. Ask your admin to enable it."
_NO_ACCESS = "You don't have access to run this on AgentOS. Ask your admin for access."


class _Reply:
    """Messages to the chat one activity came from, each a reply to that activity and sent as the bot."""

    def __init__(
        self, service_url: str, conversation_id: str, config: MSTeamsConfig, activity_id: Any, bot_identity: Any
    ) -> None:
        self.service_url = service_url
        self.conversation_id = conversation_id
        self.config = config
        self.activity_id = activity_id
        self.bot_identity = bot_identity

    async def send(self, text: Any, **kwargs: Any) -> None:
        await send_teams_message_async(
            self.service_url,
            self.conversation_id,
            text,
            self.config,
            reply_to_activity_id=self.activity_id,
            bot_identity=self.bot_identity,
            **kwargs,
        )


class _Typing:
    """The typing indicator of one reply.

    Shown from the start of the run and every 15 seconds until the reply's first words (and again while a tool runs
    after them), and never waited on: a slow typing request must not hold up the reply.
    """

    def __init__(self, show: Callable[[], Awaitable[None]]) -> None:
        self._show = show
        self._task: Optional["asyncio.Task[None]"] = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._keep_typing())

    def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()

    async def _keep_typing(self) -> None:
        try:
            while True:
                await self._show()
                await asyncio.sleep(15)
        except asyncio.CancelledError:
            pass


async def _stream_run(
    entity: Union[Agent, Team], message: str, run_kwargs: dict, stream: _MSTeamsStream, typing: _Typing
) -> Union[RunOutput, TeamRunOutput, None]:
    """Stream an agent's or team's reply into `stream`; None when the run failed before its output (already noticed)."""
    final: Optional[Union[RunOutput, TeamRunOutput]] = None
    run_error = None
    # Set once the reply has text: Teams then shows no tool status, so typing covers a running tool
    writing = False
    async for event in entity.arun(message, stream=True, stream_events=True, yield_run_output=True, **run_kwargs):
        if isinstance(event, (RunOutput, TeamRunOutput)):
            final = event
            continue
        # A Team's members, and nested Teams, stream their own events; only the leader's are the reply
        member = isinstance(entity, Team) and (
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
                if writing:
                    typing.start()
                    writing = False
        elif member:
            continue
        elif event.event in (RunEvent.run_content.value, TeamRunEvent.run_content.value):
            content = getattr(event, "content", None)
            if isinstance(content, str) and content:
                typing.stop()
                writing = True
                await stream.append(content)
        elif event.event in (RunEvent.run_error.value, TeamRunEvent.run_error.value):
            run_error = event
    if final is None and run_error is not None:
        await stream.stop(notice=_ERROR_MESSAGE)
        log_warning(
            f"MSTeams: run did not complete: run_id={run_error.run_id}, status=ERROR, "
            f"error_type={_plain_code(getattr(run_error, 'error_type', None))}"
        )
        return None
    if final is None:
        raise RuntimeError("Streamed run ended without its run output")
    return final


# Workflow events whose step name shows as the status while the workflow runs
_WORKFLOW_STATUS_EVENTS = {
    WorkflowRunEvent.step_started.value,
    WorkflowRunEvent.steps_execution_started.value,
    WorkflowRunEvent.loop_execution_started.value,
    WorkflowRunEvent.parallel_execution_started.value,
    WorkflowRunEvent.condition_execution_started.value,
    WorkflowRunEvent.router_execution_started.value,
}
# The run status a workflow's closing event stands for
_WORKFLOW_ENDINGS = {
    WorkflowRunEvent.workflow_completed.value: RunStatus.completed,
    WorkflowRunEvent.workflow_error.value: RunStatus.error,
    WorkflowRunEvent.workflow_cancelled.value: RunStatus.cancelled,
    WorkflowRunEvent.workflow_paused.value: RunStatus.paused,
}


async def _stream_workflow(
    workflow: Workflow, message: str, run_kwargs: dict, stream: _MSTeamsStream, typing: _Typing
) -> WorkflowRunOutput:
    """Run a workflow showing its running step as the status; its answer arrives once, when it completes.

    The text and tools of the workflow's own agents stay hidden: the answer is the workflow's result, not their notes.
    """
    ended: Optional[WorkflowRunOutput] = None
    # Read to the end: the workflow saves its session after its closing event
    async for event in workflow.arun(message, stream=True, stream_events=True, **run_kwargs):
        step_name = getattr(event, "step_name", None)
        if event.event in _WORKFLOW_STATUS_EVENTS and isinstance(step_name, str) and step_name:
            await stream.inform(f"Running {step_name}")
        # The workflow's own first closing event: nested workflows close too, and a cancelled run closes twice
        elif ended is None and event.event in _WORKFLOW_ENDINGS and not getattr(event, "nested_depth", 0):
            typing.stop()
            content = getattr(event, "content", None)
            results = getattr(event, "step_results", None)
            if content is None and results:
                # Without a workflow-level answer, the last step's output is the answer
                content = results[-1].content
            status = _WORKFLOW_ENDINGS[event.event]
            run_output = getattr(event, "run_output", None)
            ended = WorkflowRunOutput(
                run_id=event.run_id,
                session_id=event.session_id,
                content=content if status == RunStatus.completed else None,
                # The same images a run that does not stream returns: its inputs and every step's
                images=getattr(run_output, "images", None) if status == RunStatus.completed else None,
                status=status,
            )
    if ended is None:
        raise RuntimeError("Streamed workflow ended without a closing event")
    return ended


def _format_size(size: int) -> str:
    for unit, scale in (("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)):
        if size >= scale:
            return f"{size / scale:.1f}".removesuffix(".0") + f" {unit}"
    return f"{size} bytes"


class MSTeamsWebhookResponse(BaseModel):
    status: str = Field(default="ok", description="Processing status")


def attach_routes(
    router: APIRouter,
    agent: Optional[Union[Agent, RemoteAgent]] = None,
    team: Optional[Union[Team, RemoteTeam]] = None,
    workflow: Optional[Union[Workflow, RemoteWorkflow]] = None,
    show_reasoning: bool = False,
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
) -> APIRouter:
    if agent is None and team is None and workflow is None:
        raise ValueError("Either agent, team, or workflow must be provided.")
    if not authorize_senders and (users is not None or default_role is not None):
        raise ValueError("users and default_role apply to checked senders; set authorize_senders=True to use them.")

    entity = agent or team or workflow
    entity_type: Literal["agent", "team", "workflow"] = "agent" if agent else "team" if team else "workflow"
    raw_name = getattr(entity, "name", None)
    entity_name = raw_name if isinstance(raw_name, str) else entity_type
    op_suffix = entity_name.lower().replace(" ", "_")
    entity_id = _entity_id(entity, entity_type)

    session_config = _resolve_session_config(entity, entity_type)
    deduplicator = _ActivityDeduplicator()
    member_cache = _MemberCache()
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
    # Without credentials (dev mode) Teams cannot be asked who a sender is
    check_senders = authorize_senders and bool(config.app_id)
    if authorize_senders and not check_senders:
        log_warning("MSTeams: sender check is off: no app credentials are configured (dev mode)")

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
        # The token first: a request without a valid one is refused before its body is read
        token = await verify_bot_framework_token(request.headers.get("Authorization"), config.app_id)
        if token is None:
            log_warning("MSTeams: rejected inbound activity: JWT validation failed")
            raise HTTPException(status_code=403, detail="Invalid Bot Framework token")

        try:
            activity = await request.json()
        except Exception as e:
            log_warning(f"MSTeams: malformed activity payload: {_format_exception(e)}", exc_info=False)
            raise HTTPException(status_code=400, detail="Invalid JSON body")

        if not isinstance(activity, dict):
            raise HTTPException(status_code=400, detail="Activity must be a JSON object")

        if not token_matches_activity(token, activity.get("serviceUrl"), activity.get("channelId")):
            log_warning("MSTeams: rejected inbound activity: JWT validation failed")
            raise HTTPException(status_code=403, detail="Invalid Bot Framework token")

        if config.app_id and not _matches_teams_tenant(activity, config.tenant_id):
            log_warning("MSTeams: rejected inbound activity: channel or tenant not allowed")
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

        # The app, so each message is checked against the AgentOS policy in effect when it arrives
        background_tasks.add_task(process_activity, activity, request.app)
        return MSTeamsWebhookResponse(status="processing")

    async def process_activity(activity: dict, app: FastAPI):
        activity_type = activity.get("type")
        service_url = activity.get("serviceUrl")
        conversation = activity.get("conversation")
        conversation = conversation if isinstance(conversation, dict) else {}
        conversation_id = conversation.get("id")
        conversation_type = conversation.get("conversationType")
        activity_id = activity.get("id")
        sender = activity.get("from")
        sender = sender if isinstance(sender, dict) else {}
        user_id = sender.get("aadObjectId") or sender.get("id")
        recipient = activity.get("recipient")
        bot_identity: Optional[dict] = recipient if isinstance(recipient, dict) else None

        if activity_type in ("conversationUpdate", "contactRelationUpdate"):
            return

        if activity_type != "message":
            log_debug("MSTeams: ignoring non-message activity")
            return

        if (
            not isinstance(service_url, str)
            or not service_url
            or not isinstance(conversation_id, str)
            or not conversation_id
            or not isinstance(user_id, str)
            or not user_id
        ):
            log_warning("MSTeams: activity missing serviceUrl / conversation.id / from.id, skipping")
            return

        reply = _Reply(service_url, conversation_id, config, activity_id, bot_identity)
        # A local emulator, which the credential-free mode is for, sends no conversation type
        personal = conversation_type == "personal" or (conversation_type is None and not config.app_id)
        if not personal:
            # Agno sessions belong to one user, so a conversation shared by several people would lose or mix their
            # history; shared conversations wait for explicit session sharing
            try:
                await reply.send(_PERSONAL_CHAT_ONLY_MESSAGE)
            except Exception as e:
                log_error(f"MSTeams: error notice failed: {_format_exception(e)}", exc_info=False)
            return

        # The model is told the Teams id; the run's user becomes the checked sender's principal
        teams_user_id = user_id
        typing = _Typing(
            lambda: typing_indicator_async(service_url, conversation_id, config, activity_id, bot_identity=bot_identity)
        )
        stream: Optional[_MSTeamsStream] = None
        try:
            authority: Optional[RunAuthorization] = None
            if check_senders:
                # Before any other reply or typing: a refused sender sees only the reason
                checked = await _authorize_sender(app, sender, service_url, conversation_id)
                if not isinstance(checked, tuple):
                    if checked is not None:
                        await reply.send(checked)
                    return
                user_id, authority = checked

            parsed = extract_activity_content(activity)
            if parsed is None or not (parsed.text or parsed.image_attachments or parsed.file_attachments):
                await reply.send(
                    "Sorry, that message type isn't supported yet." if parsed is None else "Hi! How can I help?",
                    mention_ids=parsed.mention_ids if parsed else None,
                )
                return

            session_scope = f"msteams:{entity_id}:{conversation_id}"
            if parsed.text.lower() == "/new":
                await _start_new_conversation(reply, session_scope, user_id)
                return

            log_info("MSTeams: processing message")
            # Typing shows only while a run writes the reply: an instant reply would be followed by it
            typing.start()
            session_id = await find_chat_session(session_config, entity_id, user_id, session_scope)

            media_kwargs, skipped_media, too_large_media = await download_attachments_async(
                parsed, config, service_url=service_url, max_file_size=max_file_size
            )
            if skipped_media and not parsed.text:
                # Only the notices follow, without a run
                typing.stop()
            notices = [_TOO_LARGE_FILE_MESSAGE.format(limit=_format_size(max_file_size))] if too_large_media else []
            if len(skipped_media) > len(too_large_media):
                notices.append(_UNREADABLE_FILE_MESSAGE)
            for notice in notices:
                await reply.send(notice)
            if skipped_media and not parsed.text:
                return
            # The model is told which files it did not get, so it never answers as if it had read them
            message = f"[Skipped files: {', '.join(skipped_media)}]\n{parsed.text}" if skipped_media else parsed.text

            sender_name = sender.get("name")
            run_kwargs: dict = {
                "user_id": user_id,
                "session_id": session_id,
                # Who is speaking, which the model needs to address or tag them
                "dependencies": {
                    **({"Teams user": sender_name} if isinstance(sender_name, str) and sender_name.strip() else {}),
                    "Teams user id": teams_user_id,
                    "Teams conversation id": conversation_id,
                },
                "add_dependencies_to_context": True,
                **media_kwargs,
            }

            # Reasoning goes before the answer, and output hooks (output guardrails among them) rewrite the answer
            # only after every word has streamed
            streaming_entity = (
                entity
                if streaming
                and not show_reasoning
                and not getattr(entity, "post_hooks", None)
                and isinstance(entity, (Agent, Team, Workflow))
                else None
            )
            # Every streamed request names the bot, so a reply without the bot's identity is sent whole
            if streaming_entity is not None and bot_identity is not None:
                stream = _MSTeamsStream(
                    service_url,
                    conversation_id,
                    config,
                    reply_to_activity_id=activity_id,
                    bot_identity=bot_identity,
                    mention_ids=parsed.mention_ids,
                )
            # The run, and only the run, carries the sender's authority, as a request with a token would
            scope = authorization_scope(lambda: authority) if authority is not None else nullcontext()
            try:
                with scope:
                    if streaming_entity is None or stream is None:
                        response = await entity.arun(message, stream=False, **run_kwargs)  # type: ignore[union-attr]
                    elif isinstance(streaming_entity, Workflow):
                        response = await _stream_workflow(streaming_entity, message, run_kwargs, stream, typing)
                    else:
                        response = await _stream_run(streaming_entity, message, run_kwargs, stream, typing)
            finally:
                typing.stop()
            if response is None:
                return

            if conversation_type == "personal":
                # Use the run's exact session, not a newer concurrent session.
                ref = build_conversation_ref(service_url, conversation_id, bot_identity)
                await save_conversation_ref(entity, session_config, response.session_id or session_id, user_id, ref)

            inbound_image_ids = {image.id for image in media_kwargs.get("images", ()) if image.id}
            await _finish_reply(reply, stream, response, parsed.mention_ids, inbound_image_ids)

        except Exception as e:
            log_error(f"MSTeams: error processing activity: {_format_exception(e)}", exc_info=False)
            try:
                if stream is not None and not stream.closed:
                    await stream.stop(notice=_ERROR_MESSAGE)
                    return
                await reply.send(_ERROR_MESSAGE)
            except Exception as send_error:
                log_error(f"MSTeams: error notice failed: {_format_exception(send_error)}", exc_info=False)
        finally:
            # Every way out stops the typing indicator, including a reply that failed before its run started
            typing.stop()
            if stream is not None:
                await stream.aclose()

    async def _authorize_sender(
        app: FastAPI, sender: dict, service_url: str, conversation_id: str
    ) -> Union[Tuple[str, Optional[RunAuthorization]], str, None]:
        """The principal and authority of a sender who may run; else the reason to tell them, or None for silence."""
        # Another bot is not a person in the user directory
        if sender.get("role") == "bot":
            return None
        from_id = sender.get("id")
        if not isinstance(from_id, str) or not from_id:
            return _ROSTER_UNAVAILABLE
        key = (service_url, conversation_id, from_id)
        member = member_cache.get(key)
        fetched = member is None
        if fetched:
            member = await get_member(service_url, conversation_id, from_id, config)
        validated = validate_member(member, from_id, sender.get("aadObjectId"))
        if validated is None:
            return _ROSTER_UNAVAILABLE
        tenant_id, object_id, account = validated
        if fetched:
            # Only the roster account is kept; the object id is bound to each activity again
            member_cache.set(key, account)

        teams_user = f"{tenant_id}:{object_id}"
        mapped = mapped_users.get(teams_user)
        outsider = account.user_role != "user" or tenant_id.strip().casefold() != config.tenant_id.strip().casefold()
        upn = account.user_principal_name
        # The UPN is vouched for only for members of the configured tenant
        email = upn.strip() if not outsider and isinstance(upn, str) and upn.strip() else None
        principal = mapped if mapped is not None else (email if resolve_user_identity and email else teams_user)
        if is_reserved_principal(principal):
            log_warning("MSTeams: sender refused: the principal is reserved")
            return None

        if mapped is None:
            try:
                row = await get_or_provision_sender(app, principal, email=email, name=account.name, outsider=outsider)
            except Exception as e:
                log_warning(f"MSTeams: sender provisioning failed: {_format_exception(e)}", exc_info=False)
                if outsider or getattr(app.state, "user_directory_fail_closed", False):
                    return _DIRECTORY_UNAVAILABLE
                row = None
            # A guest or another tenant's user runs only as an enabled user of the directory
            if outsider and (row is None or row.get("disabled")):
                return _OUTSIDER

        try:
            # Roles and the disabled switch are read on every message, never cached
            roles = None if mapped is not None else await sender_roles(app, default_role, principal)
            authority = await resolve_principal_authorization(app, principal, f"{entity_type}s", entity_id, roles)
        except UserDirectoryUnavailableError:
            return _DIRECTORY_UNAVAILABLE
        except UserDisabledError:
            return _DISABLED
        except PermissionError:
            return _NO_ACCESS
        return principal, authority

    async def _start_new_conversation(reply: _Reply, session_scope: str, user_id: str) -> None:
        if not session_config.has_db:
            # A local entity without a db, or a remote one whose sessions live on its server
            log_warning("MSTeams: /new needs a local session store on the entity")
            await reply.send(_NEW_UNAVAILABLE_MESSAGE)
            return
        try:
            await start_new_session(session_config, entity_id, user_id, session_scope)
            await reply.send(_SESSION_RESET_MESSAGE)
        except Exception as e:
            log_warning(f"MSTeams: failed to persist /new session: {_format_exception(e)}", exc_info=False)
            await reply.send(_ERROR_MESSAGE)

    async def _finish_reply(
        reply: _Reply,
        stream: Optional[_MSTeamsStream],
        response: Any,
        mention_ids: Dict[str, str],
        inbound_image_ids: Set[str],
    ) -> None:
        """End the reply with the run's answer, or with a notice for a run that did not complete."""
        if response.status in ("ERROR", "CANCELLED"):
            if stream is not None:
                await stream.stop(notice=_ERROR_MESSAGE)
            else:
                await reply.send(_ERROR_MESSAGE)
            log_warning(
                f"MSTeams: run did not complete: run_id={response.run_id}, "
                f"status={getattr(response.status, 'value', response.status)}"
            )
            return

        if getattr(response, "is_paused", False):
            log_warning(f"MSTeams: run needs approval: run_id={response.run_id}")
            if stream is not None:
                await stream.stop(notice=_APPROVAL_MESSAGE)
            else:
                await reply.send(_APPROVAL_MESSAGE)
            return

        if show_reasoning and hasattr(response, "reasoning_content") and response.reasoning_content:
            reasoning = _format_reasoning(response.reasoning_content)
            if reasoning:
                await reply.send(reasoning, italics=True)

        attachments, skipped_images = await images_to_attachments(
            getattr(response, "images", None),
            inbound_image_ids,
            # Only a local Agent's paths are files here: a Team's member or a Workflow's step may be remote
            allow_filepath=isinstance(entity, Agent),
        )
        if stream is None and not response.content and not attachments and not skipped_images:
            return
        try:
            if stream is not None:
                content = response.content
                if content is not None and not isinstance(content, str):
                    content = content.model_dump_json(indent=2) if isinstance(content, BaseModel) else str(content)
                # A message showing only a tool's status must end on text, and never on the status
                await stream.stop(content or None, notice=None if content else _ERROR_MESSAGE)
            else:
                text = with_image_skip_note(response.content) if skipped_images else response.content
                await reply.send(text, mention_ids=mention_ids, attachments=attachments)
        except Exception as e:
            log_error(f"MSTeams: final reply failed: {_format_exception(e)}", exc_info=False)
            if _maybe_delivered(e):
                # The reply may be in the chat already, where a "couldn't deliver" notice would be wrong
                return
            try:
                await reply.send("Sorry, I couldn't deliver my reply. Please ask again.", retry=False)
            except Exception as notice_error:
                log_error(f"MSTeams: delivery notice failed: {_format_exception(notice_error)}", exc_info=False)
            return
        if stream is not None and (attachments or skipped_images):
            # The streamed reply ends first; its images follow as one message in the same thread
            try:
                await reply.send(with_image_skip_note(None) if skipped_images else None, attachments=attachments)
            except Exception as e:
                # The answer is already in the chat, so no "couldn't deliver" notice follows
                log_error(f"MSTeams: images after the reply failed: {_format_exception(e)}", exc_info=False)

    return router
