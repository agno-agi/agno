"""System and user message construction helpers for Agent."""

from __future__ import annotations

import re
import string
from collections import ChainMap, Counter
from functools import partial
from typing import (
    TYPE_CHECKING,
    Any,
    Dict,
    List,
    Optional,
    Sequence,
    Set,
    Tuple,
    Type,
    Union,
    cast,
)

from pydantic import BaseModel

if TYPE_CHECKING:
    from agno.agent.agent import Agent

from agno.agent._init import chat_model
from agno.agent._utils import convert_dependencies_to_string, convert_documents_to_string
from agno.compaction import _conversation
from agno.compaction.types import CompactionResult, CompactionStatus
from agno.filters import FilterExpr
from agno.media import Audio, File, Image, Video
from agno.metrics import RunMetrics
from agno.models.message import Message, MessageReferences
from agno.models.response import ModelResponse
from agno.run import RunContext
from agno.run._context import ContextResolution, continued_input_index, input_index
from agno.run.agent import RunOutput
from agno.run.messages import RunMessages
from agno.session import AgentSession, TeamSession
from agno.session._utils import continue_history_session, resolve_run_index
from agno.tools.function import Function
from agno.utils.agent import (
    aexecute_instructions,
    aexecute_system_message,
    execute_instructions,
    execute_system_message,
)
from agno.utils.common import is_typed_dict
from agno.utils.knowledge import get_run_response_kwarg, get_user_id_kwarg
from agno.utils.log import log_debug, log_warning
from agno.utils.message import (
    copy_history_message,
    filter_tool_calls,
    get_text_from_message,
    message_from_dict,
    render_instructions,
)
from agno.utils.prompts import get_json_output_prompt, get_response_model_format_prompt
from agno.utils.timer import Timer


def _own_message_ids(
    agent: "Agent", session: Union[AgentSession, TeamSession], messages: Optional[List[Message]] = None
) -> Optional[Set[str]]:
    """The ids of the messages in this agent's conversation, or None when the session holds no other.

    A Team and its members run in one session, and compaction records are stored by session. Each
    reads only the records anchored on its own messages, so a member never replays the leader's
    fold or the other way round. A standalone agent's session holds one conversation, so nothing is
    filtered. ``messages`` adds a live message list, for a fold anchored inside the current run.
    """
    if agent.team_id is None:
        return None
    if isinstance(session, TeamSession):
        return _conversation.message_ids_of(
            lambda: session.get_messages(member_ids=[agent.id] if agent.id else None), messages
        )
    return _conversation.message_ids_of(lambda: session.get_messages(agent_id=agent.id), messages)


def _stored_member_message_ids(agent: "Agent", session: AgentSession) -> Optional[Set[str]]:
    """The ids of the messages a team member has stored in this session.

    A member's runs are stored in its team's session, which a member's own run does not load: the
    session a member runs with holds no runs. So the team's session is read from the database.
    """
    from agno.agent import _storage
    from agno.db.base import SessionType

    def read() -> List[Message]:
        stored = _storage.read_session(
            agent, session_id=session.session_id, session_type=SessionType.TEAM, user_id=session.user_id
        )
        return stored.get_messages(member_ids=[agent.id]) if isinstance(stored, TeamSession) and agent.id else []

    return _conversation.message_ids_of(read)


def search_tools(agent: "Agent", session: AgentSession, run_response: RunOutput) -> List[Any]:
    """The tool that searches what this conversation compacted away, when there is one to offer.

    A standalone agent is offered it once the session has a fold. A team member shares its session
    with the leader, so its tool reads only the member's own folds: those anchored on the messages
    it has stored, read when the model searches, and those this run makes. It is offered from the
    start, because finding out whether the member has a fold would cost a session read every run.
    """
    compaction = _conversation.compaction_of(agent)
    if compaction is None:
        return []
    if agent.team_id is None:
        return compaction.tools_for(session.session_id, agent.db) or []
    return (
        compaction.tools_for(
            session.session_id,
            _conversation.records_db(agent),
            # Read only for a fold that names no owner
            message_ids=partial(_stored_member_message_ids, agent, session),
            run_id=run_response.run_id,
            offer_before_first_fold=True,
            owner_id=agent.id,
        )
        or []
    )


def _skip_role(agent: "Agent") -> Optional[str]:
    """The system role, when it is not a conversation role: history never replays it."""
    return agent.system_message_role if agent.system_message_role not in ["user", "assistant", "tool"] else None


def _fetch(agent: "Agent", session: AgentSession, skip_role: Optional[str]) -> _conversation.Fetch:
    """Reads the agent's stored messages, the way a run without compaction reads its history."""

    def fetch(last_n_runs: Optional[int], limit: Optional[int]) -> List[Message]:
        return session.get_messages(
            last_n_runs=last_n_runs,
            limit=limit,
            skip_roles=_conversation.history_skip_roles(skip_role),
            agent_id=agent.id if agent.team_id is not None else None,
        )

    return fetch


def _history_for_run(
    agent: "Agent", session: AgentSession, run_response: Optional[RunOutput], skip_role: Optional[str]
) -> Tuple[List[Message], Any, Optional[Counter[str]]]:
    """The history a run of the agent works from, the fold in force for it, and the replay window.

    See :func:`agno.compaction._conversation.history_for_run` for what each of the three is.
    """
    session = continue_history_session(session, run_response)
    return _conversation.history_for_run(
        agent,
        session,
        run_response,
        _fetch(agent, session, skip_role),
        own_message_ids=partial(_own_message_ids, agent, session),
    )


def _history_for_compaction(agent: "Agent", session: AgentSession) -> List[Message]:
    """The history a manual compaction folds.

    Deliberately not limited by ``num_history_runs`` or ``num_history_messages``: those govern how
    much history a RUN replays, and applying them here would let them silently cap what compaction
    can ever see - the same starvation the automatic path guards against.
    """
    return _fetch(agent, session, _skip_role(agent))(None, None)


def _not_enabled() -> CompactionResult:
    return CompactionResult(status=CompactionStatus.NOT_ENABLED, message="Compaction is not enabled on this agent.")


def compact_now(agent: "Agent", session: AgentSession, history: List[Message]) -> CompactionResult:
    """Fold ``history`` now, without waiting for the size trigger. A decline is reported, not raised."""
    if _conversation.compaction_of(agent) is None:
        return _not_enabled()
    return _conversation.compact_history(
        agent,
        session,
        history,
        fetch=_fetch(agent, session, _skip_role(agent)),
        own_message_ids=partial(_own_message_ids, agent, session),
    )


async def acompact_now(agent: "Agent", session: AgentSession, history: List[Message]) -> CompactionResult:
    """Async variant of :func:`compact_now`."""
    if _conversation.compaction_of(agent) is None:
        return _not_enabled()
    return await _conversation.acompact_history(
        agent,
        session,
        history,
        fetch=_fetch(agent, session, _skip_role(agent)),
        own_message_ids=partial(_own_message_ids, agent, session),
    )


def _add_to_session_and_latest_run(agent: "Agent", session: AgentSession, metrics: RunMetrics) -> Optional[RunOutput]:
    """Add a manual compaction's usage to the agent's latest finished run, returned for saving, and to the
    session's metrics."""
    from agno.agent._session import update_session_metrics

    latest_run = _conversation.add_usage_to_latest_run(session, metrics, is_own_run=lambda run: True)
    update_session_metrics(agent, session=session)
    return cast(Optional[RunOutput], latest_run)


def compact_session(
    agent: "Agent", session_id: Optional[str] = None, user_id: Optional[str] = None
) -> CompactionResult:
    from agno.agent import _session

    # compaction=True becomes a Compaction when the agent is initialized, which a run does and this must too
    agent.initialize_agent()
    session = _session.get_session(agent, session_id=session_id, user_id=user_id)
    if session is None or not isinstance(session, AgentSession):
        return CompactionResult(status=CompactionStatus.NO_HISTORY, message="No such session.")
    result = compact_now(agent, session, _history_for_compaction(agent, session))
    if result.metrics is not None:
        # Read the session again: a run may have finished while the summarizer ran
        session = cast(
            AgentSession, _session.get_session(agent, session_id=session.session_id, user_id=user_id) or session
        )
        latest_run = _add_to_session_and_latest_run(agent, session, result.metrics)
        try:
            _session.save_session(agent, session)
            if latest_run is not None:
                _session.save_run(
                    agent,
                    run=latest_run,
                    session_id=session.session_id,
                    user_id=session.user_id,
                    run_index=resolve_run_index(session, latest_run),
                )
        except Exception as e:  # noqa: BLE001 - the fold is already stored; only the totals are lost
            log_warning(f"Could not add the compaction's usage to the session metrics: {e}")
    return result


async def acompact_session(
    agent: "Agent", session_id: Optional[str] = None, user_id: Optional[str] = None
) -> CompactionResult:
    from agno.agent import _session

    # compaction=True becomes a Compaction when the agent is initialized, which a run does and this must too
    agent.initialize_agent()
    session = await _session.aget_session(agent, session_id=session_id, user_id=user_id)
    if session is None or not isinstance(session, AgentSession):
        return CompactionResult(status=CompactionStatus.NO_HISTORY, message="No such session.")
    result = await acompact_now(agent, session, _history_for_compaction(agent, session))
    if result.metrics is not None:
        # Read the session again: a run may have finished while the summarizer ran
        session = cast(
            AgentSession, await _session.aget_session(agent, session_id=session.session_id, user_id=user_id) or session
        )
        latest_run = _add_to_session_and_latest_run(agent, session, result.metrics)
        try:
            await _session.asave_session(agent, session)
            if latest_run is not None:
                await _session.asave_run(
                    agent,
                    run=latest_run,
                    session_id=session.session_id,
                    user_id=session.user_id,
                    run_index=resolve_run_index(session, latest_run),
                )
        except Exception as e:  # noqa: BLE001 - the fold is already stored; only the totals are lost
            log_warning(f"Could not add the compaction's usage to the session metrics: {e}")
    return result


def _recompact_after_overflow(
    agent: "Agent",
    session: AgentSession,
    run_messages: Any,
    run_response: Optional[RunOutput] = None,
    tools: Optional[List[Any]] = None,
) -> bool:
    """Fold the agent's live messages after the provider rejected a request as too long. True if it shrank."""
    return _conversation.recompact_after_overflow(
        agent, session, run_messages, run_response, tools, own_message_ids=partial(_own_message_ids, agent, session)
    )


async def _arecompact_after_overflow(
    agent: "Agent",
    session: AgentSession,
    run_messages: Any,
    run_response: Optional[RunOutput] = None,
    tools: Optional[List[Any]] = None,
) -> bool:
    """Async variant of :func:`_recompact_after_overflow`."""
    return await _conversation.arecompact_after_overflow(
        agent, session, run_messages, run_response, tools, own_message_ids=partial(_own_message_ids, agent, session)
    )


def _get_resolved_knowledge(agent: "Agent", run_context: Optional[RunContext] = None) -> Any:
    """Get the resolved knowledge, preferring run_context over agent.knowledge."""
    from agno.utils.callables import get_resolved_knowledge

    return get_resolved_knowledge(agent, run_context)


# ---------------------------------------------------------------------------
# Message formatting
# ---------------------------------------------------------------------------


def format_message_with_state_variables(
    agent: Agent,
    message: Any,
    run_context: Optional[RunContext] = None,
) -> Any:
    """Format a message with the session state variables from run_context."""
    if not isinstance(message, str):
        return message

    # A message without "{" cannot contain a {var} placeholder, and without "$"
    # Template.safe_substitute is an identity transform - skip the regex and
    # template machinery entirely for the common plain-text case.
    if "{" not in message and "$" not in message:
        return message

    # Extract values from run_context
    session_state = run_context.session_state if run_context else None
    dependencies = run_context.dependencies if run_context else None
    metadata = run_context.metadata if run_context else None
    user_id = run_context.user_id if run_context else None

    # Should already be resolved and passed from run() method
    format_variables = ChainMap(
        session_state if session_state is not None else {},
        dependencies or {},
        metadata or {},
        {"user_id": user_id} if user_id is not None else {},
    )

    converted_msg = message
    for var_name in format_variables.keys():
        # Only convert standalone {var_name} patterns, not nested ones
        pattern = r"\{" + re.escape(var_name) + r"\}"
        replacement = "${" + var_name + "}"
        converted_msg = re.sub(pattern, replacement, converted_msg)

    # Use Template to safely substitute variables
    template = string.Template(converted_msg)
    try:
        result = template.safe_substitute(format_variables)
        return result
    except Exception as e:
        log_warning(f"Template substitution failed: {str(e)}")
        return message


# ---------------------------------------------------------------------------
# System message
# ---------------------------------------------------------------------------


def _learning_message_text(input: Any) -> Optional[str]:
    """Flatten the run input to text for message-scoped learning recall.

    Textual parts only: multimodal content parts contribute their "text"
    values, and non-text parts are skipped rather than leaking Python reprs
    into the recall terms.
    """
    if input is None:
        return None
    if isinstance(input, str):
        return input or None
    if isinstance(input, Message):
        return _learning_message_text(input.content)
    if isinstance(input, list):
        parts = [_learning_message_text(item) for item in input]
        return "\n".join(part for part in parts if part) or None
    if isinstance(input, dict):
        # A multimodal content part or a payload dict: keep its string values.
        parts = [value for value in input.values() if isinstance(value, str)]
        return "\n".join(part for part in parts if part) or None
    if isinstance(input, BaseModel):
        try:
            return _learning_message_text(input.model_dump())
        except Exception:
            return None
    return str(input)


def get_system_message(
    agent: Agent,
    session: AgentSession,
    run_context: Optional[RunContext] = None,
    tools: Optional[List[Union[Function, dict]]] = None,
    add_session_state_to_context: Optional[bool] = None,
    input: Optional[Any] = None,
) -> Optional[Message]:
    """Return the system message for the Agent.

    1. If the system_message is provided, use that.
    2. If build_context is False, return None.
    3. Build and return the default system message for the Agent.
    """

    # Extract values from run_context
    from agno.agent._init import set_memory_manager

    session_state = run_context.session_state if run_context else None
    user_id = run_context.user_id if run_context else None

    # Get output_schema from run_context
    output_schema = run_context.output_schema if run_context else None

    # 1. If the system_message is provided, use that.
    if agent.system_message is not None:
        if isinstance(agent.system_message, Message):
            return agent.system_message

        sys_message_content: str = ""
        if isinstance(agent.system_message, str):
            sys_message_content = agent.system_message
        elif callable(agent.system_message):
            sys_message_content = execute_system_message(
                agent=agent, system_message=agent.system_message, session_state=session_state, run_context=run_context
            )
            if not isinstance(sys_message_content, str):
                raise Exception("system_message must return a string")

        if agent.resolve_in_context:
            sys_message_content = format_message_with_state_variables(
                agent,
                sys_message_content,
                run_context=run_context,
            )

        # type: ignore
        return Message(role=agent.system_message_role, content=sys_message_content)

    # 2. If build_context is False, return None.
    if not agent.build_context:
        return None

    if agent.model is None:
        raise Exception("model not set")

    # 3. Build and return the default system message for the Agent.
    # 3.1 Build the list of instructions for the system message
    instructions: List[str] = []
    if agent.instructions is not None:
        _instructions = agent.instructions
        if callable(agent.instructions):
            _instructions = execute_instructions(
                agent=agent, instructions=agent.instructions, session_state=session_state, run_context=run_context
            )

        if isinstance(_instructions, str):
            instructions.append(_instructions)
        elif isinstance(_instructions, list):
            instructions.extend(_instructions)

    # 3.1.1 Add instructions from the Model
    _model_instructions = chat_model(agent).get_instructions_for_model(tools)
    if _model_instructions is not None:
        instructions.extend(_model_instructions)

    # 3.2 Build a list of additional information for the system message
    additional_information: List[str] = []
    # 3.2.1 Add instructions for using markdown
    if agent.markdown and output_schema is None:
        additional_information.append("Use markdown to format your answers.")
    # 3.2.2 Add the current datetime
    if agent.add_datetime_to_context:
        from datetime import datetime

        tz = None

        if agent.timezone_identifier:
            try:
                from zoneinfo import ZoneInfo

                tz = ZoneInfo(agent.timezone_identifier)
            except Exception as e:
                log_warning(f"Invalid timezone identifier: {str(e)}")

        time = datetime.now(tz) if tz else datetime.now()

        if agent.datetime_format:
            formatted_time = time.strftime(agent.datetime_format)
        else:
            formatted_time = str(time)

        additional_information.append(f"The current time is {formatted_time}.")

    # 3.2.3 Add the current location
    if agent.add_location_to_context:
        from agno.utils.location import get_location

        location = get_location()
        if location:
            location_str = ", ".join(
                filter(
                    None,
                    [
                        location.get("city"),
                        location.get("region"),
                        location.get("country"),
                    ],
                )
            )
            if location_str:
                additional_information.append(f"Your approximate location is: {location_str}.")

    # 3.2.4 Add agent name if provided
    if agent.name is not None and agent.add_name_to_context:
        additional_information.append(f"Your name is: {agent.name}.")
    # Tell the model what a result envelope is and how to read the rest
    if agent._result_store is not None:
        from agno.offload.tools import OFFLOAD_INSTRUCTION

        additional_information.append(OFFLOAD_INSTRUCTION)

    # 3.3 Build the default system message for the Agent.
    system_message_content: str = ""
    # 3.3.1 First add the Agent description if provided
    if agent.description is not None:
        system_message_content += f"{agent.description}\n"
    # 3.3.2 Then add the Agent role if provided
    if agent.role is not None:
        system_message_content += f"\n<your_role>\n{agent.role}\n</your_role>\n\n"
    # 3.3.3 Then add instructions for the Agent
    if len(instructions) > 0:
        rendered = render_instructions(instructions)
        if agent.use_instruction_tags:
            system_message_content += f"<instructions>\n{rendered}\n</instructions>\n\n"
        else:
            system_message_content += rendered + "\n\n"
    # 3.3.4 Add additional information
    if len(additional_information) > 0:
        system_message_content += "<additional_information>"
        for _ai in additional_information:
            system_message_content += f"\n- {_ai}"
        system_message_content += "\n</additional_information>\n\n"
    # 3.3.5 Then add instructions for the tools
    if agent._tool_instructions is not None:
        for _ti in agent._tool_instructions:
            system_message_content += f"{_ti}\n"

    # Format the system message with the session state variables
    if agent.resolve_in_context:
        system_message_content = format_message_with_state_variables(
            agent,
            system_message_content,
            run_context=run_context,
        )

    # 3.3.7 Then add the expected output
    if agent.expected_output is not None:
        system_message_content += f"<expected_output>\n{agent.expected_output.strip()}\n</expected_output>\n\n"
    # 3.3.8 Then add additional context
    if agent.additional_context is not None:
        system_message_content += f"{agent.additional_context}\n"
    # 3.3.8.1 Then add skills to the system prompt
    if agent.skills is not None:
        skills_snippet = agent.skills.get_system_prompt_snippet()
        if skills_snippet:
            system_message_content += f"\n{skills_snippet}\n"
    # 3.3.9 Then add memories to the system prompt
    if agent.add_memories_to_context:
        _memory_manager_not_set = False
        if not user_id:
            user_id = "default"
        if agent.memory_manager is None:
            set_memory_manager(agent)
            _memory_manager_not_set = True

        user_memories = agent.memory_manager.get_user_memories(user_id=user_id)  # type: ignore

        if user_memories and len(user_memories) > 0:
            system_message_content += "You have access to user info and preferences from previous interactions that you can use to personalize your response:\n\n"
            system_message_content += "<memories_from_previous_interactions>"
            for _memory in user_memories:  # type: ignore
                system_message_content += f"\n- {_memory.memory}"
            system_message_content += "\n</memories_from_previous_interactions>\n\n"
            system_message_content += (
                "Note: this information is from previous interactions and may be updated in this conversation. "
                "You should always prefer information from this conversation over the past memories.\n"
            )
        else:
            system_message_content += (
                "You have the capability to retain memories from previous interactions with the user, "
                "but have not had any interactions with the user yet.\n"
            )
        if _memory_manager_not_set:
            agent.memory_manager = None

        if agent.enable_agentic_memory:
            system_message_content += (
                "\n<updating_user_memories>\n"
                "- You have access to the `update_user_memory` tool that you can use to add new memories, update existing memories, delete memories, or clear all memories.\n"
                "- If the user's message includes information that should be captured as a memory, use the `update_user_memory` tool to update your memory database.\n"
                "- Memories should include details that could personalize ongoing interactions with the user.\n"
                "- Use this tool to add new memories or update existing memories that you identify in the conversation.\n"
                "- Use this tool if the user asks to update their memory, delete a memory, or clear all memories.\n"
                "- If you use the `update_user_memory` tool, remember to pass on the response to the user.\n"
                "</updating_user_memories>\n\n"
            )

    # 3.3.10 Then add a summary of the interaction to the system prompt
    if agent.add_session_summary_to_context and session.summary is not None:
        system_message_content += "Here is a brief summary of your previous interactions:\n\n"
        system_message_content += "<summary_of_previous_interactions>\n"
        system_message_content += session.summary.summary
        system_message_content += "\n</summary_of_previous_interactions>\n\n"
        system_message_content += (
            "Note: this information is from previous interactions and may be outdated. "
            "You should ALWAYS prefer information from this conversation over the past summary.\n\n"
        )

    # 3.3.12 then add learnings to the system prompt: guidance (how to use the
    # tools) plus data (what was recalled), concatenated here so the automatic
    # door renders exactly what the manual door's instructions() + build_context()
    # would.
    if agent._learning is not None and agent.add_learnings_to_context:
        learning_guidance = agent._learning._framework_instructions()
        learning_context = agent._learning.build_context(
            user_id=user_id,
            session_id=session.session_id if session else None,
            agent_id=agent.id,
            message=_learning_message_text(input),
            run_context=run_context,
            metadata=run_context.metadata if run_context else None,
            dependencies=run_context.dependencies if run_context else None,
            session_state=session_state,
        )
        learning_block = "\n".join(part for part in (learning_guidance, learning_context) if part)
        if learning_block:
            system_message_content += learning_block + "\n"

    # 3.3.13 then add search_knowledge instructions to the system prompt
    _resolved_knowledge = _get_resolved_knowledge(agent, run_context)
    if _resolved_knowledge is not None and agent.search_knowledge and agent.add_search_knowledge_instructions:
        build_context_fn = getattr(_resolved_knowledge, "build_context", None)
        if callable(build_context_fn):
            # The filter keys rendered here come from stored content, so scope them like retrieval
            build_context_kwargs: Dict[str, Any] = {"enable_agentic_filters": agent.enable_agentic_knowledge_filters}
            build_context_kwargs.update(
                get_user_id_kwarg(build_context_fn, run_context.user_id if run_context else agent.user_id)
            )
            knowledge_context = build_context_fn(**build_context_kwargs)
            if knowledge_context is not None:
                system_message_content += knowledge_context + "\n"

    # 3.3.14 Add the system message from the Model
    system_message_from_model = chat_model(agent).get_system_message_for_model(tools)
    if system_message_from_model is not None:
        system_message_content += system_message_from_model

    # 3.3.15 Add the JSON output prompt if output_schema is provided and the model does not support native structured outputs or JSON schema outputs
    # or if use_json_mode is True
    if (
        output_schema is not None
        and agent.parser_model is None
        and not (
            (chat_model(agent).supports_native_structured_outputs or chat_model(agent).supports_json_schema_outputs)
            and (not agent.use_json_mode or agent.structured_outputs is True)
        )
    ):
        system_message_content += f"{get_json_output_prompt(output_schema)}"  # type: ignore

    # 3.3.16 Add the response model format prompt if output_schema is provided (Pydantic only)
    if output_schema is not None and agent.parser_model is not None and not isinstance(output_schema, dict):
        system_message_content += f"{get_response_model_format_prompt(output_schema)}"

    # 3.3.17 Add the session state to the system message
    if add_session_state_to_context and session_state is not None:
        system_message_content += f"\n<session_state>\n{session_state}\n</session_state>\n\n"

    # Return the system message
    return (
        Message(role=agent.system_message_role, content=system_message_content.strip())  # type: ignore
        if system_message_content
        else None
    )


async def aget_system_message(
    agent: Agent,
    session: AgentSession,
    run_context: Optional[RunContext] = None,
    tools: Optional[List[Union[Function, dict]]] = None,
    add_session_state_to_context: Optional[bool] = None,
    input: Optional[Any] = None,
) -> Optional[Message]:
    """Return the system message for the Agent.

    1. If the system_message is provided, use that.
    2. If build_context is False, return None.
    3. Build and return the default system message for the Agent.
    """

    # Extract values from run_context
    from agno.agent._init import has_async_db, set_memory_manager

    session_state = run_context.session_state if run_context else None
    user_id = run_context.user_id if run_context else None

    # Get output_schema from run_context
    output_schema = run_context.output_schema if run_context else None

    # 1. If the system_message is provided, use that.
    if agent.system_message is not None:
        if isinstance(agent.system_message, Message):
            return agent.system_message

        sys_message_content: str = ""
        if isinstance(agent.system_message, str):
            sys_message_content = agent.system_message
        elif callable(agent.system_message):
            sys_message_content = await aexecute_system_message(
                agent=agent, system_message=agent.system_message, session_state=session_state, run_context=run_context
            )
            if not isinstance(sys_message_content, str):
                raise Exception("system_message must return a string")

        # Format the system message with the session state variables
        if agent.resolve_in_context:
            sys_message_content = format_message_with_state_variables(
                agent,
                sys_message_content,
                run_context=run_context,
            )

        # type: ignore
        return Message(role=agent.system_message_role, content=sys_message_content)

    # 2. If build_context is False, return None.
    if not agent.build_context:
        return None

    if agent.model is None:
        raise Exception("model not set")

    # 3. Build and return the default system message for the Agent.
    # 3.1 Build the list of instructions for the system message
    instructions: List[str] = []
    if agent.instructions is not None:
        _instructions = agent.instructions
        if callable(agent.instructions):
            _instructions = await aexecute_instructions(
                agent=agent, instructions=agent.instructions, session_state=session_state, run_context=run_context
            )

        if isinstance(_instructions, str):
            instructions.append(_instructions)
        elif isinstance(_instructions, list):
            instructions.extend(_instructions)

    # 3.1.1 Add instructions from the Model
    _model_instructions = chat_model(agent).get_instructions_for_model(tools)
    if _model_instructions is not None:
        instructions.extend(_model_instructions)

    # 3.2 Build a list of additional information for the system message
    additional_information: List[str] = []
    # 3.2.1 Add instructions for using markdown
    if agent.markdown and output_schema is None:
        additional_information.append("Use markdown to format your answers.")
    # 3.2.2 Add the current datetime
    if agent.add_datetime_to_context:
        from datetime import datetime

        tz = None

        if agent.timezone_identifier:
            try:
                from zoneinfo import ZoneInfo

                tz = ZoneInfo(agent.timezone_identifier)
            except Exception as e:
                log_warning(f"Invalid timezone identifier: {str(e)}")

        time = datetime.now(tz) if tz else datetime.now()

        if agent.datetime_format:
            formatted_time = time.strftime(agent.datetime_format)
        else:
            formatted_time = str(time)

        additional_information.append(f"The current time is {formatted_time}.")

    # 3.2.3 Add the current location
    if agent.add_location_to_context:
        from agno.utils.location import get_location

        location = get_location()
        if location:
            location_str = ", ".join(
                filter(
                    None,
                    [
                        location.get("city"),
                        location.get("region"),
                        location.get("country"),
                    ],
                )
            )
            if location_str:
                additional_information.append(f"Your approximate location is: {location_str}.")

    # 3.2.4 Add agent name if provided
    if agent.name is not None and agent.add_name_to_context:
        additional_information.append(f"Your name is: {agent.name}.")
    # Tell the model what a result envelope is and how to read the rest
    if agent._result_store is not None:
        from agno.offload.tools import OFFLOAD_INSTRUCTION

        additional_information.append(OFFLOAD_INSTRUCTION)

    # 3.3 Build the default system message for the Agent.
    system_message_content: str = ""
    # 3.3.1 First add the Agent description if provided
    if agent.description is not None:
        system_message_content += f"{agent.description}\n"
    # 3.3.2 Then add the Agent role if provided
    if agent.role is not None:
        system_message_content += f"\n<your_role>\n{agent.role}\n</your_role>\n\n"
    # 3.3.3 Then add instructions for the Agent
    if len(instructions) > 0:
        rendered = render_instructions(instructions)
        if agent.use_instruction_tags:
            system_message_content += f"<instructions>\n{rendered}\n</instructions>\n\n"
        else:
            system_message_content += rendered + "\n\n"
    # 3.3.4 Add additional information
    if len(additional_information) > 0:
        system_message_content += "<additional_information>"
        for _ai in additional_information:
            system_message_content += f"\n- {_ai}"
        system_message_content += "\n</additional_information>\n\n"
    # 3.3.5 Then add instructions for the tools
    if agent._tool_instructions is not None:
        for _ti in agent._tool_instructions:
            system_message_content += f"{_ti}\n"

    # Format the system message with the session state variables
    if agent.resolve_in_context:
        system_message_content = format_message_with_state_variables(
            agent,
            system_message_content,
            run_context=run_context,
        )

    # 3.3.7 Then add the expected output
    if agent.expected_output is not None:
        system_message_content += f"<expected_output>\n{agent.expected_output.strip()}\n</expected_output>\n\n"
    # 3.3.8 Then add additional context
    if agent.additional_context is not None:
        system_message_content += f"{agent.additional_context}\n"
    # 3.3.8.1 Then add skills to the system prompt
    if agent.skills is not None:
        skills_snippet = agent.skills.get_system_prompt_snippet()
        if skills_snippet:
            system_message_content += f"\n{skills_snippet}\n"
    # 3.3.9 Then add memories to the system prompt
    if agent.add_memories_to_context:
        _memory_manager_not_set = False
        if not user_id:
            user_id = "default"
        if agent.memory_manager is None:
            set_memory_manager(agent)
            _memory_manager_not_set = True

        if has_async_db(agent):
            user_memories = await agent.memory_manager.aget_user_memories(user_id=user_id)  # type: ignore
        else:
            user_memories = agent.memory_manager.get_user_memories(user_id=user_id)  # type: ignore

        if user_memories and len(user_memories) > 0:
            system_message_content += "You have access to user info and preferences from previous interactions that you can use to personalize your response:\n\n"
            system_message_content += "<memories_from_previous_interactions>"
            for _memory in user_memories:  # type: ignore
                system_message_content += f"\n- {_memory.memory}"
            system_message_content += "\n</memories_from_previous_interactions>\n\n"
            system_message_content += (
                "Note: this information is from previous interactions and may be updated in this conversation. "
                "You should always prefer information from this conversation over the past memories.\n"
            )
        else:
            system_message_content += (
                "You have the capability to retain memories from previous interactions with the user, "
                "but have not had any interactions with the user yet.\n"
            )
        if _memory_manager_not_set:
            agent.memory_manager = None

        if agent.enable_agentic_memory:
            system_message_content += (
                "\n<updating_user_memories>\n"
                "- You have access to the `update_user_memory` tool that you can use to add new memories, update existing memories, delete memories, or clear all memories.\n"
                "- If the user's message includes information that should be captured as a memory, use the `update_user_memory` tool to update your memory database.\n"
                "- Memories should include details that could personalize ongoing interactions with the user.\n"
                "- Use this tool to add new memories or update existing memories that you identify in the conversation.\n"
                "- Use this tool if the user asks to update their memory, delete a memory, or clear all memories.\n"
                "- If you use the `update_user_memory` tool, remember to pass on the response to the user.\n"
                "</updating_user_memories>\n\n"
            )

    # 3.3.10 Then add a summary of the interaction to the system prompt
    if agent.add_session_summary_to_context and session.summary is not None:
        system_message_content += "Here is a brief summary of your previous interactions:\n\n"
        system_message_content += "<summary_of_previous_interactions>\n"
        system_message_content += session.summary.summary
        system_message_content += "\n</summary_of_previous_interactions>\n\n"
        system_message_content += (
            "Note: this information is from previous interactions and may be outdated. "
            "You should ALWAYS prefer information from this conversation over the past summary.\n\n"
        )

    # 3.3.12 then add learnings to the system prompt (see the sync twin)
    if agent._learning is not None and agent.add_learnings_to_context:
        learning_guidance = agent._learning._framework_instructions()
        learning_context = await agent._learning.abuild_context(
            user_id=user_id,
            session_id=session.session_id if session else None,
            agent_id=agent.id,
            message=_learning_message_text(input),
            run_context=run_context,
            metadata=run_context.metadata if run_context else None,
            dependencies=run_context.dependencies if run_context else None,
            session_state=session_state,
        )
        learning_block = "\n".join(part for part in (learning_guidance, learning_context) if part)
        if learning_block:
            system_message_content += learning_block + "\n"

    # 3.3.13 then add search_knowledge instructions to the system prompt
    _resolved_knowledge = _get_resolved_knowledge(agent, run_context)
    if _resolved_knowledge is not None and agent.search_knowledge and agent.add_search_knowledge_instructions:
        # Prefer async version if available for async databases
        abuild_context_fn = getattr(_resolved_knowledge, "abuild_context", None)
        build_context_fn = getattr(_resolved_knowledge, "build_context", None)
        scope_uid = run_context.user_id if run_context else agent.user_id
        if callable(abuild_context_fn):
            abuild_context_kwargs: Dict[str, Any] = {"enable_agentic_filters": agent.enable_agentic_knowledge_filters}
            abuild_context_kwargs.update(get_user_id_kwarg(abuild_context_fn, scope_uid))
            knowledge_context = await abuild_context_fn(**abuild_context_kwargs)
            if knowledge_context is not None:
                system_message_content += knowledge_context + "\n"
        elif callable(build_context_fn):
            build_context_kwargs: Dict[str, Any] = {"enable_agentic_filters": agent.enable_agentic_knowledge_filters}
            build_context_kwargs.update(get_user_id_kwarg(build_context_fn, scope_uid))
            knowledge_context = build_context_fn(**build_context_kwargs)
            if knowledge_context is not None:
                system_message_content += knowledge_context + "\n"

    # 3.3.14 Add the system message from the Model
    system_message_from_model = chat_model(agent).get_system_message_for_model(tools)
    if system_message_from_model is not None:
        system_message_content += system_message_from_model

    # 3.3.15 Add the JSON output prompt if output_schema is provided and the model does not support native structured outputs or JSON schema outputs
    # or if use_json_mode is True
    if (
        output_schema is not None
        and agent.parser_model is None
        and not (
            (chat_model(agent).supports_native_structured_outputs or chat_model(agent).supports_json_schema_outputs)
            and (not agent.use_json_mode or agent.structured_outputs is True)
        )
    ):
        system_message_content += f"{get_json_output_prompt(output_schema)}"  # type: ignore

    # 3.3.16 Add the response model format prompt if output_schema is provided (Pydantic only)
    if output_schema is not None and agent.parser_model is not None and not isinstance(output_schema, dict):
        system_message_content += f"{get_response_model_format_prompt(output_schema)}"

    # 3.3.17 Add the session state to the system message
    if add_session_state_to_context and session_state is not None:
        system_message_content += get_formatted_session_state_for_system_message(agent, session_state)

    # Return the system message
    return (
        Message(role=agent.system_message_role, content=system_message_content.strip())  # type: ignore
        if system_message_content
        else None
    )


def get_formatted_session_state_for_system_message(agent: Agent, session_state: Dict[str, Any]) -> str:
    return f"\n<session_state>\n{session_state}\n</session_state>\n\n"


# ---------------------------------------------------------------------------
# User message
# ---------------------------------------------------------------------------


def get_user_message(
    agent: Agent,
    *,
    run_response: RunOutput,
    run_context: Optional[RunContext] = None,
    input: Optional[Union[str, List, Dict, Message, BaseModel, List[Message]]] = None,
    audio: Optional[Sequence[Audio]] = None,
    images: Optional[Sequence[Image]] = None,
    videos: Optional[Sequence[Video]] = None,
    files: Optional[Sequence[File]] = None,
    add_dependencies_to_context: Optional[bool] = None,
    **kwargs: Any,
) -> Optional[Message]:
    """Return the user message for the Agent.

    1. If the user_message is provided, use that.
    2. If build_user_context is False or if the message is a list, return the message as is.
    3. Build the default user message for the Agent
    """
    # Extract values from run_context
    dependencies = run_context.dependencies if run_context else None
    knowledge_filters = run_context.knowledge_filters if run_context else None
    # Get references from the knowledge base to use in the user message
    references = None

    # 1. If build_user_context is False or message is a list, return the message as is.
    if not agent.build_user_context:
        return Message(
            role=agent.user_message_role or "user",
            content=input,  # type: ignore
            images=None if not agent.send_media_to_model else images,
            audio=None if not agent.send_media_to_model else audio,
            videos=None if not agent.send_media_to_model else videos,
            files=None if not agent.send_media_to_model else files,
            **kwargs,
        )
    # 2. Build the user message for the Agent
    elif input is None:
        # If we have any media, return a message with empty content
        if images is not None or audio is not None or videos is not None or files is not None:
            return Message(
                role=agent.user_message_role or "user",
                content="",
                images=None if not agent.send_media_to_model else images,
                audio=None if not agent.send_media_to_model else audio,
                videos=None if not agent.send_media_to_model else videos,
                files=None if not agent.send_media_to_model else files,
                **kwargs,
            )
        else:
            # If the input is None, return None
            return None

    else:
        # Handle list messages by converting to string
        if isinstance(input, list):
            # Convert list to string (join with newlines if all elements are strings)
            if all(isinstance(item, str) for item in input):
                message_content = "\n".join(input)  # type: ignore
            else:
                message_content = str(input)

            return Message(
                role=agent.user_message_role,
                content=message_content,
                images=None if not agent.send_media_to_model else images,
                audio=None if not agent.send_media_to_model else audio,
                videos=None if not agent.send_media_to_model else videos,
                files=None if not agent.send_media_to_model else files,
                **kwargs,
            )

        # If message is provided as a Message, use it directly
        elif isinstance(input, Message):
            return input
        # If message is provided as a dict, try to validate it as a Message
        elif isinstance(input, dict):
            try:
                return Message.model_validate(input)
            except Exception as e:
                log_warning(f"Failed to validate message: {str(e)}")
                raise Exception(f"Failed to validate message: {e}")

        # If message is provided as a BaseModel, convert it to a Message
        elif isinstance(input, BaseModel):
            try:
                # Create a user message with the BaseModel content
                content = input.model_dump_json(indent=2, exclude_none=True)
                return Message(role=agent.user_message_role, content=content)
            except Exception as e:
                log_warning(f"Failed to convert BaseModel to message: {str(e)}")
                raise Exception(f"Failed to convert BaseModel to message: {e}")
        else:
            user_msg_content = input
            if agent.add_knowledge_to_context:
                if isinstance(input, str):
                    user_msg_content = input
                elif callable(input):
                    user_msg_content = input(agent=agent)
                else:
                    raise Exception("message must be a string or a callable when add_references is True")

                try:
                    retrieval_timer = Timer()
                    retrieval_timer.start()
                    docs_from_knowledge = get_relevant_docs_from_knowledge(
                        agent,
                        query=user_msg_content,
                        filters=knowledge_filters,
                        run_context=run_context,
                        run_response=run_response,
                        **kwargs,
                    )
                    if docs_from_knowledge is not None:
                        references = MessageReferences(
                            query=user_msg_content,
                            references=docs_from_knowledge,
                            time=round(retrieval_timer.elapsed, 4),
                        )
                        # Add the references to the run_response
                        if run_response.references is None:
                            run_response.references = []
                        run_response.references.append(references)
                    retrieval_timer.stop()
                    log_debug(f"Time to get references: {retrieval_timer.elapsed:.4f}s")
                except Exception as e:
                    log_warning(f"Failed to get references: {str(e)}")

            if agent.resolve_in_context:
                user_msg_content = format_message_with_state_variables(
                    agent,
                    user_msg_content,
                    run_context=run_context,
                )

            # Convert to string for concatenation operations
            user_msg_content_str = get_text_from_message(user_msg_content) if user_msg_content is not None else ""

            # 4.1 Add knowledge references to user message
            if (
                agent.add_knowledge_to_context
                and references is not None
                and references.references is not None
                and len(references.references) > 0
            ):
                user_msg_content_str += "\n\nUse the following references from the knowledge base if it helps:\n"
                user_msg_content_str += "<references>\n"
                user_msg_content_str += convert_documents_to_string(agent, references.references) + "\n"
                user_msg_content_str += "</references>"
            # 4.2 Add context to user message
            if add_dependencies_to_context and dependencies is not None:
                user_msg_content_str += "\n\n<additional context>\n"
                user_msg_content_str += convert_dependencies_to_string(agent, dependencies) + "\n"
                user_msg_content_str += "</additional context>"

            # Use the string version for the final content
            user_msg_content = user_msg_content_str

            # Return the user message
            return Message(
                role=agent.user_message_role,
                content=user_msg_content,
                audio=None if not agent.send_media_to_model else audio,
                images=None if not agent.send_media_to_model else images,
                videos=None if not agent.send_media_to_model else videos,
                files=None if not agent.send_media_to_model else files,
                **kwargs,
            )


async def aget_user_message(
    agent: Agent,
    *,
    run_response: RunOutput,
    run_context: Optional[RunContext] = None,
    input: Optional[Union[str, List, Dict, Message, BaseModel, List[Message]]] = None,
    audio: Optional[Sequence[Audio]] = None,
    images: Optional[Sequence[Image]] = None,
    videos: Optional[Sequence[Video]] = None,
    files: Optional[Sequence[File]] = None,
    add_dependencies_to_context: Optional[bool] = None,
    **kwargs: Any,
) -> Optional[Message]:
    """Return the user message for the Agent (async version).

    1. If the user_message is provided, use that.
    2. If build_user_context is False or if the message is a list, return the message as is.
    3. Build the default user message for the Agent
    """
    # Extract values from run_context
    dependencies = run_context.dependencies if run_context else None
    knowledge_filters = run_context.knowledge_filters if run_context else None
    # Get references from the knowledge base to use in the user message
    references = None

    # 1. If build_user_context is False or message is a list, return the message as is.
    if not agent.build_user_context:
        return Message(
            role=agent.user_message_role or "user",
            content=input,  # type: ignore
            images=None if not agent.send_media_to_model else images,
            audio=None if not agent.send_media_to_model else audio,
            videos=None if not agent.send_media_to_model else videos,
            files=None if not agent.send_media_to_model else files,
            **kwargs,
        )
    # 2. Build the user message for the Agent
    elif input is None:
        # If we have any media, return a message with empty content
        if images is not None or audio is not None or videos is not None or files is not None:
            return Message(
                role=agent.user_message_role or "user",
                content="",
                images=None if not agent.send_media_to_model else images,
                audio=None if not agent.send_media_to_model else audio,
                videos=None if not agent.send_media_to_model else videos,
                files=None if not agent.send_media_to_model else files,
                **kwargs,
            )
        else:
            # If the input is None, return None
            return None

    else:
        # Handle list messages by converting to string
        if isinstance(input, list):
            # Convert list to string (join with newlines if all elements are strings)
            if all(isinstance(item, str) for item in input):
                message_content = "\n".join(input)  # type: ignore
            else:
                message_content = str(input)

            return Message(
                role=agent.user_message_role,
                content=message_content,
                images=None if not agent.send_media_to_model else images,
                audio=None if not agent.send_media_to_model else audio,
                videos=None if not agent.send_media_to_model else videos,
                files=None if not agent.send_media_to_model else files,
                **kwargs,
            )

        # If message is provided as a Message, use it directly
        elif isinstance(input, Message):
            return input
        # If message is provided as a dict, try to validate it as a Message
        elif isinstance(input, dict):
            try:
                return Message.model_validate(input)
            except Exception as e:
                log_warning(f"Failed to validate message: {str(e)}")
                raise Exception(f"Failed to validate message: {e}")

        # If message is provided as a BaseModel, convert it to a Message
        elif isinstance(input, BaseModel):
            try:
                # Create a user message with the BaseModel content
                content = input.model_dump_json(indent=2, exclude_none=True)
                return Message(role=agent.user_message_role, content=content)
            except Exception as e:
                log_warning(f"Failed to convert BaseModel to message: {str(e)}")
                raise Exception(f"Failed to convert BaseModel to message: {e}")
        else:
            user_msg_content = input
            if agent.add_knowledge_to_context:
                if isinstance(input, str):
                    user_msg_content = input
                elif callable(input):
                    user_msg_content = input(agent=agent)
                else:
                    raise Exception("message must be a string or a callable when add_references is True")

                try:
                    retrieval_timer = Timer()
                    retrieval_timer.start()
                    docs_from_knowledge = await aget_relevant_docs_from_knowledge(
                        agent,
                        query=user_msg_content,
                        filters=knowledge_filters,
                        run_context=run_context,
                        run_response=run_response,
                        **kwargs,
                    )
                    if docs_from_knowledge is not None:
                        references = MessageReferences(
                            query=user_msg_content,
                            references=docs_from_knowledge,
                            time=round(retrieval_timer.elapsed, 4),
                        )
                        # Add the references to the run_response
                        if run_response.references is None:
                            run_response.references = []
                        run_response.references.append(references)
                    retrieval_timer.stop()
                    log_debug(f"Time to get references: {retrieval_timer.elapsed:.4f}s")
                except Exception as e:
                    log_warning(f"Failed to get references: {str(e)}")

            if agent.resolve_in_context:
                user_msg_content = format_message_with_state_variables(
                    agent,
                    user_msg_content,
                    run_context=run_context,
                )

            # Convert to string for concatenation operations
            user_msg_content_str = get_text_from_message(user_msg_content) if user_msg_content is not None else ""

            # 4.1 Add knowledge references to user message
            if (
                agent.add_knowledge_to_context
                and references is not None
                and references.references is not None
                and len(references.references) > 0
            ):
                user_msg_content_str += "\n\nUse the following references from the knowledge base if it helps:\n"
                user_msg_content_str += "<references>\n"
                user_msg_content_str += convert_documents_to_string(agent, references.references) + "\n"
                user_msg_content_str += "</references>"
            # 4.2 Add context to user message
            if add_dependencies_to_context and dependencies is not None:
                user_msg_content_str += "\n\n<additional context>\n"
                user_msg_content_str += convert_dependencies_to_string(agent, dependencies) + "\n"
                user_msg_content_str += "</additional context>"

            # Use the string version for the final content
            user_msg_content = user_msg_content_str

            # Return the user message
            return Message(
                role=agent.user_message_role,
                content=user_msg_content,
                audio=None if not agent.send_media_to_model else audio,
                images=None if not agent.send_media_to_model else images,
                videos=None if not agent.send_media_to_model else videos,
                files=None if not agent.send_media_to_model else files,
                **kwargs,
            )


# ---------------------------------------------------------------------------
# Run messages
# ---------------------------------------------------------------------------


def _resolve_media_storage(agent: Agent) -> Optional[Any]:
    """The agent's own media storage, falling back to the team's.

    A member reads its history out of the shared team session, whose rows were written through
    the team's backend, so a member with no backend of its own cannot resolve those references.
    """
    return agent.media_storage or getattr(getattr(agent, "_team", None), "media_storage", None)


# Keys under which uploaded media metadata is recorded in session_state so
# tools can reference them. Kept in session_state (rather than only on the run)
# so a tool invoked after the upload can act on the file even when the file is
# not sent to the model (send_media_to_model=False).
UPLOADED_FILES_SESSION_STATE_KEY = "uploaded_files"


def record_uploaded_files_in_session_state(
    run_context: Optional[RunContext],
    files: Optional[Sequence[File]] = None,
) -> None:
    """Record the ids/filenames/paths of files uploaded during a run into session_state.

    Each file is stored as a compact dict of non-None fields (id, filename,
    filepath, mime_type) under ``UPLOADED_FILES_SESSION_STATE_KEY``. This lets a
    tool invoked during the run (and later in the session) see which files are
    available, even when the files are not sent to the model.
    """
    if not files or run_context is None or run_context.session_state is None:
        return

    file_refs: List[Dict[str, Any]] = []
    for file in files:
        ref: Dict[str, Any] = {}
        if file.id:
            ref["id"] = file.id
        if file.filename:
            ref["filename"] = file.filename
        elif file.name:
            ref["filename"] = file.name
        if file.filepath is not None:
            ref["filepath"] = str(file.filepath)
        if file.mime_type:
            ref["mime_type"] = file.mime_type
        file_refs.append(ref)

    run_context.session_state[UPLOADED_FILES_SESSION_STATE_KEY] = file_refs


def get_run_messages(
    agent: Agent,
    *,
    run_response: RunOutput,
    run_context: RunContext,
    input: Union[str, List, Dict, Message, BaseModel, List[Message]],
    session: AgentSession,
    user_id: Optional[str] = None,
    audio: Optional[Sequence[Audio]] = None,
    images: Optional[Sequence[Image]] = None,
    videos: Optional[Sequence[Video]] = None,
    files: Optional[Sequence[File]] = None,
    add_history_to_context: Optional[bool] = None,
    add_dependencies_to_context: Optional[bool] = None,
    add_session_state_to_context: Optional[bool] = None,
    tools: Optional[List[Union[Function, dict]]] = None,
    context_resolution: Optional[ContextResolution] = None,
    **kwargs: Any,
) -> RunMessages:
    """This function returns a RunMessages object with the following attributes:
        - system_message: The system message for this run
        - user_message: The user message for this run
        - messages: List of messages to send to the model

    To build the RunMessages object:
    1. Add system message to run_messages
    2. Add extra messages to run_messages if provided
    3. Add history to run_messages
    4. Add user message to run_messages (if input is single content)
    5. Add input messages to run_messages if provided (if input is List[Message])

    Returns:
        RunMessages object with the following attributes:
            - system_message: The system message for this run
            - user_message: The user message for this run
            - messages: List of all messages to send to the model

    Typical usage:
    run_messages = get_run_messages(
        agent, input=input, session_id=session_id, user_id=user_id, audio=audio, images=images, videos=videos, files=files, **kwargs
    )
    """

    # Initialize the RunMessages object (no media here - that's in RunInput now)
    run_messages = RunMessages()

    # Record the files uploaded during this run in session_state so tools can
    # reference them, even when the files are not sent to the model.
    record_uploaded_files_in_session_state(run_context, files)

    # 1. Add system message to run_messages
    system_message = get_system_message(
        agent,
        session=session,
        run_context=run_context,
        tools=tools,
        add_session_state_to_context=add_session_state_to_context,
        input=input,
    )
    if system_message is not None:
        run_messages.system_message = system_message
        run_messages.messages.append(system_message)

    # 2. Add extra messages to run_messages if provided
    if agent.additional_input is not None:
        messages_to_add_to_run_response: List[Message] = []
        if run_messages.extra_messages is None:
            run_messages.extra_messages = []

        for _m in agent.additional_input:
            if isinstance(_m, Message):
                messages_to_add_to_run_response.append(_m)
                run_messages.messages.append(_m)
                run_messages.extra_messages.append(_m)
            elif isinstance(_m, dict):
                try:
                    _m_parsed = Message.model_validate(_m)
                    messages_to_add_to_run_response.append(_m_parsed)
                    run_messages.messages.append(_m_parsed)
                    run_messages.extra_messages.append(_m_parsed)
                except Exception as e:
                    log_warning(f"Failed to validate message: {str(e)}")
        # Add the extra messages to the run_response
        if len(messages_to_add_to_run_response) > 0:
            log_debug(f"Adding {len(messages_to_add_to_run_response)} extra messages")
            if run_response.additional_input is None:
                run_response.additional_input = messages_to_add_to_run_response
            else:
                run_response.additional_input.extend(messages_to_add_to_run_response)

    # 3. Add history to run_messages
    if add_history_to_context:
        # Only skip messages from history when system_message_role is NOT a standard conversation role.
        # Standard conversation roles ("user", "assistant", "tool") should never be filtered
        # to preserve conversation continuity.
        skip_role = (
            agent.system_message_role if agent.system_message_role not in ["user", "assistant", "tool"] else None
        )

        history, stored_record, replay_ids = _history_for_run(agent, session, run_response, skip_role)

        if len(history) > 0:
            history_copy = [copy_history_message(msg) for msg in history]

            # Filter tool calls from history if limit is set (before adding to run_messages)
            if agent.max_tool_calls_from_history is not None:
                filter_tool_calls(history_copy, agent.max_tool_calls_from_history)

            # Replace the older part of the history with a summary once it has
            # grown past the configured threshold.
            history_copy = _conversation.apply_compaction(
                agent,
                session,
                history_copy,
                stored_record,
                run_response,
                events=run_messages.events,
                context_prefix=run_messages.messages,
                tools=tools,
                replay_ids=replay_ids,
            )

            log_debug(f"Adding {len(history_copy)} messages from history")

            run_messages.messages += history_copy

    # 4. Add user message to run_messages
    input_start = len(run_messages.messages)
    user_message: Optional[Message] = None

    # 4.1 Build user message if input is None, str or list and not a list of Message/dict objects
    if (
        input is None
        or isinstance(input, str)
        or (
            isinstance(input, list)
            and not (
                len(input) > 0
                and (isinstance(input[0], Message) or (isinstance(input[0], dict) and "role" in input[0]))
            )
        )
    ):
        user_message = get_user_message(
            agent,
            run_response=run_response,
            run_context=run_context,
            input=input,
            audio=audio,
            images=images,
            videos=videos,
            files=files,
            add_dependencies_to_context=add_dependencies_to_context,
            **kwargs,
        )

    # 4.2 If input is provided as a Message, use it directly
    elif isinstance(input, Message):
        user_message = input

    # 4.3 If input is provided as a dict, use it as a Message or send it as JSON
    elif isinstance(input, dict):
        try:
            if agent.input_schema and is_typed_dict(agent.input_schema):
                import json

                content = json.dumps(input, indent=2, ensure_ascii=False)
                user_message = Message(role=agent.user_message_role, content=content)
            else:
                user_message = message_from_dict(input, role=agent.user_message_role)
        except Exception as e:
            log_warning(f"Failed to validate message: {str(e)}")

    # 4.4 If input is provided as a BaseModel, convert it to a Message
    elif isinstance(input, BaseModel):
        try:
            # Create a user message with the BaseModel content
            content = input.model_dump_json(indent=2, exclude_none=True)
            user_message = Message(role=agent.user_message_role, content=content)
        except Exception as e:
            log_warning(f"Failed to convert BaseModel to message: {str(e)}")

    # 5. Add input messages to run_messages if provided (List[Message] or List[Dict])
    if (
        isinstance(input, list)
        and len(input) > 0
        and (isinstance(input[0], Message) or (isinstance(input[0], dict) and "role" in input[0]))
    ):
        for _m in input:
            if isinstance(_m, Message):
                run_messages.messages.append(_m)
                if run_messages.extra_messages is None:
                    run_messages.extra_messages = []
                run_messages.extra_messages.append(_m)
            elif isinstance(_m, dict):
                try:
                    msg = Message.model_validate(_m)
                    run_messages.messages.append(msg)
                    if run_messages.extra_messages is None:
                        run_messages.extra_messages = []
                    run_messages.extra_messages.append(msg)
                except Exception as e:
                    log_warning(f"Failed to validate message: {str(e)}")

    # Add user message to run_messages
    if user_message is not None:
        run_messages.user_message = user_message
        run_messages.messages.append(user_message)

    # Read offloaded media back on every message headed for the model: a member's history arrives as input.
    media_storage = _resolve_media_storage(agent)
    if media_storage is not None:
        from agno.utils.media_offload import refresh_messages_media

        refresh_messages_media(run_messages.messages, media_storage)

    if agent.context is not None:
        (context_resolution or ContextResolution()).insert(
            run_messages,
            input_index(run_messages.messages, input_start),
            agent,
            run_context,
            run_response.input,
            session,
        )

    # Set messages on run_context so tool hooks can access the current message history
    run_context.messages = run_messages.messages

    return run_messages


async def aget_run_messages(
    agent: Agent,
    *,
    run_response: RunOutput,
    run_context: RunContext,
    input: Union[str, List, Dict, Message, BaseModel, List[Message]],
    session: AgentSession,
    user_id: Optional[str] = None,
    audio: Optional[Sequence[Audio]] = None,
    images: Optional[Sequence[Image]] = None,
    videos: Optional[Sequence[Video]] = None,
    files: Optional[Sequence[File]] = None,
    add_history_to_context: Optional[bool] = None,
    add_dependencies_to_context: Optional[bool] = None,
    add_session_state_to_context: Optional[bool] = None,
    tools: Optional[List[Union[Function, dict]]] = None,
    context_resolution: Optional[ContextResolution] = None,
    **kwargs: Any,
) -> RunMessages:
    """This function returns a RunMessages object with the following attributes:
        - system_message: The system message for this run
        - user_message: The user message for this run
        - messages: List of messages to send to the model

    To build the RunMessages object:
    1. Add system message to run_messages
    2. Add extra messages to run_messages if provided
    3. Add history to run_messages
    4. Add user message to run_messages (if input is single content)
    5. Add input messages to run_messages if provided (if input is List[Message])

    Returns:
        RunMessages object with the following attributes:
            - system_message: The system message for this run
            - user_message: The user message for this run
            - messages: List of all messages to send to the model

    Typical usage:
    run_messages = await aget_run_messages(
        agent, input=input, session_id=session_id, user_id=user_id, audio=audio, images=images, videos=videos, files=files, **kwargs
    )
    """

    # Initialize the RunMessages object (no media here - that's in RunInput now)
    run_messages = RunMessages()

    # Record the files uploaded during this run in session_state so tools can
    # reference them, even when the files are not sent to the model.
    record_uploaded_files_in_session_state(run_context, files)

    # 1. Add system message to run_messages
    system_message = await aget_system_message(
        agent,
        session=session,
        run_context=run_context,
        tools=tools,
        add_session_state_to_context=add_session_state_to_context,
        input=input,
    )
    if system_message is not None:
        run_messages.system_message = system_message
        run_messages.messages.append(system_message)

    # 2. Add extra messages to run_messages if provided
    if agent.additional_input is not None:
        messages_to_add_to_run_response: List[Message] = []
        if run_messages.extra_messages is None:
            run_messages.extra_messages = []

        for _m in agent.additional_input:
            if isinstance(_m, Message):
                messages_to_add_to_run_response.append(_m)
                run_messages.messages.append(_m)
                run_messages.extra_messages.append(_m)
            elif isinstance(_m, dict):
                try:
                    _m_parsed = Message.model_validate(_m)
                    messages_to_add_to_run_response.append(_m_parsed)
                    run_messages.messages.append(_m_parsed)
                    run_messages.extra_messages.append(_m_parsed)
                except Exception as e:
                    log_warning(f"Failed to validate message: {str(e)}")
        # Add the extra messages to the run_response
        if len(messages_to_add_to_run_response) > 0:
            log_debug(f"Adding {len(messages_to_add_to_run_response)} extra messages")
            if run_response.additional_input is None:
                run_response.additional_input = messages_to_add_to_run_response
            else:
                run_response.additional_input.extend(messages_to_add_to_run_response)

    # 3. Add history to run_messages
    if add_history_to_context:
        # Only skip messages from history when system_message_role is NOT a standard conversation role.
        # Standard conversation roles ("user", "assistant", "tool") should never be filtered
        # to preserve conversation continuity.
        skip_role = (
            agent.system_message_role if agent.system_message_role not in ["user", "assistant", "tool"] else None
        )

        history, stored_record, replay_ids = _history_for_run(agent, session, run_response, skip_role)

        if len(history) > 0:
            history_copy = [copy_history_message(msg) for msg in history]

            # Filter tool calls from history if limit is set (before adding to run_messages)
            if agent.max_tool_calls_from_history is not None:
                filter_tool_calls(history_copy, agent.max_tool_calls_from_history)

            # Replace the older part of the history with a summary once it has
            # grown past the configured threshold.
            history_copy = await _conversation.aapply_compaction(
                agent,
                session,
                history_copy,
                stored_record,
                run_response,
                events=run_messages.events,
                context_prefix=run_messages.messages,
                tools=tools,
                replay_ids=replay_ids,
            )

            log_debug(f"Adding {len(history_copy)} messages from history")

            run_messages.messages += history_copy

    # 4. Add user message to run_messages
    input_start = len(run_messages.messages)
    user_message: Optional[Message] = None

    # 4.1 Build user message if input is None, str or list and not a list of Message/dict objects
    if (
        input is None
        or isinstance(input, str)
        or (
            isinstance(input, list)
            and not (
                len(input) > 0
                and (isinstance(input[0], Message) or (isinstance(input[0], dict) and "role" in input[0]))
            )
        )
    ):
        user_message = await aget_user_message(
            agent,
            run_response=run_response,
            run_context=run_context,
            input=input,
            audio=audio,
            images=images,
            videos=videos,
            files=files,
            add_dependencies_to_context=add_dependencies_to_context,
            **kwargs,
        )

    # 4.2 If input is provided as a Message, use it directly
    elif isinstance(input, Message):
        user_message = input

    # 4.3 If input is provided as a dict, use it as a Message or send it as JSON
    elif isinstance(input, dict):
        try:
            if agent.input_schema and is_typed_dict(agent.input_schema):
                import json

                content = json.dumps(input, indent=2, ensure_ascii=False)
                user_message = Message(role=agent.user_message_role, content=content)
            else:
                user_message = message_from_dict(input, role=agent.user_message_role)
        except Exception as e:
            log_warning(f"Failed to validate message: {str(e)}")

    # 4.4 If input is provided as a BaseModel, convert it to a Message
    elif isinstance(input, BaseModel):
        try:
            # Create a user message with the BaseModel content
            content = input.model_dump_json(indent=2, exclude_none=True)
            user_message = Message(role=agent.user_message_role, content=content)
        except Exception as e:
            log_warning(f"Failed to convert BaseModel to message: {str(e)}")

    # 5. Add input messages to run_messages if provided (List[Message] or List[Dict])
    if (
        isinstance(input, list)
        and len(input) > 0
        and (isinstance(input[0], Message) or (isinstance(input[0], dict) and "role" in input[0]))
    ):
        for _m in input:
            if isinstance(_m, Message):
                run_messages.messages.append(_m)
                if run_messages.extra_messages is None:
                    run_messages.extra_messages = []
                run_messages.extra_messages.append(_m)
            elif isinstance(_m, dict):
                try:
                    msg = Message.model_validate(_m)
                    run_messages.messages.append(msg)
                    if run_messages.extra_messages is None:
                        run_messages.extra_messages = []
                    run_messages.extra_messages.append(msg)
                except Exception as e:
                    log_warning(f"Failed to validate message: {str(e)}")

    # Add user message to run_messages
    if user_message is not None:
        run_messages.user_message = user_message
        run_messages.messages.append(user_message)

    # Read offloaded media back on every message headed for the model: a member's history arrives as input.
    media_storage = _resolve_media_storage(agent)
    if media_storage is not None:
        from agno.utils.media_offload import arefresh_messages_media

        await arefresh_messages_media(run_messages.messages, media_storage)

    if agent.context is not None:
        await (context_resolution or ContextResolution()).ainsert(
            run_messages,
            input_index(run_messages.messages, input_start),
            agent,
            run_context,
            run_response.input,
            session,
        )

    # Set messages on run_context so tool hooks can access the current message history
    run_context.messages = run_messages.messages

    return run_messages


def _build_continue_run_messages(
    agent: Agent,
    input: List[Message],
    session: Optional[AgentSession] = None,
    add_history_to_context: Optional[bool] = None,
    run_context: Optional[RunContext] = None,
    run_response: Optional[RunOutput] = None,
) -> RunMessages:
    """This function returns a RunMessages object with the following attributes:
        - system_message: The system message for this run
        - user_message: The user message for this run
        - messages: List of messages to send to the model

    It continues from a previous run and completes a tool call that was paused.
    """

    # Initialize the RunMessages object
    run_messages = RunMessages()

    # Add history to run_messages (optional)
    if add_history_to_context is None:
        add_history_to_context = agent.add_history_to_context

    # Extract most recent user message from messages as the original user message
    user_message = None
    for msg in reversed(input):
        if msg.role == agent.user_message_role:
            user_message = msg
            break

    # Extract system message from messages
    system_message = None
    for msg in input:
        if msg.role == agent.system_message_role:
            system_message = msg
            break

    run_messages.system_message = system_message
    run_messages.user_message = user_message

    # Skip re-fetching history if input already contains it (run_response path).
    input_has_history = any(msg.from_history for msg in input)

    # Build messages in the correct order:
    # 1. System message first
    # 2. History messages (from previous runs, only if not already in input)
    # 3. Remaining input messages (current run's messages, excluding the system message)

    # 1. Add the system message first
    if system_message is not None:
        run_messages.messages.append(system_message)

    # 2. Add history messages if not already present in input
    if add_history_to_context and session is not None and not input_has_history:
        # Only skip messages from history when system_message_role is NOT a standard conversation role.
        # Standard conversation roles ("user", "assistant", "tool") should never be filtered
        # to preserve conversation continuity.
        skip_role = (
            agent.system_message_role if agent.system_message_role not in ["user", "assistant", "tool"] else None
        )

        history, stored_record, replay_ids = _history_for_run(agent, session, run_response, skip_role)

        if len(history) > 0:
            history_copy = [copy_history_message(msg) for msg in history]

            # Filter tool calls from history if limit is set (before adding to run_messages)
            if agent.max_tool_calls_from_history is not None:
                filter_tool_calls(history_copy, agent.max_tool_calls_from_history)

            # Replay the stored fold, as a fresh run does. No new fold is planned here: the run
            # checked this same history before it paused, and its own messages are never folded.
            history_copy = _conversation.replayed_history(agent, history_copy, stored_record, replay_ids, input)

            log_debug(f"Adding {len(history_copy)} messages from history")
            run_messages.messages += history_copy

    # 3. Add the remaining input messages (skip the system message to avoid duplication)
    for msg in input:
        if msg is not system_message:
            run_messages.messages.append(msg)

    # Set messages on run_context so tool hooks can access the current message history
    if run_context is not None:
        run_context.messages = run_messages.messages

    return run_messages


def get_continue_run_messages(
    agent: Agent,
    input: List[Message],
    session: Optional[AgentSession] = None,
    add_history_to_context: Optional[bool] = None,
    run_context: Optional[RunContext] = None,
    run_response: Optional[RunOutput] = None,
    context_resolution: Optional[ContextResolution] = None,
) -> RunMessages:
    """Build the messages that resume a paused run, reading offloaded media back first.

    The paused run's own messages come off the database carrying a reference and no bytes.
    """
    run_messages = _build_continue_run_messages(
        agent, input, session, add_history_to_context, run_context, run_response
    )
    media_storage = _resolve_media_storage(agent)
    if media_storage is not None:
        from agno.utils.media_offload import refresh_messages_media

        refresh_messages_media(run_messages.messages, media_storage)
    # The stored run holds no context message, so a paused run looks it up again when it resumes.
    if agent.context is not None and run_context is not None and run_response is not None:
        resolution = context_resolution or ContextResolution()
        if resolution.continues(run_response):
            resolution.insert(
                run_messages,
                continued_input_index(run_messages.messages),
                agent,
                run_context,
                run_response.input,
                session,
            )
    return run_messages


async def aget_continue_run_messages(
    agent: Agent,
    input: List[Message],
    session: Optional[AgentSession] = None,
    add_history_to_context: Optional[bool] = None,
    run_context: Optional[RunContext] = None,
    run_response: Optional[RunOutput] = None,
    context_resolution: Optional[ContextResolution] = None,
) -> RunMessages:
    """Async variant of :func:`get_continue_run_messages`."""
    run_messages = _build_continue_run_messages(
        agent, input, session, add_history_to_context, run_context, run_response
    )
    media_storage = _resolve_media_storage(agent)
    if media_storage is not None:
        from agno.utils.media_offload import arefresh_messages_media

        await arefresh_messages_media(run_messages.messages, media_storage)
    if agent.context is not None and run_context is not None and run_response is not None:
        resolution = context_resolution or ContextResolution()
        if resolution.continues(run_response):
            await resolution.ainsert(
                run_messages,
                continued_input_index(run_messages.messages),
                agent,
                run_context,
                run_response.input,
                session,
            )
    return run_messages


# ---------------------------------------------------------------------------
# Parser / output model messages
# ---------------------------------------------------------------------------


def get_messages_for_parser_model(
    agent: Agent,
    model_response: ModelResponse,
    response_format: Optional[Union[Dict, Type[BaseModel]]],
    run_context: Optional[RunContext] = None,
) -> List[Message]:
    """Get the messages for the parser model."""
    # Get output_schema from run_context
    output_schema = run_context.output_schema if run_context else None

    system_content = (
        agent.parser_model_prompt
        if agent.parser_model_prompt is not None
        else "You are tasked with creating a structured output from the provided user message."
    )

    if response_format == {"type": "json_object"} and output_schema is not None:
        system_content += f"{get_json_output_prompt(output_schema)}"  # type: ignore

    return [
        Message(role="system", content=system_content),
        Message(role="user", content=model_response.content),
    ]


def get_messages_for_parser_model_stream(
    agent: Agent,
    run_response: RunOutput,
    response_format: Optional[Union[Dict, Type[BaseModel]]],
    run_context: Optional[RunContext] = None,
) -> List[Message]:
    """Get the messages for the parser model."""
    # Get output_schema from run_context
    output_schema = run_context.output_schema if run_context else None

    system_content = (
        agent.parser_model_prompt
        if agent.parser_model_prompt is not None
        else "You are tasked with creating a structured output from the provided data."
    )

    if response_format == {"type": "json_object"} and output_schema is not None:
        system_content += f"{get_json_output_prompt(output_schema)}"  # type: ignore

    return [
        Message(role="system", content=system_content),
        Message(role="user", content=run_response.content),
    ]


def get_messages_for_output_model(agent: Agent, run_messages: RunMessages) -> List[Message]:
    """Get the messages for the output model."""
    # The run keeps this list, so the output model's answer is the one stored in the session
    messages = run_messages.messages

    if agent.output_model_prompt is not None:
        system_message_exists = False
        for message in messages:
            # Only the agent's own system message is replaced, never a message the caller added
            if message is run_messages.system_message:
                system_message_exists = True
                message.content = agent.output_model_prompt
                break
        if not system_message_exists:
            messages.insert(0, Message(role="system", content=agent.output_model_prompt))

    # Remove the last assistant message from the messages list
    if messages and messages[-1].role == "assistant":
        messages.pop(-1)

    return messages


# ---------------------------------------------------------------------------
# Knowledge retrieval
# ---------------------------------------------------------------------------


def get_relevant_docs_from_knowledge(
    agent: Agent,
    query: str,
    num_documents: Optional[int] = None,
    filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
    validate_filters: bool = False,
    run_context: Optional[RunContext] = None,
    run_response: Optional[RunOutput] = None,
    **kwargs: Any,
) -> Optional[List[Union[Dict[str, Any], str]]]:
    """Get relevant docs from the knowledge base to answer a query.

    Args:
        agent: The Agent instance.
        query (str): The query to search for.
        num_documents (Optional[int]): Number of documents to return.
        filters (Optional[Dict[str, Any]]): Filters to apply to the search.
        validate_filters (bool): Whether to validate the filters against known valid filter keys.
        run_context (Optional[RunContext]): Runtime context containing dependencies and other context.
        run_response (Optional[RunOutput]): Run a query transformer's model call is billed to.
        **kwargs: Additional keyword arguments.

    Returns:
        Optional[List[Dict[str, Any]]]: List of relevant document dicts.
    """
    from agno.knowledge.document import Document

    # Extract dependencies from run_context if available
    dependencies = run_context.dependencies if run_context else None

    resolved_knowledge = _get_resolved_knowledge(agent, run_context)

    if num_documents is None and resolved_knowledge is not None:
        num_documents = getattr(resolved_knowledge, "max_results", None)

    # Validate the filters against known valid filter keys
    if resolved_knowledge is not None and filters is not None:
        if validate_filters:
            validate_kwargs: Dict[str, Any] = {}
            validate_kwargs.update(
                get_user_id_kwarg(
                    resolved_knowledge.validate_filters, run_context.user_id if run_context else agent.user_id
                )  # type: ignore
            )
            valid_filters, invalid_keys = resolved_knowledge.validate_filters(filters, **validate_kwargs)  # type: ignore

            # Warn about invalid filter keys
            if invalid_keys:
                # type: ignore
                log_warning(f"Invalid filter keys provided: {invalid_keys}. These filters will be ignored.")

                # Only use valid filters
                filters = valid_filters
                if not filters:
                    log_warning("No valid filters remain after validation. Search will proceed without filters.")

            if invalid_keys == [] and valid_filters == {}:
                log_warning("No valid filters provided. Search will proceed without filters.")
                filters = None

    if agent.knowledge_retriever is not None and callable(agent.knowledge_retriever):
        from inspect import signature

        try:
            sig = signature(agent.knowledge_retriever)
            knowledge_retriever_kwargs: Dict[str, Any] = {}
            if "agent" in sig.parameters:
                knowledge_retriever_kwargs = {"agent": agent}
            if "filters" in sig.parameters:
                knowledge_retriever_kwargs["filters"] = filters
            if "run_context" in sig.parameters:
                knowledge_retriever_kwargs["run_context"] = run_context
            elif "dependencies" in sig.parameters:
                # Backward compatibility: support dependencies parameter
                knowledge_retriever_kwargs["dependencies"] = dependencies
            knowledge_retriever_kwargs.update({"query": query, "num_documents": num_documents, **kwargs})
            # After the **kwargs merge so caller kwargs cannot override the run context owner
            knowledge_retriever_kwargs.update(
                get_user_id_kwarg(
                    agent.knowledge_retriever,
                    run_context.user_id if run_context else agent.user_id,
                )
            )
            return agent.knowledge_retriever(**knowledge_retriever_kwargs)
        except Exception as e:
            log_warning(f"Knowledge retriever failed: {str(e)}")
            raise e

    # Use knowledge protocol's retrieve method
    try:
        if resolved_knowledge is None:
            return None

        # Use protocol retrieve() method if available
        retrieve_fn = getattr(resolved_knowledge, "retrieve", None)
        if not callable(retrieve_fn):
            log_debug("Knowledge does not implement retrieve()")
            return None

        if num_documents is None:
            num_documents = getattr(resolved_knowledge, "max_results", 10)

        log_debug(f"Retrieving from knowledge base with filters: {filters}")
        retrieve_kwargs: Dict[str, Any] = {
            "query": query,
            "max_results": num_documents,
            "filters": filters,
        }
        retrieve_kwargs.update(get_user_id_kwarg(retrieve_fn, run_context.user_id if run_context else agent.user_id))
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
    agent: Agent,
    query: str,
    num_documents: Optional[int] = None,
    filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
    validate_filters: bool = False,
    run_context: Optional[RunContext] = None,
    run_response: Optional[RunOutput] = None,
    **kwargs: Any,
) -> Optional[List[Union[Dict[str, Any], str]]]:
    """Get relevant documents from knowledge base asynchronously."""
    from agno.knowledge.document import Document

    # Extract dependencies from run_context if available
    dependencies = run_context.dependencies if run_context else None

    resolved_knowledge = _get_resolved_knowledge(agent, run_context)

    if num_documents is None and resolved_knowledge is not None:
        num_documents = getattr(resolved_knowledge, "max_results", None)

    # Validate the filters against known valid filter keys
    if resolved_knowledge is not None and filters is not None:
        if validate_filters:
            avalidate_kwargs: Dict[str, Any] = {}
            avalidate_kwargs.update(
                get_user_id_kwarg(
                    resolved_knowledge.avalidate_filters, run_context.user_id if run_context else agent.user_id
                )  # type: ignore
            )
            valid_filters, invalid_keys = await resolved_knowledge.avalidate_filters(filters, **avalidate_kwargs)  # type: ignore

            # Warn about invalid filter keys
            if invalid_keys:  # type: ignore
                log_warning(f"Invalid filter keys provided: {invalid_keys}. These filters will be ignored.")

                # Only use valid filters
                filters = valid_filters
                if not filters:
                    log_warning("No valid filters remain after validation. Search will proceed without filters.")

            if invalid_keys == [] and valid_filters == {}:
                log_warning("No valid filters provided. Search will proceed without filters.")
                filters = None

    if agent.knowledge_retriever is not None and callable(agent.knowledge_retriever):
        from inspect import isawaitable, signature

        try:
            sig = signature(agent.knowledge_retriever)
            knowledge_retriever_kwargs: Dict[str, Any] = {}
            if "agent" in sig.parameters:
                knowledge_retriever_kwargs = {"agent": agent}
            if "filters" in sig.parameters:
                knowledge_retriever_kwargs["filters"] = filters
            if "run_context" in sig.parameters:
                knowledge_retriever_kwargs["run_context"] = run_context
            elif "dependencies" in sig.parameters:
                # Backward compatibility: support dependencies parameter
                knowledge_retriever_kwargs["dependencies"] = dependencies
            knowledge_retriever_kwargs.update({"query": query, "num_documents": num_documents, **kwargs})
            # After the **kwargs merge so caller kwargs cannot override the run context owner
            knowledge_retriever_kwargs.update(
                get_user_id_kwarg(
                    agent.knowledge_retriever,
                    run_context.user_id if run_context else agent.user_id,
                )
            )
            result = agent.knowledge_retriever(**knowledge_retriever_kwargs)

            if isawaitable(result):
                result = await result

            return result
        except Exception as e:
            log_warning(f"Knowledge retriever failed: {str(e)}")
            raise e

    # Use knowledge protocol's retrieve method
    try:
        if resolved_knowledge is None:
            return None

        # Use protocol aretrieve() or retrieve() method if available
        aretrieve_fn = getattr(resolved_knowledge, "aretrieve", None)
        retrieve_fn = getattr(resolved_knowledge, "retrieve", None)

        if not callable(aretrieve_fn) and not callable(retrieve_fn):
            log_debug("Knowledge does not implement retrieve()")
            return None

        if num_documents is None:
            num_documents = getattr(resolved_knowledge, "max_results", 10)

        log_debug(f"Retrieving from knowledge base with filters: {filters}")

        scope_user_id = run_context.user_id if run_context else agent.user_id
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
