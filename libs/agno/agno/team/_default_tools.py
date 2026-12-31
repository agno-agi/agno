"""Built-in tool factory functions for Team."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agno.team.team import Team

import asyncio
import contextlib
import json
from copy import copy
from typing import (
    Any,
    AsyncIterator,
    Dict,
    Iterator,
    List,
    Optional,
    Union,
    cast,
)
from uuid import uuid4

from pydantic import BaseModel

from agno.agent import Agent
from agno.db.base import AsyncBaseDb, BaseDb, SessionType
from agno.exceptions import RunCancelledException
from agno.filters import FilterExpr
from agno.knowledge.types import KnowledgeFilter
from agno.media import Audio, File, Image, Video
from agno.memory import MemoryManager
from agno.models.message import Message, MessageReferences
from agno.run import RunContext
from agno.run.agent import (
    RunCancelledEvent as AgentRunCancelledEvent,
)
from agno.run.agent import (
    RunCompletedEvent as AgentRunCompletedEvent,
)
from agno.run.agent import (
    RunErrorEvent as AgentRunErrorEvent,
)
from agno.run.agent import (
    RunOutput,
    RunOutputEvent,
)
from agno.run.cancel import (
    araise_if_cancelled,
    aregister_member_run,
    raise_if_cancelled,
    register_member_drain_task,
    register_member_run,
    stopped_run,
)
from agno.run.steer import STOPPED_BY_STEER, stopped_by_steer
from agno.run.team import (
    RunCancelledEvent as TeamMemberRunCancelledEvent,
)
from agno.run.team import (
    RunCompletedEvent as TeamMemberRunCompletedEvent,
)
from agno.run.team import (
    RunErrorEvent as TeamMemberRunErrorEvent,
)
from agno.run.team import (
    TeamRunOutput,
    TeamRunOutputEvent,
)
from agno.session import TeamSession
from agno.team._members import member_knowledge_filters, member_storage
from agno.tools.function import Function
from agno.utils.agent import get_chat_history_json, search_chat_history_text
from agno.utils.callables import _run_bound
from agno.utils.events import (
    create_run_cancelled_event,
    create_team_run_cancelled_event,
    create_team_tool_call_completed_event,
    create_tool_call_completed_event,
)
from agno.utils.knowledge import (
    get_agentic_or_user_search_filters,
    get_run_response_kwarg,
    get_user_id_kwarg,
)
from agno.utils.log import (
    log_debug,
    log_info,
    log_warning,
    use_agent_logger,
    use_team_logger,
)
from agno.utils.merge_dict import merge_dictionaries
from agno.utils.response import (
    check_if_run_cancelled,
)
from agno.utils.team import (
    add_interaction_to_team_run_context,
    format_member_agent_task,
    get_member_session_id,
)
from agno.utils.timer import Timer

# Terminal events emitted by a member (Agent or sub-Team); forwarded even when draining after cancel.
_MEMBER_TERMINAL_EVENT_TYPES = (
    AgentRunCancelledEvent,
    AgentRunCompletedEvent,
    AgentRunErrorEvent,
    TeamMemberRunCancelledEvent,
    TeamMemberRunCompletedEvent,
    TeamMemberRunErrorEvent,
)


def _stopped_member_events(
    member_run: Optional[Union[RunOutput, TeamRunOutput]], parent_run_id: Optional[str]
) -> List[Union[RunOutputEvent, TeamRunOutputEvent]]:
    """The events that end the run of a member that a steer to its team stopped while it streamed.

    The member cannot yield them, because the cancellation of its task carries on up. Without them,
    whoever reads the team's stream never learns that the member's run ended, nor the tool calls it
    had started: each of those is reported as ended and interrupted, then the run as cancelled.
    Empty when anything else stopped the member: that ends the team's run too.
    """
    if member_run is None or not stopped_by_steer():
        return []
    events: List[Union[RunOutputEvent, TeamRunOutputEvent]] = []
    of_team = isinstance(member_run, TeamRunOutput)
    for tool in member_run.tools or []:
        # A call the member's run was stopped in has no result (see mark_stopped_tool_calls)
        if tool.interrupted and tool.result is None:
            if of_team:
                events.append(create_team_tool_call_completed_event(from_run_response=member_run, tool=tool))  # type: ignore[arg-type]
            else:
                events.append(create_tool_call_completed_event(from_run_response=member_run, tool=tool))  # type: ignore[arg-type]
    if of_team:
        events.append(create_team_run_cancelled_event(from_run_response=member_run, reason=STOPPED_BY_STEER))  # type: ignore[arg-type]
    else:
        events.append(create_run_cancelled_event(from_run_response=member_run, reason=STOPPED_BY_STEER))  # type: ignore[arg-type]
    for event in events:
        event.parent_run_id = member_run.parent_run_id or parent_run_id
    return events


def _member_run_kwargs(team: "Team", member: Any, parent_run_id: Optional[str]) -> Dict[str, Any]:
    """Identify this delegation before the member runs its hooks or stores its result."""
    from agno.agents.base import BaseExternalAgent
    from agno.team.team import Team

    if isinstance(member, BaseExternalAgent):
        return {"_team_id": team.id}
    if isinstance(member, (Agent, Team)):
        return {"_parent_run_id": parent_run_id}
    return {}


def _cascading_cancel_run(run_id: str) -> bool:
    """Cancel a run and cascade through children if it's a sub-team.

    Lazy import to avoid circular dependency with `agno.team._run`.
    """
    from agno.team._run import cancel_run as _team_cancel_run

    return _team_cancel_run(run_id)


async def _acascading_cancel_run(run_id: str) -> bool:
    """Async variant of :func:`_cascading_cancel_run`."""
    from agno.team._run import acancel_run as _team_acancel_run

    return await _team_acancel_run(run_id)


def _get_update_user_memory_function(
    team: "Team", user_id: Optional[str] = None, run_response: Optional[TeamRunOutput] = None, async_mode: bool = False
) -> Function:
    @_run_bound
    def update_user_memory(task: str) -> str:
        """
        Use this function to submit a task to modify the Agent's memory.
        Describe the task in detail and be specific.
        The task can include adding a memory, updating a memory, deleting a memory, or clearing all memories.

        Args:
            task: The task to update the memory. Be specific and describe the task in detail.

        Returns:
            str: A string indicating the status of the update.
        """
        team.memory_manager = cast(MemoryManager, team.memory_manager)
        response = team.memory_manager.update_memory_task(
            task=task, user_id=user_id, run_metrics=run_response.metrics if run_response else None
        )
        return response

    @_run_bound
    async def aupdate_user_memory(task: str) -> str:
        """
        Use this function to submit a task to modify the Agent's memory.
        Describe the task in detail and be specific.
        The task can include adding a memory, updating a memory, deleting a memory, or clearing all memories.

        Args:
            task: The task to update the memory. Be specific and describe the task in detail.

        Returns:
            str: A string indicating the status of the update.
        """
        team.memory_manager = cast(MemoryManager, team.memory_manager)
        response = await team.memory_manager.aupdate_memory_task(
            task=task, user_id=user_id, run_metrics=run_response.metrics if run_response else None
        )
        return response

    if async_mode:
        update_memory_function = aupdate_user_memory
    else:
        update_memory_function = update_user_memory  # type: ignore

    return Function.from_callable(update_memory_function, name="update_user_memory")


def _get_chat_history_function(team: "Team", session: TeamSession, async_mode: bool = False):
    @_run_bound
    def get_chat_history(num_chats: Optional[int] = None) -> str:
        """
        Use this function to get the team chat history, oldest first.
        Leave the num_chats parameter blank to get the entire chat history.
        Example:
            - To get the last chat, use num_chats=1
            - To get the last 5 chats, use num_chats=5
            - To get all chats, leave num_chats blank

        Args:
            num_chats: The number of chats to return.
                Each chat contains 2 messages. One from the user and one from the team.
                Default: None

        Returns:
            str: A JSON string containing a list of dictionaries representing the team chat history.
        """
        return get_chat_history_json(session, num_chats=num_chats, team_id=team.id)

    @_run_bound
    async def aget_chat_history(num_chats: Optional[int] = None) -> str:
        """
        Use this function to get the team chat history, oldest first.
        Leave the num_chats parameter blank to get the entire chat history.
        Example:
            - To get the last chat, use num_chats=1
            - To get the last 5 chats, use num_chats=5
            - To get all chats, leave num_chats blank

        Args:
            num_chats: The number of chats to return.
                Each chat contains 2 messages. One from the user and one from the team.
                Default: None

        Returns:
            str: A JSON string containing a list of dictionaries representing the team chat history.
        """
        return get_chat_history_json(session, num_chats=num_chats, team_id=team.id)

    if async_mode:
        get_chat_history_func = aget_chat_history
    else:
        get_chat_history_func = get_chat_history  # type: ignore
    return Function.from_callable(get_chat_history_func, name="get_chat_history")


def _search_chat_history_function(team: "Team", session: TeamSession, async_mode: bool = False):
    @_run_bound
    def search_chat_history(pattern: str, context_lines: int = 2) -> str:
        """Search the earlier turns of this conversation, including turns that are no longer in context.

        Use this to recover something said earlier: a name, number, path, decision or instruction.

        Args:
            pattern: Text to find, matched case-insensitively line by line against the user's
                messages and the replies. Separate alternatives with "|" to find any of them,
                e.g. "budget|deadline".
            context_lines: Lines of surrounding context to show around each match (at most 10).

        Returns:
            str: The matching lines, each labelled with its turn number and who said it.
        """
        return search_chat_history_text(session, pattern, context_lines, team_id=team.id)

    @_run_bound
    async def asearch_chat_history(pattern: str, context_lines: int = 2) -> str:
        """Search the earlier turns of this conversation, including turns that are no longer in context.

        Use this to recover something said earlier: a name, number, path, decision or instruction.

        Args:
            pattern: Text to find, matched case-insensitively line by line against the user's
                messages and the replies. Separate alternatives with "|" to find any of them,
                e.g. "budget|deadline".
            context_lines: Lines of surrounding context to show around each match (at most 10).

        Returns:
            str: The matching lines, each labelled with its turn number and who said it.
        """
        return search_chat_history_text(session, pattern, context_lines, team_id=team.id)

    if async_mode:
        return Function.from_callable(asearch_chat_history, name="search_chat_history")
    return Function.from_callable(search_chat_history, name="search_chat_history")


def _update_session_state_tool(team: "Team", run_context: RunContext, session_state_updates: dict) -> str:
    """
    Update the shared session state.  Provide any updates as a dictionary of key-value pairs.
    Example:
        "session_state_updates": {"shopping_list": ["milk", "eggs", "bread"]}

    Args:
        session_state_updates (dict): The updates to apply to the shared session state. Should be a dictionary of key-value pairs.
    """
    if run_context.session_state is None:
        run_context.session_state = {}
    session_state = run_context.session_state
    for key, value in session_state_updates.items():
        session_state[key] = value

    return f"Updated session state: {session_state}"


def _search_past_sessions_function(
    team: "Team",
    num_past_sessions_to_search: Optional[int] = None,
    num_past_session_runs_in_search: Optional[int] = None,
    user_id: Optional[str] = None,
    current_session_id: Optional[str] = None,
    async_mode: bool = False,
) -> Function:
    """Factory for search_past_sessions tool for Team."""

    from agno.agent._default_tools import _extract_session_preview
    from agno.team._init import _has_async_db

    _limit = num_past_sessions_to_search if num_past_sessions_to_search is not None else 20
    _num_runs = num_past_session_runs_in_search if num_past_session_runs_in_search is not None else 3

    @_run_bound
    def search_past_sessions() -> str:
        """List previous chat sessions with short previews.
        Use read_past_session to read the full conversation for a specific session.

        Returns:
            str: JSON list of session previews with session_id, created_at, and runs (user/assistant pairs).
        """
        if team.db is None:
            return json.dumps([])

        team.db = cast(BaseDb, team.db)
        selected_sessions = team.db.get_sessions(
            session_type=SessionType.TEAM,
            limit=_limit,
            user_id=user_id,
            sort_by="created_at",
            sort_order="desc",
        )

        results: list = []
        for session in selected_sessions:
            if not isinstance(session, TeamSession) or not session.runs:
                continue
            if current_session_id and session.session_id == current_session_id:
                continue
            results.append(_extract_session_preview(session, num_runs=_num_runs))

        return json.dumps(results, ensure_ascii=False)

    @_run_bound
    async def asearch_past_sessions() -> str:
        """List previous chat sessions with short previews.
        Use read_past_session to read the full conversation for a specific session.

        Returns:
            str: JSON list of session previews with session_id, created_at, and runs (user/assistant pairs).
        """
        if team.db is None:
            return json.dumps([])

        if _has_async_db(team):
            selected_sessions = await cast(AsyncBaseDb, team.db).get_sessions(  # type: ignore
                session_type=SessionType.TEAM,
                limit=_limit,
                user_id=user_id,
                sort_by="created_at",
                sort_order="desc",
            )
        else:
            selected_sessions = team.db.get_sessions(  # type: ignore
                session_type=SessionType.TEAM,
                limit=_limit,
                user_id=user_id,
                sort_by="created_at",
                sort_order="desc",
            )

        results: list = []
        for session in selected_sessions:
            if not isinstance(session, TeamSession) or not session.runs:
                continue
            if current_session_id and session.session_id == current_session_id:
                continue
            results.append(_extract_session_preview(session, num_runs=_num_runs))

        return json.dumps(results, ensure_ascii=False)

    if async_mode and _has_async_db(team):
        return Function.from_callable(asearch_past_sessions, name="search_past_sessions")
    return Function.from_callable(search_past_sessions, name="search_past_sessions")


def _read_past_session_function(
    team: "Team",
    user_id: Optional[str] = None,
    async_mode: bool = False,
) -> Function:
    """Factory for read_past_session tool for Team."""

    from agno.agent._default_tools import _get_message_text
    from agno.team._init import _has_async_db

    @_run_bound
    def read_past_session(session_id: str, num_runs: Optional[int] = None) -> str:
        """Read the full conversation from a previous session.
        Use search_past_sessions first to find relevant sessions.

        Args:
            session_id: The session ID to read (from search results).
            num_runs: Maximum number of runs to include. Default: all runs.

        Returns:
            str: The conversation formatted as User/Assistant message pairs.
        """
        if team.db is None:
            return "No database configured."

        team.db = cast(BaseDb, team.db)
        session = team.db.get_session(
            session_id=session_id,
            session_type=SessionType.TEAM,
            user_id=user_id,
        )

        if session is None or not isinstance(session, TeamSession) or not session.runs:
            return "Session not found."

        lines: list = []
        lines.append(f"Session: {session.session_id}")
        if session.created_at:
            lines.append(f"Created: {session.created_at}")
        lines.append("")

        runs = session.runs if num_runs is None else session.runs[:num_runs]
        for run in runs:
            for msg in run.messages or []:
                if msg.role not in ("user", "assistant"):
                    continue
                text = _get_message_text(msg)
                if text:
                    role_label = "User" if msg.role == "user" else "Assistant"
                    lines.append(f"{role_label}: {text}")
                    lines.append("")

        return "\n".join(lines) if lines else "No messages found in session."

    @_run_bound
    async def aread_past_session(session_id: str, num_runs: Optional[int] = None) -> str:
        """Read the full conversation from a previous session.
        Use search_past_sessions first to find relevant sessions.

        Args:
            session_id: The session ID to read (from search results).
            num_runs: Maximum number of runs to include. Default: all runs.

        Returns:
            str: The conversation formatted as User/Assistant message pairs.
        """
        if team.db is None:
            return "No database configured."

        if _has_async_db(team):
            session = await cast(AsyncBaseDb, team.db).get_session(  # type: ignore
                session_id=session_id,
                session_type=SessionType.TEAM,
                user_id=user_id,
            )
        else:
            session = team.db.get_session(  # type: ignore
                session_id=session_id,
                session_type=SessionType.TEAM,
                user_id=user_id,
            )

        if session is None or not isinstance(session, TeamSession) or not session.runs:
            return "Session not found."

        lines: list = []
        lines.append(f"Session: {session.session_id}")
        if session.created_at:
            lines.append(f"Created: {session.created_at}")
        lines.append("")

        runs = session.runs if num_runs is None else session.runs[:num_runs]
        for run in runs:
            for msg in run.messages or []:
                if msg.role not in ("user", "assistant"):
                    continue
                text = _get_message_text(msg)
                if text:
                    role_label = "User" if msg.role == "user" else "Assistant"
                    lines.append(f"{role_label}: {text}")
                    lines.append("")

        return "\n".join(lines) if lines else "No messages found in session."

    if async_mode and _has_async_db(team):
        return Function.from_callable(aread_past_session, name="read_past_session")
    return Function.from_callable(read_past_session, name="read_past_session")


def _get_delegate_task_function(
    team: "Team",
    run_response: TeamRunOutput,
    run_context: RunContext,
    session: TeamSession,
    team_run_context: Dict[str, Any],
    user_id: Optional[str] = None,
    stream: bool = False,
    stream_events: bool = False,
    async_mode: bool = False,
    input: Optional[str] = None,  # Used for determine_input_for_members=False
    images: Optional[List[Image]] = None,
    videos: Optional[List[Video]] = None,
    audio: Optional[List[Audio]] = None,
    files: Optional[List[File]] = None,
    add_history_to_context: Optional[bool] = None,
    add_dependencies_to_context: Optional[bool] = None,
    add_session_state_to_context: Optional[bool] = None,
    debug_mode: Optional[bool] = None,
) -> Function:
    from agno.team import _compaction
    from agno.team._init import _initialize_member
    from agno.team._run import _record_opted_out_media, _update_team_media
    from agno.team._tools import (
        _determine_team_member_interactions,
        _find_member_by_id,
        _get_history_for_member_agent,
        _propagate_member_pause,
    )

    if not images:
        images = []
    if not videos:
        videos = []
    if not audio:
        audio = []
    if not files:
        files = []

    def _setup_delegate_task_to_member(member_agent: Union[Agent, "Team"], task: str):
        # 1. Initialize the member agent

        _initialize_member(team, member_agent)

        # If team has send_media_to_model=False, ensure member agent also has it set to False
        # This allows tools to access files while preventing models from receiving them
        if not team.send_media_to_model and hasattr(member_agent, "send_media_to_model"):
            member_agent.send_media_to_model = False

        # 2. Handle respond_directly nuances
        if team.respond_directly:
            # Since we return the response directly from the member agent, we need to set the output schema from the team down.
            # Get output_schema from run_context
            team_output_schema = run_context.output_schema if run_context else None
            if not member_agent.output_schema and team_output_schema:
                member_agent.output_schema = team_output_schema

            # If the member will produce structured output, we need to parse the response
            if member_agent.output_schema is not None:
                team._member_response_model = member_agent.output_schema

        # 3. Handle enable_agentic_knowledge_filters on the member agent. Only a native member has
        # this setting; a harness member (Claude Code, Codex) has no knowledge base.
        if (
            team.enable_agentic_knowledge_filters
            and hasattr(member_agent, "enable_agentic_knowledge_filters")
            and not member_agent.enable_agentic_knowledge_filters
        ):
            member_agent.enable_agentic_knowledge_filters = team.enable_agentic_knowledge_filters

        # 4. Determine team context to send
        team_member_interactions_str = _determine_team_member_interactions(
            team, team_run_context, images=images, videos=videos, audio=audio, files=files
        )

        # 5. Get the team history
        # When the member is a sub-team, filter history by that team's id
        # so it receives its own history rather than the parent's.
        team_history_str = None
        if team.add_team_history_to_members and session:
            from agno.team.team import Team

            member_team_id = member_agent.id if isinstance(member_agent, Team) else None
            team_history_str = session.get_team_history_context(
                team_id=member_team_id, num_runs=team.num_team_history_runs
            )

        # 6. Create the member agent task or use the input directly
        if team.determine_input_for_members is False:
            member_agent_task = input  # type: ignore
        else:
            member_agent_task = task

        if team_history_str or team_member_interactions_str:
            member_agent_task = format_member_agent_task(  # type: ignore
                task_description=member_agent_task or "",
                team_member_interactions_str=team_member_interactions_str,
                team_history_str=team_history_str,
            )

        # 7. Add member-level history for the member if enabled (because we won't load the session for the member, so history won't be loaded automatically)
        history = None
        if hasattr(member_agent, "add_history_to_context") and member_agent.add_history_to_context:
            history = _get_history_for_member_agent(team, session, member_agent)
            if history:
                if isinstance(member_agent_task, str):
                    history.append(Message(role="user", content=member_agent_task))

        return member_agent_task, history

    def _process_delegate_task_to_member(
        member_agent_run_response: Optional[Union[TeamRunOutput, RunOutput]],
        member_agent: Union[Agent, "Team"],
        delegated_task: Union[str, Message],
        member_session_state_copy: Dict[str, Any],
    ):
        # Add team run id to the member run

        if member_agent_run_response is not None:
            member_agent_run_response.parent_run_id = run_response.run_id  # type: ignore

        # Update the top-level team run_response tool call to have the run_id of the member run
        if run_response.tools is not None and member_agent_run_response is not None:
            for tool in run_response.tools:
                if tool.tool_name and tool.tool_name.lower() == "delegate_task_to_member":
                    tool.child_run_id = member_agent_run_response.run_id  # type: ignore

        # Update the team run context
        member_name = member_agent.name if member_agent.name else member_agent.id if member_agent.id else "Unknown"
        # The task the leader asked for, never the prompt assembled from it.
        # That prompt already contains every earlier interaction, so recording
        # it here would nest each block inside the next one.
        if isinstance(delegated_task, str):
            normalized_task = delegated_task
        elif delegated_task.content:
            normalized_task = str(delegated_task.content)
        else:
            normalized_task = ""
        add_interaction_to_team_run_context(
            team_run_context=team_run_context,
            member_name=member_name,
            task=normalized_task,
            run_response=member_agent_run_response,  # type: ignore
        )

        # Add the member run to the team run response if enabled
        if run_response and member_agent_run_response:
            run_response.add_member_run(member_agent_run_response)

        # Scrub the member run based on that member's storage flags before storing
        if member_agent_run_response:
            if not member_storage(member_agent).keeps_all:
                from agno.agent._run import scrub_run_output_for_storage

                # Recorded before the scrub: by here the ids exist nowhere else.
                if not member_storage(member_agent).media:
                    _record_opted_out_media(run_response, member_agent_run_response)
                scrub_run_output_for_storage(member_agent, run_response=member_agent_run_response)  # type: ignore[arg-type]

            # Add the member run to the team session. The session copy is what
            # the member replays as its own history, so it holds envelopes from
            # the moment the run lands, not only once it is read back from the
            # database. The live object still goes to the caller whole.
            from agno.team._run import _member_run_for_storage

            session.upsert_run(_member_run_for_storage(team, session, member_agent_run_response))

        # Update team session state
        merge_dictionaries(run_context.session_state, member_session_state_copy)  # type: ignore

        # Update the team media
        if member_agent_run_response is not None:
            _update_team_media(team, member_agent_run_response)  # type: ignore

    async def _aprocess_delegate_task_to_member(
        member_agent_run_response: Optional[Union[TeamRunOutput, RunOutput]],
        member_agent: Union[Agent, "Team"],
        delegated_task: Union[str, Message],
        member_session_state_copy: Dict[str, Any],
    ):
        """Async twin of the sync post-processor above.

        Shared team state (the run context interactions, the session's runs,
        the team media, the session-state merge) is mutated on the event loop,
        so concurrent member fan-outs stay serialized the way the sync path's
        single thread serializes them. Only the storage step, which may write
        an offloaded payload, runs off the loop, inside the a-variant of the
        storage helper.
        """
        # Add team run id to the member run

        if member_agent_run_response is not None:
            member_agent_run_response.parent_run_id = run_response.run_id  # type: ignore

        # Update the top-level team run_response tool call to have the run_id of the member run
        if run_response.tools is not None and member_agent_run_response is not None:
            for tool in run_response.tools:
                if tool.tool_name and tool.tool_name.lower() == "delegate_task_to_member":
                    tool.child_run_id = member_agent_run_response.run_id  # type: ignore

        # Update the team run context
        member_name = member_agent.name if member_agent.name else member_agent.id if member_agent.id else "Unknown"
        # The task the leader asked for, never the prompt assembled from it.
        # That prompt already contains every earlier interaction, so recording
        # it here would nest each block inside the next one.
        if isinstance(delegated_task, str):
            normalized_task = delegated_task
        elif delegated_task.content:
            normalized_task = str(delegated_task.content)
        else:
            normalized_task = ""
        add_interaction_to_team_run_context(
            team_run_context=team_run_context,
            member_name=member_name,
            task=normalized_task,
            run_response=member_agent_run_response,  # type: ignore
        )

        # Add the member run to the team run response if enabled
        if run_response and member_agent_run_response:
            run_response.add_member_run(member_agent_run_response)

        # Scrub the member run based on that member's storage flags before storing
        if member_agent_run_response:
            if not member_storage(member_agent).keeps_all:
                from agno.agent._run import scrub_run_output_for_storage

                # Recorded before the scrub: by here the ids exist nowhere else.
                if not member_storage(member_agent).media:
                    _record_opted_out_media(run_response, member_agent_run_response)
                scrub_run_output_for_storage(member_agent, run_response=member_agent_run_response)  # type: ignore[arg-type]

            # Add the member run to the team session. The session copy is what
            # the member replays as its own history, so it holds envelopes from
            # the moment the run lands, not only once it is read back from the
            # database. The live object still goes to the caller whole.
            from agno.team._run import _amember_run_for_storage

            session.upsert_run(await _amember_run_for_storage(team, session, member_agent_run_response))

        # Update team session state
        merge_dictionaries(run_context.session_state, member_session_state_copy)  # type: ignore

        # Update the team media
        if member_agent_run_response is not None:
            _update_team_media(team, member_agent_run_response)  # type: ignore

    @_run_bound
    def delegate_task_to_member(member_id: str, task: str) -> Iterator[Union[RunOutputEvent, TeamRunOutputEvent, str]]:
        """Use this function to delegate a task to the selected team member.

        Args:
            member_id (str): The ID of the member to delegate the task to, exactly as it appears in <team_members>.
            task (str): A clear and concise description of the task the member should achieve, including what a good result looks like.
        Returns:
            str: The result of the delegated task.
        """

        # Find the member agent using the helper function
        result = _find_member_by_id(team, member_id, run_context=run_context)
        if result is None:
            yield f"Member with ID {member_id} not found in the team or any subteams. Please choose the correct member from the list of members:\n\n{team.get_members_system_message_content(indent=0, run_context=run_context)}"
            return

        _, member_agent = result
        # Fold the member's history first when it has grown past the member's own threshold
        _compaction.compact_member_history(team, session, member_agent, run_response)
        member_agent_task, history = _setup_delegate_task_to_member(member_agent=member_agent, task=task)

        # Make sure for the member agent, we are using the agent logger
        use_agent_logger()

        member_session_state_copy = copy(run_context.session_state)

        member_agent_run_response = None
        try:
            if stream:
                member_run_id = str(uuid4())
                if run_response.run_id is not None:
                    register_member_run(run_response.run_id, member_run_id)
                member_agent_run_response_stream = member_agent.run(
                    input=member_agent_task if not history else history,
                    user_id=user_id,
                    # Local members share the team's session_id; a remote member keeps its own
                    session_id=get_member_session_id(member_agent, session.session_id),
                    session_state=member_session_state_copy,  # Send a copy to the agent
                    images=images,
                    videos=videos,
                    audio=audio,
                    files=files,
                    stream=True,
                    stream_events=stream_events or team.stream_member_events,
                    debug_mode=debug_mode,
                    dependencies=run_context.dependencies,
                    add_dependencies_to_context=add_dependencies_to_context,
                    metadata=run_context.metadata,
                    add_session_state_to_context=add_session_state_to_context,
                    knowledge_filters=member_knowledge_filters(member_agent, run_context),
                    run_id=member_run_id,
                    yield_run_output=True,
                    **_member_run_kwargs(team, member_agent, run_response.run_id),
                )
                draining_after_cancel = False
                for member_agent_run_output_event in member_agent_run_response_stream:
                    # Do NOT break out of the loop, Iterator need to exit properly
                    if isinstance(member_agent_run_output_event, (TeamRunOutput, RunOutput)):
                        member_agent_run_response = member_agent_run_output_event  # type: ignore
                        continue  # Don't yield TeamRunOutput or RunOutput, only yield events

                    if isinstance(member_agent_run_output_event, _MEMBER_TERMINAL_EVENT_TYPES):
                        member_agent_run_output_event.parent_run_id = (
                            member_agent_run_output_event.parent_run_id or run_response.run_id
                        )
                        yield member_agent_run_output_event  # type: ignore
                        if member_agent_run_output_event.is_cancelled:
                            draining_after_cancel = True
                        continue

                    if draining_after_cancel:
                        continue

                    member_agent_run_output_event.parent_run_id = (
                        member_agent_run_output_event.parent_run_id or run_response.run_id
                    )
                    yield member_agent_run_output_event  # type: ignore

                    try:
                        if run_response.run_id is not None:
                            raise_if_cancelled(run_response.run_id)
                    except RunCancelledException:
                        if member_run_id:
                            _cascading_cancel_run(member_run_id)
                        draining_after_cancel = True
                        continue
                if draining_after_cancel:
                    raise RunCancelledException("")
            else:
                member_run_id = str(uuid4())
                if run_response.run_id is not None:
                    register_member_run(run_response.run_id, member_run_id)
                member_agent_run_response = member_agent.run(  # type: ignore
                    input=member_agent_task if not history else history,  # type: ignore
                    user_id=user_id,
                    # Local members share the team's session_id; a remote member keeps its own
                    session_id=get_member_session_id(member_agent, session.session_id),
                    session_state=member_session_state_copy,  # Send a copy to the agent
                    images=images,
                    videos=videos,
                    audio=audio,
                    files=files,
                    stream=False,
                    debug_mode=debug_mode,
                    dependencies=run_context.dependencies,
                    add_dependencies_to_context=add_dependencies_to_context,
                    add_session_state_to_context=add_session_state_to_context,
                    metadata=run_context.metadata,
                    knowledge_filters=member_knowledge_filters(member_agent, run_context),
                    run_id=member_run_id,
                    **_member_run_kwargs(team, member_agent, run_response.run_id),
                )

                check_if_run_cancelled(member_agent_run_response)  # type: ignore
                # Also check if the parent team's run was cancelled while the member was executing
                if run_response.run_id is not None:
                    raise_if_cancelled(run_response.run_id)
        except RunCancelledException:
            use_team_logger()
            _process_delegate_task_to_member(
                member_agent_run_response,
                member_agent,
                task,  # type: ignore
                member_session_state_copy,  # type: ignore
            )
            raise

        # Check if the member run is paused (HITL)
        if member_agent_run_response is not None and member_agent_run_response.is_paused:
            _propagate_member_pause(run_response, member_agent, member_agent_run_response)
            use_team_logger()
            _process_delegate_task_to_member(
                member_agent_run_response,
                member_agent,
                task,  # type: ignore
                member_session_state_copy,  # type: ignore
            )
            yield f"Member '{member_agent.name}' requires human input before continuing."
            return

        if not stream:
            try:
                if member_agent_run_response.content is None and (  # type: ignore
                    member_agent_run_response.tools is None or len(member_agent_run_response.tools) == 0  # type: ignore
                ):
                    yield "No response from the member agent."
                elif isinstance(member_agent_run_response.content, str):  # type: ignore
                    content = member_agent_run_response.content.strip()  # type: ignore
                    if len(content) > 0:
                        yield content

                    # If the content is empty but we have tool calls
                    elif member_agent_run_response.tools is not None and len(member_agent_run_response.tools) > 0:  # type: ignore
                        tool_str = ""
                        for tool in member_agent_run_response.tools:  # type: ignore
                            if tool.result:
                                tool_str += f"{tool.result},"
                        yield tool_str.rstrip(",")

                elif issubclass(type(member_agent_run_response.content), BaseModel):  # type: ignore
                    yield member_agent_run_response.content.model_dump_json(indent=2)  # type: ignore
                else:
                    import json

                    yield json.dumps(member_agent_run_response.content, indent=2, ensure_ascii=False)  # type: ignore
            except Exception as e:
                yield str(e)

        # Afterward, switch back to the team logger
        use_team_logger()

        _process_delegate_task_to_member(
            member_agent_run_response,
            member_agent,
            task,  # type: ignore
            member_session_state_copy,  # type: ignore
        )

    @_run_bound
    async def adelegate_task_to_member(
        member_id: str, task: str
    ) -> AsyncIterator[Union[RunOutputEvent, TeamRunOutputEvent, str]]:
        """Use this function to delegate a task to the selected team member.

        Args:
            member_id (str): The ID of the member to delegate the task to, exactly as it appears in <team_members>.
            task (str): A clear and concise description of the task the member should achieve, including what a good result looks like.
        Returns:
            str: The result of the delegated task.
        """

        # Let the team's cancel handler await this task so add_member_run lands
        # on run_response before _acleanup_and_store persists.
        _current_task = asyncio.current_task()
        if _current_task is not None and run_response is not None and run_response.run_id:
            register_member_drain_task(run_response.run_id, _current_task)

        # Find the member agent using the helper function
        result = _find_member_by_id(team, member_id, run_context=run_context)
        if result is None:
            yield f"Member with ID {member_id} not found in the team or any subteams. Please choose the correct member from the list of members:\n\n{team.get_members_system_message_content(indent=0, run_context=run_context, async_mode=True)}"
            return

        _, member_agent = result
        # Fold the member's history first when it has grown past the member's own threshold
        await _compaction.acompact_member_history(team, session, member_agent, run_response)
        member_agent_task, history = _setup_delegate_task_to_member(member_agent=member_agent, task=task)

        # Make sure for the member agent, we are using the agent logger
        use_agent_logger()

        member_session_state_copy = copy(run_context.session_state)

        member_agent_run_response = None
        try:
            if stream:
                member_run_id = str(uuid4())
                if run_response.run_id is not None:
                    await aregister_member_run(run_response.run_id, member_run_id)
                member_agent_run_response_stream = member_agent.arun(  # type: ignore
                    input=member_agent_task if not history else history,
                    user_id=user_id,
                    # Local members share the team's session_id; a remote member keeps its own
                    session_id=get_member_session_id(member_agent, session.session_id),
                    session_state=member_session_state_copy,  # Send a copy to the agent
                    images=images,
                    videos=videos,
                    audio=audio,
                    files=files,
                    stream=True,
                    stream_events=stream_events or team.stream_member_events,
                    debug_mode=debug_mode,
                    dependencies=run_context.dependencies,
                    add_dependencies_to_context=add_dependencies_to_context,
                    add_session_state_to_context=add_session_state_to_context,
                    metadata=run_context.metadata,
                    knowledge_filters=member_knowledge_filters(member_agent, run_context),
                    run_id=member_run_id,
                    yield_run_output=True,
                    **_member_run_kwargs(team, member_agent, run_response.run_id),
                )
                draining_after_cancel = False
                async for member_agent_run_response_event in member_agent_run_response_stream:
                    # Do NOT break out of the loop, AsyncIterator need to exit properly
                    if isinstance(member_agent_run_response_event, (TeamRunOutput, RunOutput)):
                        member_agent_run_response = member_agent_run_response_event  # type: ignore
                        continue  # Don't yield TeamRunOutput or RunOutput, only yield events

                    if isinstance(member_agent_run_response_event, _MEMBER_TERMINAL_EVENT_TYPES):
                        member_agent_run_response_event.parent_run_id = (
                            member_agent_run_response_event.parent_run_id or run_response.run_id
                        )
                        yield member_agent_run_response_event  # type: ignore
                        if member_agent_run_response_event.is_cancelled:
                            draining_after_cancel = True
                        continue

                    if draining_after_cancel:
                        continue

                    member_agent_run_response_event.parent_run_id = member_agent_run_response_event.parent_run_id or (
                        run_response.run_id if run_response is not None else None
                    )
                    yield member_agent_run_response_event  # type: ignore

                    try:
                        if run_response.run_id is not None:
                            await araise_if_cancelled(run_response.run_id)
                    except RunCancelledException:
                        if member_run_id:
                            await _acascading_cancel_run(member_run_id)
                        draining_after_cancel = True
                        continue
                if draining_after_cancel:
                    raise RunCancelledException("")
            else:
                member_run_id = str(uuid4())
                if run_response.run_id is not None:
                    await aregister_member_run(run_response.run_id, member_run_id)
                member_agent_run_response = await member_agent.arun(  # type: ignore
                    input=member_agent_task if not history else history,
                    user_id=user_id,
                    # Local members share the team's session_id; a remote member keeps its own
                    session_id=get_member_session_id(member_agent, session.session_id),
                    session_state=member_session_state_copy,  # Send a copy to the agent
                    images=images,
                    videos=videos,
                    audio=audio,
                    files=files,
                    stream=False,
                    debug_mode=debug_mode,
                    dependencies=run_context.dependencies,
                    add_dependencies_to_context=add_dependencies_to_context,
                    add_session_state_to_context=add_session_state_to_context,
                    metadata=run_context.metadata,
                    knowledge_filters=member_knowledge_filters(member_agent, run_context),
                    run_id=member_run_id,
                    **_member_run_kwargs(team, member_agent, run_response.run_id),
                )
                check_if_run_cancelled(member_agent_run_response)  # type: ignore
                # Also check if the parent team's run was cancelled while the member was executing
                if run_response.run_id is not None:
                    await araise_if_cancelled(run_response.run_id)
        except (RunCancelledException, asyncio.CancelledError) as stopped:
            # A cancelled run hands back what it has. A member stopped with its task (a steer stopped
            # the leader's tool batch, or the team's own task ended) hands it over on the cancellation.
            use_team_logger()
            member_agent_run_response = member_agent_run_response or stopped_run(stopped)
            await _aprocess_delegate_task_to_member(
                member_agent_run_response,
                member_agent,
                task,  # type: ignore
                member_session_state_copy,  # type: ignore
            )
            if stream and isinstance(stopped, asyncio.CancelledError):
                for stopped_event in _stopped_member_events(member_agent_run_response, run_response.run_id):
                    yield stopped_event  # type: ignore
            raise

        # Check if the member run is paused (HITL)
        if member_agent_run_response is not None and member_agent_run_response.is_paused:
            _propagate_member_pause(run_response, member_agent, member_agent_run_response)
            use_team_logger()
            await _aprocess_delegate_task_to_member(
                member_agent_run_response,
                member_agent,
                task,  # type: ignore
                member_session_state_copy,  # type: ignore
            )
            yield f"Member '{member_agent.name}' requires human input before continuing."
            return

        if not stream:
            try:
                if member_agent_run_response.content is None and (  # type: ignore
                    member_agent_run_response.tools is None or len(member_agent_run_response.tools) == 0  # type: ignore
                ):
                    yield "No response from the member agent."
                elif isinstance(member_agent_run_response.content, str):  # type: ignore
                    if len(member_agent_run_response.content.strip()) > 0:  # type: ignore
                        yield member_agent_run_response.content  # type: ignore

                    # If the content is empty but we have tool calls
                    elif (
                        member_agent_run_response.tools is not None  # type: ignore
                        and len(member_agent_run_response.tools) > 0  # type: ignore
                    ):
                        yield ",".join([tool.result for tool in member_agent_run_response.tools if tool.result])  # type: ignore
                elif issubclass(type(member_agent_run_response.content), BaseModel):  # type: ignore
                    yield member_agent_run_response.content.model_dump_json(indent=2)  # type: ignore
                else:
                    import json

                    yield json.dumps(member_agent_run_response.content, indent=2, ensure_ascii=False)  # type: ignore
            except Exception as e:
                yield str(e)

        # Afterward, switch back to the team logger
        use_team_logger()

        await _aprocess_delegate_task_to_member(
            member_agent_run_response,
            member_agent,
            task,  # type: ignore
            member_session_state_copy,  # type: ignore
        )

    # When the task should be delegated to all members
    @_run_bound
    def delegate_task_to_members(task: str) -> Iterator[Union[RunOutputEvent, TeamRunOutputEvent, str]]:
        """
        Use this function to send one task to every member agent and return their responses.
        One call reaches all members; do not call it once per member.

        Args:
            task (str): A clear and concise description of the task to send to member agents, including what a good result looks like.
        Returns:
            str: The result of the delegated task.
        """
        from agno.utils.callables import get_resolved_members

        resolved_members = get_resolved_members(team, run_context) or []

        # Run all the members sequentially
        for _, member_agent in enumerate(resolved_members):
            # Fold the member's history first when it has grown past the member's own threshold
            _compaction.compact_member_history(team, session, member_agent, run_response)
            member_agent_task, history = _setup_delegate_task_to_member(member_agent=member_agent, task=task)

            member_session_state_copy = copy(run_context.session_state)
            member_agent_run_response = None
            try:
                if stream:
                    member_run_id = str(uuid4())
                    if run_response.run_id is not None:
                        register_member_run(run_response.run_id, member_run_id)
                    member_agent_run_response_stream = member_agent.run(
                        input=member_agent_task if not history else history,
                        user_id=user_id,
                        # Local members share the team's session_id; a remote member keeps its own
                        session_id=get_member_session_id(member_agent, session.session_id),
                        session_state=member_session_state_copy,  # Send a copy to the agent
                        images=images,
                        videos=videos,
                        audio=audio,
                        files=files,
                        stream=True,
                        stream_events=stream_events or team.stream_member_events,
                        knowledge_filters=member_knowledge_filters(member_agent, run_context),
                        debug_mode=debug_mode,
                        dependencies=run_context.dependencies,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                        metadata=run_context.metadata,
                        run_id=member_run_id,
                        yield_run_output=True,
                        **_member_run_kwargs(team, member_agent, run_response.run_id),
                    )
                    draining_after_cancel = False
                    for member_agent_run_response_chunk in member_agent_run_response_stream:
                        # Do NOT break out of the loop, Iterator need to exit properly
                        if isinstance(member_agent_run_response_chunk, (TeamRunOutput, RunOutput)):
                            member_agent_run_response = member_agent_run_response_chunk  # type: ignore
                            continue  # Don't yield TeamRunOutput or RunOutput, only yield events

                        if isinstance(member_agent_run_response_chunk, _MEMBER_TERMINAL_EVENT_TYPES):
                            member_agent_run_response_chunk.parent_run_id = (
                                member_agent_run_response_chunk.parent_run_id
                                or (run_response.run_id if run_response is not None else None)
                            )
                            yield member_agent_run_response_chunk  # type: ignore
                            if member_agent_run_response_chunk.is_cancelled:
                                draining_after_cancel = True
                            continue

                        if draining_after_cancel:
                            continue

                        member_agent_run_response_chunk.parent_run_id = (
                            member_agent_run_response_chunk.parent_run_id
                            or (run_response.run_id if run_response is not None else None)
                        )
                        yield member_agent_run_response_chunk  # type: ignore

                        try:
                            if run_response.run_id is not None:
                                raise_if_cancelled(run_response.run_id)
                        except RunCancelledException:
                            if member_run_id:
                                _cascading_cancel_run(member_run_id)
                            draining_after_cancel = True
                            continue
                    if draining_after_cancel:
                        raise RunCancelledException("")

                else:
                    member_run_id = str(uuid4())
                    if run_response.run_id is not None:
                        register_member_run(run_response.run_id, member_run_id)
                    member_agent_run_response = member_agent.run(  # type: ignore
                        input=member_agent_task if not history else history,
                        user_id=user_id,
                        # Local members share the team's session_id; a remote member keeps its own
                        session_id=get_member_session_id(member_agent, session.session_id),
                        session_state=member_session_state_copy,  # Send a copy to the agent
                        images=images,
                        videos=videos,
                        audio=audio,
                        files=files,
                        stream=False,
                        knowledge_filters=member_knowledge_filters(member_agent, run_context),
                        debug_mode=debug_mode,
                        dependencies=run_context.dependencies,
                        add_dependencies_to_context=add_dependencies_to_context,
                        add_session_state_to_context=add_session_state_to_context,
                        metadata=run_context.metadata,
                        run_id=member_run_id,
                        **_member_run_kwargs(team, member_agent, run_response.run_id),
                    )

                    check_if_run_cancelled(member_agent_run_response)  # type: ignore
                    if run_response.run_id is not None:
                        raise_if_cancelled(run_response.run_id)
            except RunCancelledException:
                _process_delegate_task_to_member(
                    member_agent_run_response,
                    member_agent,
                    task,  # type: ignore
                    member_session_state_copy,  # type: ignore
                )
                raise

            # Check if the member run is paused (HITL)
            if member_agent_run_response is not None and member_agent_run_response.is_paused:
                _propagate_member_pause(run_response, member_agent, member_agent_run_response)
                use_team_logger()
                _process_delegate_task_to_member(
                    member_agent_run_response,
                    member_agent,
                    task,  # type: ignore
                    member_session_state_copy,  # type: ignore
                )
                yield f"Agent {member_agent.name}: Requires human input before continuing."
                continue

            if not stream:
                try:
                    if member_agent_run_response.content is None and (  # type: ignore
                        member_agent_run_response.tools is None or len(member_agent_run_response.tools) == 0  # type: ignore
                    ):
                        yield f"Agent {member_agent.name}: No response from the member agent."
                    elif isinstance(member_agent_run_response.content, str):  # type: ignore
                        if len(member_agent_run_response.content.strip()) > 0:  # type: ignore
                            yield f"Agent {member_agent.name}: {member_agent_run_response.content}"  # type: ignore
                        elif (
                            member_agent_run_response.tools is not None and len(member_agent_run_response.tools) > 0  # type: ignore
                        ):
                            yield f"Agent {member_agent.name}: {','.join([tool.result for tool in member_agent_run_response.tools])}"  # type: ignore
                    elif issubclass(type(member_agent_run_response.content), BaseModel):  # type: ignore
                        yield f"Agent {member_agent.name}: {member_agent_run_response.content.model_dump_json(indent=2)}"  # type: ignore
                    else:
                        import json

                        yield f"Agent {member_agent.name}: {json.dumps(member_agent_run_response.content, indent=2, ensure_ascii=False)}"  # type: ignore
                except Exception as e:
                    yield f"Agent {member_agent.name}: Error - {str(e)}"

            _process_delegate_task_to_member(
                member_agent_run_response,
                member_agent,
                task,  # type: ignore
                member_session_state_copy,  # type: ignore
            )

        # After all the member runs, switch back to the team logger
        use_team_logger()

    # When the task should be delegated to all members
    @_run_bound
    async def adelegate_task_to_members(task: str) -> AsyncIterator[Union[RunOutputEvent, TeamRunOutputEvent, str]]:
        """Use this function to send one task to every member agent and return their responses.
        One call reaches all members; do not call it once per member.

        Args:
            task (str): A clear and concise description of the task to send to member agents, including what a good result looks like.
        Returns:
            str: The result of the delegated task.
        """
        from agno.utils.callables import get_resolved_members

        # Let the team's cancel handler await this task so add_member_run lands
        # on run_response before _acleanup_and_store persists.
        _current_task = asyncio.current_task()
        if _current_task is not None and run_response is not None and run_response.run_id:
            register_member_drain_task(run_response.run_id, _current_task)

        resolved_members = get_resolved_members(team, run_context) or []

        if stream:
            # Concurrent streaming: launch each member as a streaming worker and merge events
            done_marker = object()
            # The events that end the runs of the members a steer stopped, which they could not yield themselves
            stopped_events: List[Union[RunOutputEvent, TeamRunOutputEvent]] = []
            queue: "asyncio.Queue[Union[RunOutputEvent, TeamRunOutputEvent, str, object]]" = asyncio.Queue()

            async def stream_member(agent: Union[Agent, "Team"]) -> None:
                # Fold the member's history first when it has grown past the member's own threshold
                await _compaction.acompact_member_history(team, session, agent, run_response)
                member_agent_task, history = _setup_delegate_task_to_member(member_agent=agent, task=task)  # type: ignore
                member_session_state_copy = copy(run_context.session_state)

                member_run_id = str(uuid4())
                if run_response.run_id is not None:
                    await aregister_member_run(run_response.run_id, member_run_id)
                member_stream = agent.arun(  # type: ignore
                    input=member_agent_task if not history else history,
                    user_id=user_id,
                    session_id=get_member_session_id(agent, session.session_id),
                    session_state=member_session_state_copy,  # Send a copy to the agent
                    images=images,
                    videos=videos,
                    audio=audio,
                    files=files,
                    stream=True,
                    stream_events=stream_events or team.stream_member_events,
                    debug_mode=debug_mode,
                    knowledge_filters=member_knowledge_filters(agent, run_context),
                    dependencies=run_context.dependencies,
                    add_dependencies_to_context=add_dependencies_to_context,
                    add_session_state_to_context=add_session_state_to_context,
                    metadata=run_context.metadata,
                    run_id=member_run_id,
                    yield_run_output=True,
                    **_member_run_kwargs(team, agent, run_response.run_id),
                )
                member_agent_run_response = None
                try:
                    try:
                        draining_after_cancel = False
                        async for member_agent_run_output_event in member_stream:
                            # Do NOT break out of the loop, AsyncIterator need to exit properly
                            if isinstance(member_agent_run_output_event, (TeamRunOutput, RunOutput)):
                                member_agent_run_response = member_agent_run_output_event  # type: ignore
                                continue  # Don't yield TeamRunOutput or RunOutput, only yield events

                            if isinstance(member_agent_run_output_event, _MEMBER_TERMINAL_EVENT_TYPES):
                                member_agent_run_output_event.parent_run_id = (
                                    member_agent_run_output_event.parent_run_id
                                    or (run_response.run_id if run_response is not None else None)
                                )
                                await queue.put(member_agent_run_output_event)
                                if member_agent_run_output_event.is_cancelled:
                                    draining_after_cancel = True
                                continue

                            if draining_after_cancel:
                                continue

                            member_agent_run_output_event.parent_run_id = (
                                member_agent_run_output_event.parent_run_id
                                or (run_response.run_id if run_response is not None else None)
                            )
                            await queue.put(member_agent_run_output_event)

                            # Check if the parent team's run is cancelled - propagate to member
                            try:
                                if run_response.run_id is not None:
                                    await araise_if_cancelled(run_response.run_id)
                            except RunCancelledException:
                                if member_run_id:
                                    await _acascading_cancel_run(member_run_id)
                                draining_after_cancel = True
                                continue
                        if draining_after_cancel:
                            raise RunCancelledException("")
                    except asyncio.CancelledError as stopped:
                        # Stopped with its task: the member hands its run over on the cancellation
                        member_agent_run_response = member_agent_run_response or stopped_run(stopped)
                        stopped_events.extend(_stopped_member_events(member_agent_run_response, run_response.run_id))
                        raise
                    finally:
                        # Check if the member run is paused (HITL)
                        if member_agent_run_response is not None and member_agent_run_response.is_paused:
                            _propagate_member_pause(run_response, agent, member_agent_run_response)
                            await _aprocess_delegate_task_to_member(
                                member_agent_run_response,
                                agent,
                                task,  # type: ignore
                                member_session_state_copy,  # type: ignore
                            )
                            await queue.put(f"Agent {agent.name}: Requires human input before continuing.")
                        else:
                            await _aprocess_delegate_task_to_member(
                                member_agent_run_response,
                                agent,
                                task,  # type: ignore
                                member_session_state_copy,  # type: ignore
                            )
                finally:
                    await queue.put(done_marker)

            # Initialize and launch all members
            tasks: List[asyncio.Task[None]] = []
            for member_agent in resolved_members:
                current_agent = member_agent
                _initialize_member(team, current_agent)
                tasks.append(asyncio.create_task(stream_member(current_agent)))

            async def _stop_members() -> None:
                # Ensure tasks do not leak on cancellation
                for t in tasks:
                    if not t.done():
                        t.cancel()
                # Await cancellation to suppress warnings
                for t in tasks:
                    with contextlib.suppress(Exception, asyncio.CancelledError):
                        await t

            # Drain queue until all members reported done
            completed = 0
            try:
                while completed < len(tasks):
                    item = await queue.get()
                    if item is done_marker:
                        completed += 1
                    else:
                        yield item  # type: ignore
            except asyncio.CancelledError:
                # Stopped with its members. When a steer did it, the stream goes on: say which runs ended.
                await _stop_members()
                for stopped_event in stopped_events:
                    yield stopped_event  # type: ignore
                raise
            finally:
                await _stop_members()

            # Re-raise any member RunCancelledException so the team's outer loop sees the cancel.
            for t in tasks:
                if t.done() and not t.cancelled():
                    exc = t.exception()
                    if isinstance(exc, RunCancelledException):
                        raise exc
        else:
            # Non-streaming concurrent run of members; collect results when done
            tasks = []
            for member_agent_index, member_agent in enumerate(resolved_members):
                current_agent = member_agent
                # Fold the member's history first when it has grown past the member's own threshold
                await _compaction.acompact_member_history(team, session, current_agent, run_response)
                member_agent_task, history = _setup_delegate_task_to_member(member_agent=current_agent, task=task)

                async def run_member_agent(
                    member_agent=current_agent,
                    member_agent_task=member_agent_task,
                    history=history,
                    member_agent_index=member_agent_index,
                ) -> tuple[str, Optional[Union[Agent, "Team"]], Optional[Union[RunOutput, TeamRunOutput]]]:
                    member_session_state_copy = copy(run_context.session_state)
                    member_agent_run_response: Any = None

                    try:
                        member_run_id = str(uuid4())
                        if run_response.run_id is not None:
                            await aregister_member_run(run_response.run_id, member_run_id)
                        member_agent_run_response = await member_agent.arun(
                            input=member_agent_task if not history else history,
                            user_id=user_id,
                            # Local members share the team's session_id; a remote member keeps its own
                            session_id=get_member_session_id(member_agent, session.session_id),
                            session_state=member_session_state_copy,  # Send a copy to the agent
                            images=images,
                            videos=videos,
                            audio=audio,
                            files=files,
                            stream=False,
                            stream_events=stream_events,
                            debug_mode=debug_mode,
                            knowledge_filters=member_knowledge_filters(member_agent, run_context),
                            dependencies=run_context.dependencies,
                            add_dependencies_to_context=add_dependencies_to_context,
                            add_session_state_to_context=add_session_state_to_context,
                            metadata=run_context.metadata,
                            run_id=member_run_id,
                            **_member_run_kwargs(team, member_agent, run_response.run_id),
                        )
                        check_if_run_cancelled(member_agent_run_response)
                        if run_response.run_id is not None:
                            await araise_if_cancelled(run_response.run_id)
                    except (RunCancelledException, asyncio.CancelledError) as stopped:
                        # Stopped with its task: the member hands its run over on the cancellation
                        await _aprocess_delegate_task_to_member(
                            member_agent_run_response or stopped_run(stopped),
                            member_agent,
                            task,  # type: ignore
                            member_session_state_copy,  # type: ignore
                        )
                        raise

                    member_name = member_agent.name if member_agent.name else f"agent_{member_agent_index}"

                    # Check if the member run is paused (HITL) before processing
                    if member_agent_run_response is not None and member_agent_run_response.is_paused:
                        await _aprocess_delegate_task_to_member(
                            member_agent_run_response,
                            member_agent,
                            task,  # type: ignore
                            member_session_state_copy,  # type: ignore
                        )
                        return (
                            f"Agent {member_name}: Requires human input before continuing.",
                            member_agent,
                            member_agent_run_response,
                        )

                    await _aprocess_delegate_task_to_member(
                        member_agent_run_response,
                        member_agent,
                        task,  # type: ignore
                        member_session_state_copy,  # type: ignore
                    )

                    try:
                        if member_agent_run_response.content is None and (
                            member_agent_run_response.tools is None or len(member_agent_run_response.tools) == 0
                        ):
                            return (f"Agent {member_name}: No response from the member agent.", None, None)
                        elif isinstance(member_agent_run_response.content, str):
                            if len(member_agent_run_response.content.strip()) > 0:
                                return (f"Agent {member_name}: {member_agent_run_response.content}", None, None)
                            elif (
                                member_agent_run_response.tools is not None and len(member_agent_run_response.tools) > 0
                            ):
                                return (
                                    f"Agent {member_name}: {','.join([tool.result for tool in member_agent_run_response.tools])}",
                                    None,
                                    None,
                                )
                        elif issubclass(type(member_agent_run_response.content), BaseModel):
                            return (
                                f"Agent {member_name}: {member_agent_run_response.content.model_dump_json(indent=2)}",  # type: ignore
                                None,
                                None,
                            )
                        else:
                            import json

                            return (
                                f"Agent {member_name}: {json.dumps(member_agent_run_response.content, indent=2, ensure_ascii=False)}",
                                None,
                                None,
                            )
                    except Exception as e:
                        return (f"Agent {member_name}: Error - {str(e)}", None, None)

                    return (f"Agent {member_name}: No Response", None, None)

                tasks.append(run_member_agent)  # type: ignore

            # return_exceptions=True preserves siblings' partial state if one member raises cancel.
            raw_results = await asyncio.gather(*[task() for task in tasks], return_exceptions=True)  # type: ignore
            for raw in raw_results:
                if isinstance(raw, RunCancelledException):
                    raise raw
            results = []
            for raw in raw_results:
                if isinstance(raw, BaseException):
                    member_name_fallback = f"agent_{raw_results.index(raw)}"
                    results.append((f"Agent {member_name_fallback}: Error - {raw!s}", None, None))
                else:
                    results.append(raw)
            # Propagate pauses sequentially after all members complete
            for result_text, paused_agent, paused_run_response in results:
                if paused_agent is not None and paused_run_response is not None:
                    _propagate_member_pause(run_response, paused_agent, paused_run_response)
                yield result_text

        # After all the member runs, switch back to the team logger
        use_team_logger()

    if team.delegate_to_all_members:
        if async_mode:
            delegate_function = adelegate_task_to_members  # type: ignore
        else:
            delegate_function = delegate_task_to_members  # type: ignore

        delegate_func = Function.from_callable(delegate_function, name="delegate_task_to_members")
    else:
        if async_mode:
            delegate_function = adelegate_task_to_member  # type: ignore
        else:
            delegate_function = delegate_task_to_member  # type: ignore

        delegate_func = Function.from_callable(delegate_function, name="delegate_task_to_member")

    if team.respond_directly:
        delegate_func.stop_after_tool_call = True
        delegate_func.show_result = True

    return delegate_func


def add_to_knowledge(team: "Team", query: str, result: str, user_id: Optional[str] = None) -> str:
    """Use this function to add information to the knowledge base for future use.

    Args:
        query (str): The query or topic to add.
        result (str): The actual content or information to store.
        user_id (Optional[str]): The owner to store the document under. None writes to the shared bucket.

    Returns:
        str: A string indicating the status of the addition.
    """
    from agno.utils.callables import get_resolved_knowledge

    knowledge = get_resolved_knowledge(team, None)
    if knowledge is None:
        log_warning("Knowledge is not set, cannot add to knowledge")
        return "Knowledge is not set, cannot add to knowledge"

    insert_method = getattr(knowledge, "insert", None)
    if not callable(insert_method):
        log_warning("Knowledge base does not support adding content")
        return "Knowledge base does not support adding content"

    document_name = query.replace(" ", "_").replace("?", "").replace("!", "").replace(".", "")
    document_content = json.dumps({"query": query, "result": result}, ensure_ascii=False)
    log_info(f"Adding document to Knowledge: {document_name}: {document_content}")
    from agno.knowledge.reader.text_reader import TextReader

    insert_kwargs: Dict[str, Any] = {
        "name": document_name,
        "text_content": document_content,
        "reader": TextReader(),
    }
    insert_kwargs.update(get_user_id_kwarg(insert_method, user_id, required=True))
    insert_method(**insert_kwargs)
    return "Successfully added to knowledge base"


def create_add_to_knowledge_tool(team: "Team", run_context: Optional[RunContext] = None) -> Function:
    """Create a closure that binds the run's owner to the add_to_knowledge tool."""

    @_run_bound
    def add_to_knowledge_base(query: str, result: str) -> str:
        """Use this function to add information to the knowledge base for future use.

        Args:
            query (str): The query or topic to add.
            result (str): The actual content or information to store.

        Returns:
            str: A string indicating the status of the addition.
        """
        try:
            return add_to_knowledge(
                team, query=query, result=result, user_id=run_context.user_id if run_context else team.user_id
            )
        except Exception as e:
            log_warning(f"Adding to knowledge base failed: {str(e)}")
            return f"Error adding to knowledge base: {type(e).__name__}"

    return Function.from_callable(add_to_knowledge_base, name="add_to_knowledge")


def create_knowledge_search_tool(
    team: "Team",
    run_response: Optional[TeamRunOutput] = None,
    run_context: Optional[RunContext] = None,
    knowledge_filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
    enable_agentic_filters: Optional[bool] = False,
    async_mode: bool = False,
) -> Function:
    """Create a unified search_knowledge_base tool for Team.

    Routes all knowledge searches through get_relevant_docs_from_knowledge(),
    which checks knowledge_retriever first and falls back to knowledge.search().
    """

    def _format_results(docs: Optional[List[Union[Dict[str, Any], str]]]) -> str:
        if not docs:
            return "No documents found"
        if team.references_format == "json":
            return json.dumps(docs, indent=2, default=str, ensure_ascii=False)
        else:
            import yaml

            return yaml.dump(docs, default_flow_style=False, allow_unicode=True)

    def _track_references(docs: Optional[List[Union[Dict[str, Any], str]]], query: str, elapsed: float) -> None:
        if run_response is not None and docs:
            references = MessageReferences(
                query=query,
                references=docs,
                time=round(elapsed, 4),
            )
            if run_response.references is None:
                run_response.references = []
            run_response.references.append(references)

    def _resolve_filters(
        agentic_filters: Optional[List[Any]] = None,
    ) -> Optional[Union[Dict[str, Any], List[FilterExpr]]]:
        if agentic_filters:
            filters_dict: Dict[str, Any] = {}
            for filt in agentic_filters:
                if isinstance(filt, dict):
                    filters_dict.update(filt)
                elif hasattr(filt, "key") and hasattr(filt, "value"):
                    filters_dict[filt.key] = filt.value
            return get_agentic_or_user_search_filters(filters_dict, knowledge_filters)
        return knowledge_filters

    if enable_agentic_filters:

        @_run_bound
        def search_knowledge_base_with_filters(query: str, filters: Optional[List[KnowledgeFilter]] = None) -> str:
            """Use this function to search the knowledge base for information about a query.

            Args:
                query: The query to search for.
                filters (optional): The filters to apply to the search. This is a list of KnowledgeFilter objects.

            Returns:
                str: A string containing the response from the knowledge base.
            """
            retrieval_timer = Timer()
            retrieval_timer.start()
            try:
                docs = get_relevant_docs_from_knowledge(
                    team,
                    query=query,
                    filters=_resolve_filters(filters),
                    validate_filters=True,
                    run_context=run_context,
                    run_response=run_response,
                )
            except Exception as e:
                log_warning(f"Knowledge search failed: {str(e)}")
                return f"Error searching knowledge base: {type(e).__name__}"
            _track_references(docs, query, retrieval_timer.elapsed)
            retrieval_timer.stop()
            log_debug(f"Time to get references: {retrieval_timer.elapsed:.4f}s")
            return _format_results(docs)

        @_run_bound
        async def asearch_knowledge_base_with_filters(
            query: str, filters: Optional[List[KnowledgeFilter]] = None
        ) -> str:
            """Use this function to search the knowledge base for information about a query.

            Args:
                query: The query to search for.
                filters (optional): The filters to apply to the search. This is a list of KnowledgeFilter objects.

            Returns:
                str: A string containing the response from the knowledge base.
            """
            retrieval_timer = Timer()
            retrieval_timer.start()
            try:
                docs = await aget_relevant_docs_from_knowledge(
                    team,
                    query=query,
                    filters=_resolve_filters(filters),
                    validate_filters=True,
                    run_context=run_context,
                    run_response=run_response,
                )
            except Exception as e:
                log_warning(f"Knowledge search failed: {str(e)}")
                return f"Error searching knowledge base: {type(e).__name__}"
            _track_references(docs, query, retrieval_timer.elapsed)
            retrieval_timer.stop()
            log_debug(f"Time to get references: {retrieval_timer.elapsed:.4f}s")
            return _format_results(docs)

        if async_mode:
            return Function.from_callable(asearch_knowledge_base_with_filters, name="search_knowledge_base")
        return Function.from_callable(search_knowledge_base_with_filters, name="search_knowledge_base")

    else:

        @_run_bound
        def search_knowledge_base(query: str) -> str:
            """Use this function to search the knowledge base for information about a query.

            Args:
                query: The query to search for.

            Returns:
                str: A string containing the response from the knowledge base.
            """
            retrieval_timer = Timer()
            retrieval_timer.start()
            try:
                docs = get_relevant_docs_from_knowledge(
                    team,
                    query=query,
                    filters=knowledge_filters,
                    run_context=run_context,
                    run_response=run_response,
                )
            except Exception as e:
                log_warning(f"Knowledge search failed: {str(e)}")
                return f"Error searching knowledge base: {type(e).__name__}"
            _track_references(docs, query, retrieval_timer.elapsed)
            retrieval_timer.stop()
            log_debug(f"Time to get references: {retrieval_timer.elapsed:.4f}s")
            return _format_results(docs)

        @_run_bound
        async def asearch_knowledge_base(query: str) -> str:
            """Use this function to search the knowledge base for information about a query.

            Args:
                query: The query to search for.

            Returns:
                str: A string containing the response from the knowledge base.
            """
            retrieval_timer = Timer()
            retrieval_timer.start()
            try:
                docs = await aget_relevant_docs_from_knowledge(
                    team,
                    query=query,
                    filters=knowledge_filters,
                    run_context=run_context,
                    run_response=run_response,
                )
            except Exception as e:
                log_warning(f"Knowledge search failed: {str(e)}")
                return f"Error searching knowledge base: {type(e).__name__}"
            _track_references(docs, query, retrieval_timer.elapsed)
            retrieval_timer.stop()
            log_debug(f"Time to get references: {retrieval_timer.elapsed:.4f}s")
            return _format_results(docs)

        if async_mode:
            return Function.from_callable(asearch_knowledge_base, name="search_knowledge_base")
        return Function.from_callable(search_knowledge_base, name="search_knowledge_base")


def get_relevant_docs_from_knowledge(
    team: "Team",
    query: str,
    num_documents: Optional[int] = None,
    filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
    validate_filters: bool = False,
    run_context: Optional[RunContext] = None,
    run_response: Optional[TeamRunOutput] = None,
    **kwargs,
) -> Optional[List[Union[Dict[str, Any], str]]]:
    """Return a list of references from the knowledge base"""
    from agno.knowledge.document import Document
    from agno.utils.callables import get_resolved_knowledge

    knowledge = get_resolved_knowledge(team, run_context)

    # Extract dependencies from run_context if available
    dependencies = run_context.dependencies if run_context else None

    if num_documents is None and knowledge is not None:
        num_documents = getattr(knowledge, "max_results", None)

    # Validate the filters against known valid filter keys
    if knowledge is not None and filters is not None and validate_filters:
        validate_filters_method = getattr(knowledge, "validate_filters", None)
        if callable(validate_filters_method):
            valid_filters, invalid_keys = validate_filters_method(filters)

            # Warn about invalid filter keys
            if invalid_keys:
                log_warning(f"Invalid filter keys provided: {invalid_keys}. These filters will be ignored.")

                # Only use valid filters
                filters = valid_filters
                if not filters:
                    log_warning("No valid filters remain after validation. Search will proceed without filters.")

            if invalid_keys == [] and valid_filters == {}:
                log_debug("No valid filters provided. Search will proceed without filters.")
                filters = None

    if team.knowledge_retriever is not None and callable(team.knowledge_retriever):
        from inspect import signature

        try:
            sig = signature(team.knowledge_retriever)
            knowledge_retriever_kwargs: Dict[str, Any] = {}
            if "team" in sig.parameters:
                knowledge_retriever_kwargs = {"team": team}
            if "filters" in sig.parameters:
                knowledge_retriever_kwargs["filters"] = filters
            if "run_context" in sig.parameters:
                knowledge_retriever_kwargs["run_context"] = run_context
            elif "dependencies" in sig.parameters:
                # Backward compatibility: support dependencies parameter
                knowledge_retriever_kwargs["dependencies"] = dependencies
            knowledge_retriever_kwargs.update({"query": query, "num_documents": num_documents, **kwargs})
            # After the **kwargs merge so caller kwargs cannot override the run's owner
            knowledge_retriever_kwargs.update(
                get_user_id_kwarg(
                    team.knowledge_retriever,
                    run_context.user_id if run_context else team.user_id,
                )
            )
            return team.knowledge_retriever(**knowledge_retriever_kwargs)
        except Exception as e:
            log_warning(f"Knowledge retriever failed: {str(e)}")
            raise e
    # Use knowledge protocol's retrieve method
    try:
        if knowledge is None:
            return None

        # Use protocol retrieve() method if available
        retrieve_fn = getattr(knowledge, "retrieve", None)
        if not callable(retrieve_fn):
            log_debug("Knowledge does not implement retrieve()")
            return None

        if num_documents is None:
            num_documents = getattr(knowledge, "max_results", 10)

        log_debug(f"Retrieving from knowledge base with filters: {filters}")
        retrieve_kwargs: Dict[str, Any] = {
            "query": query,
            "max_results": num_documents,
            "filters": filters,
        }
        retrieve_kwargs.update(get_user_id_kwarg(retrieve_fn, run_context.user_id if run_context else team.user_id))
        # Bills an LLM call a query transformer makes to this run.
        retrieve_kwargs.update(get_run_response_kwarg(retrieve_fn, run_response))
        relevant_docs: List[Document] = retrieve_fn(**retrieve_kwargs)

        if not relevant_docs or len(relevant_docs) == 0:
            log_debug("No relevant documents found for query")
            return None

        return [doc.to_dict() for doc in relevant_docs]
    except Exception as e:
        log_warning(f"Error retrieving from knowledge base: {str(e)}")
        raise e


async def aget_relevant_docs_from_knowledge(
    team: "Team",
    query: str,
    num_documents: Optional[int] = None,
    filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
    validate_filters: bool = False,
    run_context: Optional[RunContext] = None,
    run_response: Optional[TeamRunOutput] = None,
    **kwargs,
) -> Optional[List[Union[Dict[str, Any], str]]]:
    """Get relevant documents from knowledge base asynchronously."""
    from agno.knowledge.document import Document
    from agno.utils.callables import get_resolved_knowledge

    knowledge = get_resolved_knowledge(team, run_context)

    # Extract dependencies from run_context if available
    dependencies = run_context.dependencies if run_context else None

    if num_documents is None and knowledge is not None:
        num_documents = getattr(knowledge, "max_results", None)

    # Validate the filters against known valid filter keys
    if knowledge is not None and filters is not None and validate_filters:
        avalidate_filters_method = getattr(knowledge, "avalidate_filters", None)
        if callable(avalidate_filters_method):
            valid_filters, invalid_keys = await avalidate_filters_method(filters)

            # Warn about invalid filter keys
            if invalid_keys:
                log_warning(f"Invalid filter keys provided: {invalid_keys}. These filters will be ignored.")

                # Only use valid filters
                filters = valid_filters
                if not filters:
                    log_warning("No valid filters remain after validation. Search will proceed without filters.")

            if invalid_keys == [] and valid_filters == {}:
                log_debug("No valid filters provided. Search will proceed without filters.")
                filters = None

    if team.knowledge_retriever is not None and callable(team.knowledge_retriever):
        from inspect import isawaitable, signature

        try:
            sig = signature(team.knowledge_retriever)
            knowledge_retriever_kwargs: Dict[str, Any] = {}
            if "team" in sig.parameters:
                knowledge_retriever_kwargs = {"team": team}
            if "filters" in sig.parameters:
                knowledge_retriever_kwargs["filters"] = filters
            if "run_context" in sig.parameters:
                knowledge_retriever_kwargs["run_context"] = run_context
            elif "dependencies" in sig.parameters:
                # Backward compatibility: support dependencies parameter
                knowledge_retriever_kwargs["dependencies"] = dependencies
            knowledge_retriever_kwargs.update({"query": query, "num_documents": num_documents, **kwargs})
            # After the **kwargs merge so caller kwargs cannot override the run's owner
            knowledge_retriever_kwargs.update(
                get_user_id_kwarg(
                    team.knowledge_retriever,
                    run_context.user_id if run_context else team.user_id,
                )
            )

            result = team.knowledge_retriever(**knowledge_retriever_kwargs)

            if isawaitable(result):
                result = await result

            return result
        except Exception as e:
            log_warning(f"Knowledge retriever failed: {str(e)}")
            raise e

    # Use knowledge protocol's retrieve method
    try:
        if knowledge is None:
            return None

        # Use protocol aretrieve() or retrieve() method if available
        aretrieve_fn = getattr(knowledge, "aretrieve", None)
        retrieve_fn = getattr(knowledge, "retrieve", None)

        if not callable(aretrieve_fn) and not callable(retrieve_fn):
            log_debug("Knowledge does not implement retrieve()")
            return None

        if num_documents is None:
            num_documents = getattr(knowledge, "max_results", 10)

        log_debug(f"Retrieving from knowledge base with filters: {filters}")

        scope_user_id = run_context.user_id if run_context else team.user_id
        retrieve_kwargs: Dict[str, Any] = {
            "query": query,
            "max_results": num_documents,
            "filters": filters,
        }

        # Bills an LLM call a query transformer makes to this run.
        if callable(aretrieve_fn):
            retrieve_kwargs.update(get_user_id_kwarg(aretrieve_fn, scope_user_id))
            retrieve_kwargs.update(get_run_response_kwarg(aretrieve_fn, run_response))
            relevant_docs: List[Document] = await aretrieve_fn(**retrieve_kwargs)
        elif callable(retrieve_fn):
            retrieve_kwargs.update(get_user_id_kwarg(retrieve_fn, scope_user_id))
            retrieve_kwargs.update(get_run_response_kwarg(retrieve_fn, run_response))
            relevant_docs = retrieve_fn(**retrieve_kwargs)
        else:
            return None

        if not relevant_docs or len(relevant_docs) == 0:
            log_debug("No relevant documents found for query")
            return None

        return [doc.to_dict() for doc in relevant_docs]
    except Exception as e:
        log_warning(f"Error retrieving from knowledge base: {str(e)}")
        raise e
