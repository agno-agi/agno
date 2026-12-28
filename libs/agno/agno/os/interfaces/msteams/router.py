import asyncio
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import replace
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Literal, Optional, Tuple, Union, cast

from fastapi import APIRouter, BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from agno.agent.agent import Agent
from agno.agent.remote import RemoteAgent
from agno.os.interfaces.msteams import hitl
from agno.os.interfaces.msteams.formatting import format_reasoning
from agno.os.interfaces.msteams.helpers import (
    AdaptiveCardActionMessageResponse,
    MSTeamsConfig,
    content_to_text,
    download_attachments_async,
    edit_card_async,
    extract_activity_content,
    format_exception,
    get_member,
    maybe_delivered,
    plain_code,
    send_card_async,
    send_teams_message_async,
    typing_indicator_async,
)
from agno.os.interfaces.msteams.security import (
    UserDirectoryUnavailableError,
    UserDisabledError,
    get_or_provision_sender,
    matches_teams_tenant,
    resolve_principal_authorization,
    token_matches_activity,
    validate_member,
    verify_bot_framework_token,
)
from agno.os.interfaces.msteams.state import (
    MSTeamsState,
    find_chat_session,
    resolve_entity_id,
    resolve_session_config,
    start_new_session,
)
from agno.os.interfaces.msteams.stream import MSTeamsStream
from agno.os.middleware.jwt import is_reserved_principal
from agno.run.agent import RunEvent, RunOutput
from agno.run.authorization import RunAuthorization, authorization_scope
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunEvent, WorkflowRunOutput
from agno.team.remote import RemoteTeam
from agno.team.team import Team
from agno.utils.log import log_debug, log_error, log_warning
from agno.utils.response import get_paused_content
from agno.workflow import RemoteWorkflow, Workflow

_ERROR_MESSAGE = "Sorry, there was an error processing your message. Please try again later."
_APPROVAL_MESSAGE = "This request needs an approval step, which isn't available in Microsoft Teams yet."
_SESSION_RESET_MESSAGE = "New conversation started!"
_NEW_UNAVAILABLE_MESSAGE = "Starting a new conversation isn't available for this bot."
_NEW_THREAD_MESSAGE = "Start a new thread to begin a fresh conversation."
_NEW_IN_GROUP_MESSAGE = "Starting a new conversation isn't available in group chats."
_UNSUPPORTED_MESSAGE = "Sorry, that message type isn't supported yet."
_GREETING_MESSAGE = "Hi! How can I help?"
_UNDELIVERED_MESSAGE = "Sorry, I couldn't deliver my reply. Please ask again."
_BUSY_MESSAGE = "Still working on an earlier message in this chat. Send yours again when I reply."
_UNREADABLE_FILE_MESSAGE = "I couldn't read that file. Please attach a fresh copy from your device in this chat."
_ARCHIVE_FILE_MESSAGE = "I can't read ZIP or other archive files. Please send the files inside instead."
_SHARED_FILE_MESSAGE = (
    "I can't read files attached in channels or group chats. "
    "Please attach the file from your device in a private chat with me, or paste the text here."
)
_TOO_LARGE_FILE_MESSAGE = (
    "That file is too large for me to read (limit: {limit}). Please send a smaller file, or paste the part you need."
)
# Skipped files named like an archive get the archive notice: a fresh copy of one fails the same way
_ARCHIVE_SUFFIXES = (".zip", ".rar", ".7z", ".tar", ".gz", ".tgz")
# How long a personal chat's message waits for the one before it; past this it is not run
_TURN_WAIT_SECONDS = 3600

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
# Why a sender is not run; never their account, roles or an error
_ROSTER_UNAVAILABLE = "Teams could not be reached to check your account. Please try again."
_DIRECTORY_UNAVAILABLE = "The user directory is unavailable. Please try again later."
_OUTSIDER = "Your Teams account needs approval. Ask your admin to enable it on this AgentOS."
_DISABLED = "Your account on this AgentOS is disabled. Ask your admin to enable it."
_NO_ACCESS = "You don't have access to run this on AgentOS. Ask your admin for access."
# Shown in a group chat or channel when the reason cannot be sent to the sender alone
_GENERIC_REFUSAL = "I can't run this for you. Ask your admin for access."
# A card's Submit is answered with one of these, shown only to the person who clicked
_NOT_OWNER_MESSAGE = "Only the person who started this request can answer it."
_ALREADY_SUBMITTED_MESSAGE = "Already submitted."
_NO_LONGER_WAITING_MESSAGE = "This request is no longer waiting."
_NO_LONGER_HERE_MESSAGE = "This request can no longer be answered here."
# Slack's heading for a form with problems, each then listed on its own "* " line
_FIX_VALUES_MESSAGE = "Please fix the following and submit again:"
_NOT_RECORDED_MESSAGE = "Could not record your answer. Please try again."
_CONTINUING_MESSAGE = "Got it, continuing."
_WAITING_TURN_MESSAGE = "Got it, I'll continue after the current reply."
# What becomes of a Submit after its answer: a card edit everyone sees, or a reply to the card
_NO_LONGER_ALLOWED_MESSAGE = "You can no longer answer this request."
_CHECK_UNAVAILABLE_MESSAGE = "Your access could not be checked. Please try again."
_CONTINUE_FAILED_MESSAGE = "Could not continue this request."


class _Reply:
    """Messages to the chat one activity came from, each a reply to that activity and sent as the bot."""

    def __init__(
        self,
        service_url: str,
        conversation_id: str,
        config: MSTeamsConfig,
        activity_id: Optional[str],
        bot_identity: Optional[dict],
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
    """The typing indicator of one reply, repeated every 15 seconds while no new text shows and never waited on."""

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


def _normalize_event(event: str) -> str:
    """Strip 'Team' prefix so agent and team events use the same checks."""
    return event.removeprefix("Team")


def _is_member_event(entity: Union[Agent, Team], event: Any) -> bool:
    """A member's event (no team_id) or a nested Team's (parent_run_id); only the leader's events are the reply."""
    if not isinstance(entity, Team):
        return False
    return getattr(event, "team_id", None) is None or getattr(event, "parent_run_id", None) is not None


async def _stream_run(
    entity: Union[Agent, Team], events: AsyncIterator[Any], stream: MSTeamsStream, typing: _Typing
) -> Union[RunOutput, TeamRunOutput, None]:
    """Stream a run's `events`, with its run output, into `stream`; None when the run failed before its output."""
    final: Optional[Union[RunOutput, TeamRunOutput]] = None
    run_error = None
    # Set once the reply has text: Teams then shows no tool status, so typing covers a running tool
    writing = False
    async for event in events:
        if isinstance(event, (RunOutput, TeamRunOutput)):
            final = event
            continue
        member = _is_member_event(entity, event)
        event_name = _normalize_event(event.event)
        if event_name == RunEvent.tool_call_started.value:
            tool = getattr(event, "tool", None)
            tool_name = tool.tool_name if tool is not None else None
            if tool_name:
                name = getattr(event, "agent_name", None) if member else None
                # Text written before a tool runs is shown before the tool's wait
                await stream.flush()
                await stream.inform(f"Running {name}: {tool_name}" if name else f"Running {tool_name}")
                if writing:
                    typing.start()
                    writing = False
        elif member:
            continue
        elif event_name == RunEvent.run_content.value:
            content = getattr(event, "content", None)
            if isinstance(content, str) and content:
                typing.stop()
                writing = True
                await stream.append(content)
        elif event_name == RunEvent.run_error.value:
            run_error = event
    if final is None and run_error is not None:
        log_warning(
            f"MSTeams: run did not complete: run_id={run_error.run_id}, status=ERROR, "
            f"error_type={plain_code(getattr(run_error, 'error_type', None))}"
        )
        return None
    if final is None:
        raise RuntimeError("Streamed run ended without its run output")
    return final


async def _stream_workflow(
    workflow: Workflow, message: str, run_kwargs: dict, stream: MSTeamsStream, typing: _Typing
) -> WorkflowRunOutput:
    """Run a workflow showing its running step as the status; its answer, not its agents' notes, arrives at the end."""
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
            ended = WorkflowRunOutput(
                run_id=event.run_id,
                session_id=event.session_id,
                content=content if status == RunStatus.completed else None,
                status=status,
            )
    if ended is None:
        raise RuntimeError("Streamed workflow ended without a closing event")
    return ended


def _format_size(size: int) -> str:
    """A byte count as people read it, e.g. "1.5 MB"."""
    for unit, scale in (("GB", 1024**3), ("MB", 1024**2), ("KB", 1024)):
        if size >= scale:
            return f"{size / scale:.1f}".removesuffix(".0") + f" {unit}"
    return f"{size} bytes"


class MSTeamsWebhookResponse(BaseModel):
    status: str = Field(default="ok", description="Processing status")


def _invoke_reply(text: Optional[str] = None) -> Response:
    """An invoke's answer, always HTTP 200: empty, or a message only the clicker sees."""
    if text is None:
        return Response(status_code=200)
    # By alias, as Teams reads it, whatever the installed pydantic's default
    return JSONResponse(AdaptiveCardActionMessageResponse(value=text).model_dump(by_alias=True, exclude_none=True))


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
    max_file_size: int = 1_073_741_824,  # 1GB
    authorize_senders: bool = True,
    resolve_user_identity: bool = False,
    state: Optional[MSTeamsState] = None,
    hitl_cards: bool = True,
) -> APIRouter:
    if agent is None and team is None and workflow is None:
        raise ValueError("Either agent, team, or workflow must be provided.")

    entity = agent or team or workflow
    entity_type: Literal["agent", "team", "workflow"] = "agent" if agent else "team" if team else "workflow"
    raw_name = getattr(entity, "name", None)
    entity_name = raw_name if isinstance(raw_name, str) else entity_type
    op_suffix = entity_name.lower().replace(" ", "_")
    entity_id = resolve_entity_id(entity, entity_type)

    session_config = resolve_session_config(entity, entity_type)
    # The interface passes its own state, so routes built again keep the chats' turns and the messages seen
    if state is None:
        state = MSTeamsState()
    deduplicator, member_cache, turns = state.deduplicator, state.member_cache, state.turns
    claims = state.claims

    # The interface passes its own config, which holds the cached bot token;
    # built here only when the router is used directly.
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
            log_warning(f"MSTeams: malformed activity payload: {format_exception(e)}")
            raise HTTPException(status_code=400, detail="Invalid JSON body")

        if not isinstance(activity, dict):
            raise HTTPException(status_code=400, detail="Activity must be a JSON object")

        if not token_matches_activity(token, activity.get("serviceUrl"), activity.get("channelId")):
            log_warning("MSTeams: rejected inbound activity: token does not match the activity")
            raise HTTPException(status_code=403, detail="Invalid Bot Framework token")

        if config.app_id and not matches_teams_tenant(activity, config.tenant_id):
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
            # A repeated card click gets the empty answer Teams expects for an invoke
            if activity.get("type") == "invoke":
                return Response(status_code=200)
            return MSTeamsWebhookResponse(status="duplicate")

        if activity.get("type") == "invoke":
            return await _handle_invoke(activity, request.app, background_tasks)

        if activity.get("type") != "message":
            log_debug("MSTeams: ignoring non-message activity")
            return MSTeamsWebhookResponse(status="ignored")

        # The app, so each message is checked against the AgentOS policy in effect when it arrives
        background_tasks.add_task(_process_activity, activity, request.app)
        return MSTeamsWebhookResponse(status="processing")

    async def _end_with_notice(reply: _Reply, stream: Optional[MSTeamsStream], notice: str) -> None:
        try:
            if stream is not None:
                await stream.stop(notice=notice)
            else:
                await reply.send(notice)
        except Exception as e:
            if not maybe_delivered(e):
                raise
            # The notice may be in the chat already, where an error notice after it would be wrong
            log_error(f"MSTeams: notice may not have arrived: {format_exception(e)}")

    async def _start_new_conversation(reply: _Reply, session_scope: str, user_id: str) -> None:
        if not session_config.has_db:
            # A local entity without a db, or a remote one whose sessions live on its server
            await _end_with_notice(reply, None, _NEW_UNAVAILABLE_MESSAGE)
            return
        try:
            await start_new_session(session_config, entity_id, user_id, session_scope)
        except Exception as e:
            log_warning(f"MSTeams: failed to persist /new session: {format_exception(e)}")
            await _end_with_notice(reply, None, _ERROR_MESSAGE)
            return
        await _end_with_notice(reply, None, _SESSION_RESET_MESSAGE)

    async def _take_turn(session_scope: str) -> Optional[asyncio.Lock]:
        """Wait for the personal chat's turn; None when an earlier turn holds it past _TURN_WAIT_SECONDS."""
        lock = turns.get(session_scope)
        if lock is None:
            lock = turns[session_scope] = asyncio.Lock()
        try:
            # Acquired in this task, so a wait that times out never leaves the lock held; asyncio.timeout
            # needs Python 3.11, as the Teams extra does
            async with asyncio.timeout(_TURN_WAIT_SECONDS):  # type: ignore[attr-defined]
                await lock.acquire()
        except TimeoutError:
            return None
        return lock

    async def _finish_reply(
        reply: _Reply, stream: Optional[MSTeamsStream], response: Any, mention_ids: Dict[str, str]
    ) -> None:
        """End the reply with the run's answer, or with a notice for a run that did not complete."""
        if response.status in (RunStatus.error, RunStatus.cancelled):
            log_warning(
                f"MSTeams: run did not complete: run_id={response.run_id}, "
                f"status={getattr(response.status, 'value', response.status)}"
            )
            await _end_with_notice(reply, stream, _ERROR_MESSAGE)
            return

        if getattr(response, "is_paused", False):
            # A card is answered by continuing the run, which only a local Agent with a db can do here
            card = (
                hitl.pause_card(response, response.session_id)
                if hitl_cards and isinstance(entity, Agent) and session_config.has_db
                else None
            )
            if card is None:
                log_warning(f"MSTeams: run needs approval: run_id={response.run_id}")
                await _end_with_notice(reply, stream, _APPROVAL_MESSAGE)
                return
            log_debug(f"MSTeams: run paused for a card: run_id={response.run_id}")
            content = content_to_text(response.content)
            # A streamed reply already shows the text; core's own paused text is not the run's answer
            if stream is None and content and content.strip() and content != get_paused_content(response):
                await reply.send(content, mention_ids=mention_ids)
            await _end_with_notice(reply, stream, "\n\n".join(hitl.waiting_lines(response)))
            try:
                await send_card_async(
                    reply.service_url,
                    reply.conversation_id,
                    card,
                    config,
                    reply_to_activity_id=reply.activity_id,
                    bot_identity=reply.bot_identity,
                )
            except Exception as e:
                log_error(f"MSTeams: card post failed: {format_exception(e)}")
                if not maybe_delivered(e):
                    # The stream is closed by now, so the notice is a new message
                    await _end_with_notice(reply, None, _APPROVAL_MESSAGE)
            return

        if show_reasoning and hasattr(response, "reasoning_content") and response.reasoning_content:
            reasoning = format_reasoning(response.reasoning_content)
            if reasoning:
                await reply.send(reasoning, italics=True)

        content = content_to_text(response.content)
        if stream is None and not (content and content.strip()):
            # A run with no answer gets the error notice, as a streamed one does
            await _end_with_notice(reply, None, _ERROR_MESSAGE)
            return
        try:
            if stream is not None:
                # A run with no answer ends on the error notice, never on an empty message or a tool's status
                await stream.stop(content or None, notice=None if content and content.strip() else _ERROR_MESSAGE)
            else:
                await reply.send(content, mention_ids=mention_ids)
        except Exception as e:
            log_error(f"MSTeams: final reply failed: {format_exception(e)}")
            if maybe_delivered(e):
                # The reply may be in the chat already, where a "couldn't deliver" notice would be wrong
                return
            try:
                await reply.send(_UNDELIVERED_MESSAGE, retry=False)
            except Exception as notice_error:
                log_error(f"MSTeams: delivery notice failed: {format_exception(notice_error)}")

    async def _run_and_reply(
        reply: _Reply,
        typing: _Typing,
        authority: Optional[RunAuthorization],
        mention_ids: Dict[str, str],
        start: Callable[[Optional[MSTeamsStream]], Any],
        *,
        raise_before_reply: bool = False,
    ) -> Optional[Any]:
        """Run the entity through `start` and reply with its answer; None when the run failed and the chat was told."""
        stream: Optional[MSTeamsStream] = None
        started = False

        async def first_event_starts(events: AsyncIterator[Any]) -> AsyncIterator[Any]:
            nonlocal started
            async for event in events:
                started = True
                yield event

        try:
            # Reasoning goes before the answer, and output hooks and a parser model rewrite it after it has streamed
            streaming_entity = (
                entity
                if streaming
                and not show_reasoning
                and not getattr(entity, "post_hooks", None)
                and not getattr(entity, "parser_model", None)
                and isinstance(entity, (Agent, Team, Workflow))
                else None
            )
            # Every streamed request names the bot, so a reply without the bot's identity is sent whole
            if streaming_entity is not None and reply.bot_identity is not None:
                stream = MSTeamsStream(
                    reply.service_url,
                    reply.conversation_id,
                    config,
                    reply_to_activity_id=reply.activity_id,
                    bot_identity=reply.bot_identity,
                    mention_ids=mention_ids,
                )
            # The run, and only the run, carries the sender's authority, as a request with a token would
            scope = authorization_scope(lambda: authority) if authority is not None else nullcontext()
            try:
                with scope:
                    if streaming_entity is None or stream is None:
                        response = await start(None)
                        started = True
                    elif isinstance(streaming_entity, Workflow):
                        response = await start(stream)
                        started = True
                    else:
                        response = await _stream_run(
                            streaming_entity, first_event_starts(start(stream)), stream, typing
                        )
            finally:
                typing.stop()
            if response is None:
                # A streamed run that ended on its error event
                await _end_with_notice(reply, stream, _ERROR_MESSAGE)
                return None

            await _finish_reply(reply, stream, response, mention_ids)
            return response

        except Exception as e:
            if raise_before_reply and not started:
                # Nothing was sent for the run yet; the caller tells the chat
                raise
            log_error(f"MSTeams: error processing activity: {format_exception(e)}")
            try:
                if stream is not None and not stream.closed:
                    await stream.stop(notice=_ERROR_MESSAGE)
                    return None
                await reply.send(_ERROR_MESSAGE)
            except Exception as send_error:
                log_error(f"MSTeams: error notice failed: {format_exception(send_error)}")
            return None
        finally:
            if stream is not None:
                try:
                    await stream.aclose()
                except Exception as e:
                    # A failed close changes nothing in the chat, and never hides the run's own error
                    log_error(f"MSTeams: stream close failed: {format_exception(e)}")

    async def _process_activity(activity: dict, app: FastAPI):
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

        # The model is told the Teams id; the run's user becomes the checked sender's principal
        teams_user_id = user_id
        typing = _Typing(
            lambda: typing_indicator_async(service_url, conversation_id, config, activity_id, bot_identity=bot_identity)
        )
        turn: Optional[asyncio.Lock] = None
        try:
            parsed = extract_activity_content(activity)
            answerable = parsed is not None and bool(
                parsed.text or parsed.image_attachments or parsed.file_attachments or parsed.has_html_attachment
            )
            # Like Slack, everyone in a channel thread or group chat shares its session; a channel thread's
            # conversation id carries its root message, so each thread has its own
            session_scope = f"msteams:{entity_id}:{conversation_id}"
            waited_too_long = False
            if personal and answerable:
                # In line before the first await, so replies keep the order the messages arrived in, even when a
                # later message's sender check ends first; a message sent after /new then runs in the new session
                turn = await _take_turn(session_scope)
                waited_too_long = turn is None

            authority: Optional[RunAuthorization] = None
            if check_senders:
                # Before any other reply or typing: a refused sender sees only the reason
                checked = await _authorize_sender(app, sender, service_url, conversation_id)
                if not isinstance(checked, tuple):
                    if checked is not None:
                        await _refuse(reply, checked, personal, sender)
                    return
                user_id, authority = checked

            if waited_too_long:
                log_warning("MSTeams: message not run: an earlier one in the chat is still running")
                await _end_with_notice(reply, None, _BUSY_MESSAGE)
                return
            if parsed is None:
                await _end_with_notice(reply, None, _UNSUPPORTED_MESSAGE)
                return
            if not answerable:
                await _end_with_notice(reply, None, _GREETING_MESSAGE)
                return
            if parsed.text.lower() == "/new":
                if personal:
                    await _start_new_conversation(reply, session_scope, user_id)
                else:
                    # A shared session must not move under the other participants
                    notice = _NEW_THREAD_MESSAGE if conversation_type == "channel" else _NEW_IN_GROUP_MESSAGE
                    await _end_with_notice(reply, None, notice)
                return

            log_debug("MSTeams: processing message")
            session_id = session_scope
            if personal:
                try:
                    session_id = await find_chat_session(session_config, entity_id, user_id, session_scope)
                except Exception as e:
                    # Never the base session instead: after /new it holds the history the sender cleared
                    log_warning(f"MSTeams: session lookup failed: {format_exception(e)}")
                    await _end_with_notice(reply, None, _ERROR_MESSAGE)
                    return
            # Typing shows only while a run writes the reply, so not before the lookup: an instant reply, such as a
            # failed lookup's notice, would be followed by it
            typing.start()

            shared_files: List[str] = []
            if not personal and (parsed.file_attachments or parsed.has_html_attachment):
                # Teams gives bots no file content in channels or group chats; pasted images still arrive
                names = [att.get("name") for att in parsed.file_attachments]
                shared_files = [name if isinstance(name, str) and name else "file" for name in names] or ["file"]
                parsed = replace(parsed, file_attachments=[])
            media_kwargs, skipped_media, too_large_media = await download_attachments_async(
                parsed, config, service_url=service_url, max_file_size=max_file_size
            )
            readable = bool(parsed.text or media_kwargs)
            if not readable:
                # Only the notices follow, without a run
                typing.stop()
            archives = [label for label in skipped_media if label.lower().endswith(_ARCHIVE_SUFFIXES)]
            notices = [_TOO_LARGE_FILE_MESSAGE.format(limit=_format_size(max_file_size))] if too_large_media else []
            if archives:
                notices.append(_ARCHIVE_FILE_MESSAGE)
            if len(skipped_media) > len(too_large_media) + len(archives):
                notices.append(_UNREADABLE_FILE_MESSAGE)
            if shared_files:
                notices.append(_SHARED_FILE_MESSAGE)
                skipped_media = shared_files + skipped_media
            for notice in notices:
                await reply.send(notice)
            if not readable:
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
                    "Teams user_id": teams_user_id,
                    "Teams conversation_id": conversation_id,
                },
                "add_dependencies_to_context": True,
                **media_kwargs,
            }

            def start(stream: Optional[MSTeamsStream]) -> Any:
                if stream is None:
                    return entity.arun(message, stream=False, **run_kwargs)  # type: ignore[union-attr]
                if isinstance(entity, Workflow):
                    return _stream_workflow(entity, message, run_kwargs, stream, typing)
                # A stream is opened only for a local Agent, Team or Workflow
                return entity.arun(  # type: ignore[union-attr, call-overload]
                    message, stream=True, stream_events=True, yield_run_output=True, **run_kwargs
                )

            await _run_and_reply(reply, typing, authority, parsed.mention_ids, start)

        except Exception as e:
            log_error(f"MSTeams: error processing activity: {format_exception(e)}")
            try:
                await reply.send(_ERROR_MESSAGE)
            except Exception as send_error:
                log_error(f"MSTeams: error notice failed: {format_exception(send_error)}")
        finally:
            # Every way out stops the typing indicator, including a reply that failed before its run started
            typing.stop()
            if turn is not None:
                turn.release()

    async def _waiting_run(submit: hitl.SubmitData) -> Optional[RunOutput]:
        """The stored run a Submit answers, while it is still paused on the card's requirements; else None."""
        # Without the user, as Slack reads it: the owner is checked against the stored run; only a local Agent's mount
        # gets this far
        run = await cast(Agent, entity).aget_run_output(run_id=submit.run_id, session_id=submit.session_id)
        if run is None or run.status != RunStatus.paused:
            return None
        return run if [r.id for r in run.active_requirements] == submit.requirement_ids else None

    async def _handle_invoke(activity: dict, app: FastAPI, background_tasks: BackgroundTasks) -> Response:
        """Answer a card's Submit inside its request; an accepted one continues the run after the answer."""
        try:
            service_url = activity.get("serviceUrl")
            conversation = activity.get("conversation")
            conversation = conversation if isinstance(conversation, dict) else {}
            conversation_id = conversation.get("id")
            conversation_type = conversation.get("conversationType")
            sender = activity.get("from")
            sender = sender if isinstance(sender, dict) else {}
            clicker = sender.get("aadObjectId") or sender.get("id")
            if (
                not isinstance(service_url, str)
                or not service_url
                or not isinstance(conversation_id, str)
                or not conversation_id
                or not isinstance(clicker, str)
                or not clicker
            ):
                log_warning("MSTeams: invoke missing serviceUrl / conversation.id / from.id, skipping")
                return _invoke_reply()
            submit = hitl.parse_submit(activity)
            if submit is None:
                log_debug("MSTeams: ignoring invoke")
                return _invoke_reply()

            # In this order, the first that fails deciding the answer; only the card's values are trusted
            if not (hitl_cards and isinstance(entity, Agent) and session_config.has_db):
                return _invoke_reply(_NO_LONGER_HERE_MESSAGE)
            principal: str = clicker
            authority: Optional[RunAuthorization] = None
            if check_senders:
                checked = await _authorize_sender(app, sender, service_url, conversation_id)
                if not isinstance(checked, tuple):
                    # Silence for a skipped sender, else the reason
                    return _invoke_reply(checked)
                principal, authority = checked
            scope = f"msteams:{entity_id}:{conversation_id}"
            if submit.session_id != scope and not submit.session_id.startswith(scope + ":"):
                return _invoke_reply(_NO_LONGER_WAITING_MESSAGE)
            run = await cast(Agent, entity).aget_run_output(run_id=submit.run_id, session_id=submit.session_id)
            if run is None or run.status != RunStatus.paused:
                return _invoke_reply(_NO_LONGER_WAITING_MESSAGE)
            if run.user_id != principal:
                return _invoke_reply(_NOT_OWNER_MESSAGE)
            if [r.id for r in run.active_requirements] != submit.requirement_ids:
                return _invoke_reply(_NO_LONGER_WAITING_MESSAGE)
            answers, problems = hitl.collect_answers(run.active_requirements, submit.values)
            if answers is None:
                return _invoke_reply("\n".join([_FIX_VALUES_MESSAGE, *(f"* {problem}" for problem in problems)]))
            if submit.run_id in claims:
                return _invoke_reply(_ALREADY_SUBMITTED_MESSAGE)

            claims.add(submit.run_id)
            handed_off = False
            try:
                # Another Submit may have continued the run while this one was checked
                waiting = await _waiting_run(submit)
                if waiting is None:
                    return _invoke_reply(_NO_LONGER_WAITING_MESSAGE)
                personal = conversation_type == "personal" or (conversation_type is None and not config.app_id)
                turn = turns.get(scope)
                text = _WAITING_TURN_MESSAGE if personal and turn is not None and turn.locked() else _CONTINUING_MESSAGE
                response = _invoke_reply(text)
                background_tasks.add_task(
                    _continue_after_submit, app, activity, submit, waiting, answers, principal, authority
                )
                handed_off = True
                log_debug(f"MSTeams: card submitted: run_id={plain_code(submit.run_id)}")
                return response
            finally:
                if not handed_off:
                    claims.discard(submit.run_id)
        except Exception as e:
            log_error(f"MSTeams: card submit failed: {format_exception(e)}")
            return _invoke_reply(_NOT_RECORDED_MESSAGE)

    async def _continue_after_submit(
        app: FastAPI,
        activity: dict,
        submit: hitl.SubmitData,
        run: RunOutput,
        answers: hitl.Answers,
        principal: str,
        authority: Optional[RunAuthorization],
    ) -> None:
        """Continue the run after an accepted Submit, as a reply to the card; owns the run's claim from the hand-off."""
        turn: Optional[asyncio.Lock] = None
        typing: Optional[_Typing] = None
        # Opened before the first await, so every way out releases the claim, a cancelled wait for the turn too
        try:
            service_url = activity["serviceUrl"]
            conversation = activity["conversation"]
            conversation_id = conversation["id"]
            conversation_type = conversation.get("conversationType")
            sender = activity["from"]
            recipient = activity.get("recipient")
            bot_identity: Optional[dict] = recipient if isinstance(recipient, dict) else None
            # The continued reply, its typing and the card's edits all go to the card
            reply = _Reply(service_url, conversation_id, config, submit.card_id, bot_identity)
            typing = _Typing(
                lambda: typing_indicator_async(
                    service_url, conversation_id, config, submit.card_id, bot_identity=bot_identity
                )
            )

            async def edit(card: Any) -> None:
                await edit_card_async(
                    service_url, conversation_id, submit.card_id, card, config, bot_identity=bot_identity
                )

            personal = conversation_type == "personal" or (conversation_type is None and not config.app_id)
            if personal:
                # In line with the chat's messages; the card is edited only once the turn is taken
                turn = await _take_turn(f"msteams:{entity_id}:{conversation_id}")
                if turn is None:
                    log_warning(
                        f"MSTeams: card submit not run: the chat is still busy: run_id={plain_code(submit.run_id)}"
                    )
                    await _end_with_notice(reply, None, _BUSY_MESSAGE)
                    return
                if check_senders:
                    # Checked again with the settings in effect now: access can change during the wait
                    try:
                        checked = await _authorize_sender(app, sender, service_url, conversation_id)
                    except Exception as e:
                        log_warning(f"MSTeams: sender check failed: {format_exception(e)}")
                        checked = _ROSTER_UNAVAILABLE
                    if checked in (_ROSTER_UNAVAILABLE, _DIRECTORY_UNAVAILABLE):
                        # Not a refusal: nothing ran, and the card is still a form to submit again
                        await _end_with_notice(reply, None, _CHECK_UNAVAILABLE_MESSAGE)
                        return
                    if not isinstance(checked, tuple) or checked[0] != principal:
                        await edit(hitl.note_card(_NO_LONGER_ALLOWED_MESSAGE))
                        return
                    authority = checked[1]

            # Until the run's first result nothing is in the chat for it, so a failure shows on the card
            try:
                current = await _waiting_run(submit)
                if current is None:
                    await edit(hitl.note_card(_NO_LONGER_WAITING_MESSAGE))
                    return
                name = sender.get("name")
                answered_by = name if isinstance(name, str) and name.strip() else None
                await edit(hitl.result_card(current.active_requirements, answers, answered_by))
                # The run's own copy: a cached session hands out the stored requirements themselves
                requirements = deepcopy(current.active_requirements)
                hitl.apply_answers(requirements, answers)
                owner = current.user_id

                def start(stream: Optional[MSTeamsStream]) -> Any:
                    # Built here, key by key; nothing from the Submit but its checked answers reaches the run
                    return cast(Agent, entity).acontinue_run(  # type: ignore[call-overload]
                        run_id=submit.run_id,
                        requirements=requirements,
                        session_id=submit.session_id,
                        user_id=owner,
                        stream=stream is not None,
                        stream_events=True,
                        yield_run_output=True,
                    )

                typing.start()
                await _run_and_reply(reply, typing, authority, {}, start, raise_before_reply=True)
            except Exception as e:
                log_error(
                    f"MSTeams: card submit could not continue: run_id={plain_code(submit.run_id)}, "
                    f"{format_exception(e)}"
                )
                await edit(hitl.note_card(_CONTINUE_FAILED_MESSAGE))
                try:
                    await reply.send(_ERROR_MESSAGE)
                except Exception as send_error:
                    log_error(f"MSTeams: error notice failed: {format_exception(send_error)}")
        except Exception as e:
            log_error(f"MSTeams: card submit failed: {format_exception(e)}")
        finally:
            if typing is not None:
                typing.stop()
            claims.discard(submit.run_id)
            if turn is not None:
                turn.release()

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
        # A channel thread's conversation id carries its root message; the roster is the channel's
        roster_id = conversation_id.partition(";messageid=")[0]
        key = (service_url, roster_id, from_id)
        member = member_cache.get(key)
        fetched = member is None
        if fetched:
            member = await get_member(service_url, roster_id, from_id, config)
        validated = validate_member(member, from_id, sender.get("aadObjectId"))
        if validated is None:
            return _ROSTER_UNAVAILABLE
        tenant_id, object_id, account = validated
        if fetched:
            # Only the roster account is kept; the object id is bound to each activity again
            member_cache.set(key, account)

        outsider = account.user_role != "user" or tenant_id.strip().casefold() != config.tenant_id.strip().casefold()
        upn = account.user_principal_name
        # The UPN is vouched for only for members of the configured tenant
        email = upn.strip() if not outsider and isinstance(upn, str) and upn.strip() else None
        # The immutable pair Microsoft names for access decisions; the UPN, which can change, only on request
        principal = email if resolve_user_identity and email else f"{tenant_id}:{object_id}"
        if is_reserved_principal(principal):
            log_warning("MSTeams: sender refused: the principal is reserved")
            return None

        try:
            row = await get_or_provision_sender(app, principal, email=email, name=account.name, outsider=outsider)
        except Exception as e:
            log_warning(f"MSTeams: sender provisioning failed: {format_exception(e)}")
            if outsider or getattr(app.state, "user_directory_fail_closed", False):
                return _DIRECTORY_UNAVAILABLE
            row = None
        # A guest or another tenant's user runs only as an enabled user of the directory
        if outsider and (row is None or row.get("disabled")):
            return _OUTSIDER

        try:
            # Roles and the disabled switch are read on every message, never cached
            authority = await resolve_principal_authorization(app, principal, f"{entity_type}s", entity_id)
        except UserDirectoryUnavailableError:
            return _DIRECTORY_UNAVAILABLE
        except UserDisabledError:
            return _DISABLED
        except PermissionError:
            return _NO_ACCESS
        return principal, authority

    async def _refuse(reply: _Reply, reason: str, personal: bool, sender: dict) -> None:
        """Tell a sender who is not run why, once; in a group chat or channel only they see the reason."""
        if personal:
            await _end_with_notice(reply, None, reason)
            return
        try:
            # As with Slack's ephemeral messages: the others in the conversation do not see it
            await reply.send(reason, recipient={"id": sender.get("id")}, retry=False)
            return
        except Exception as e:
            log_warning(f"MSTeams: private refusal failed: {format_exception(e)}")
            if maybe_delivered(e):
                # The sender may have the reason already, and a public one would tell the others they were refused
                return
        await reply.send(_GENERIC_REFUSAL)

    return router
