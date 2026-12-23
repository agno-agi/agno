"""Tool resolution, formatting, and execution helpers for Agent."""

from __future__ import annotations

import asyncio
from collections import deque
from inspect import Parameter, signature
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncIterator,
    Callable,
    Dict,
    Iterator,
    List,
    Optional,
    Set,
    Union,
    cast,
)

if TYPE_CHECKING:
    from agno.agent.agent import Agent
    from agno.fs.toolkit import FileSystemTools
    from agno.offload.store import ResultStore

from pydantic.fields import FieldInfo

from agno.metrics import MessageMetrics
from agno.models.base import Model
from agno.models.message import Message
from agno.models.response import ModelResponse, ModelResponseEvent, ToolExecution
from agno.run import RunContext
from agno.run.agent import RunOutput, RunOutputEvent
from agno.run.messages import RunMessages
from agno.session import AgentSession
from agno.tools import Toolkit
from agno.tools._mocks import check_tools
from agno.tools.function import Function, entrypoint_accepts_media
from agno.tools.input_required import ToolResume, tool_resume
from agno.tools.toolkit import (
    ToolkitKey,
    _emits_toolkit_instructions,
    _group_source_toolkits,
    _toolkit_key,
)
from agno.utils.agent import (
    collect_joint_audios,
    collect_joint_files,
    collect_joint_images,
    collect_joint_videos,
)
from agno.utils.events import (
    create_tool_call_completed_event,
    create_tool_call_error_event,
    create_tool_call_started_event,
    handle_event,
)
from agno.utils.log import log_debug, log_warning


def _active_result_store(owner: Any) -> Optional["ResultStore"]:
    """The ResultStore of the Agent or Team this run belongs to, or None when offloading is off."""
    return getattr(owner, "_result_store", None)


def result_store_kwargs(owner: Any) -> Dict[str, Any]:
    """The ``result_store=`` kwarg for a model call, or nothing at all.

    With offloading off the kwarg is omitted entirely, so a Model subclass
    that overrides ``response`` with an older parameter list keeps working
    until its owner actually opts into offloading.
    """
    store = getattr(owner, "_result_store", None)
    return {"result_store": store} if store is not None else {}


def raise_if_async_tools(agent: Agent) -> None:
    """Raise an exception if any tools contain async functions."""
    if agent.tools is None:
        return

    # Skip check if tools is a callable factory (not yet resolved)
    if not isinstance(agent.tools, list):
        return

    from inspect import iscoroutinefunction

    for tool in agent.tools:
        if isinstance(tool, Toolkit):
            for func in tool.functions:
                if iscoroutinefunction(tool.functions[func].entrypoint):
                    raise Exception(
                        f"Async tool {tool.name} can't be used with synchronous agent.run() or agent.print_response(). "
                        "Use agent.arun() or agent.aprint_response() instead to use this tool."
                    )
        elif isinstance(tool, Function):
            if iscoroutinefunction(tool.entrypoint):
                raise Exception(
                    f"Async function {tool.name} can't be used with synchronous agent.run() or agent.print_response(). "
                    "Use agent.arun() or agent.aprint_response() instead to use this tool."
                )
        elif callable(tool):
            if iscoroutinefunction(tool):
                raise Exception(
                    f"Async function {tool.__name__} can't be used with synchronous agent.run() or agent.print_response(). "
                    "Use agent.arun() or agent.aprint_response() instead to use this tool."
                )


def _raise_if_async_tools_in_list(tools: list) -> None:
    """Raise if any tools in a concrete list are async."""
    from inspect import iscoroutinefunction

    for tool in tools:
        if isinstance(tool, Toolkit):
            for func in tool.functions:
                if iscoroutinefunction(tool.functions[func].entrypoint):
                    raise Exception(
                        f"Async tool {tool.name} can't be used with synchronous agent.run() or agent.print_response(). "
                        "Use agent.arun() or agent.aprint_response() instead to use this tool."
                    )
        elif isinstance(tool, Function):
            if iscoroutinefunction(tool.entrypoint):
                raise Exception(
                    f"Async function {tool.name} can't be used with synchronous agent.run() or agent.print_response(). "
                    "Use agent.arun() or agent.aprint_response() instead to use this tool."
                )
        elif callable(tool):
            if iscoroutinefunction(tool):
                raise Exception(
                    f"Async function {tool.__name__} can't be used with synchronous agent.run() or agent.print_response(). "
                    "Use agent.arun() or agent.aprint_response() instead to use this tool."
                )


def _namespace_filesystem_toolkit(toolkit: FileSystemTools, index: int) -> FileSystemTools:
    """Qualify each store's tools without mutating the supplied toolkit.

    Position distinguishes duplicate namespace labels. Truncation keeps built-in
    tool names within model providers' 64-character limit. A store's description
    follows its namespace on every tool, so the model can pick a store from the
    tool list alone. The description is shown as written: the tool names in it
    are not qualified.
    """
    import re

    namespace = toolkit.fs.namespace
    label = re.sub(r"[^a-zA-Z0-9_]", "_", namespace)[:24]
    return _prefixed_filesystem_toolkit(toolkit, f"fs_{index}_{label}", f"Filesystem namespace: {namespace!r}.")


def _prefixed_filesystem_toolkit(toolkit: FileSystemTools, prefix: str, header: str) -> FileSystemTools:
    """A copy of a store's toolkit with every tool named ``<prefix>_<tool>``.

    ``header`` opens each tool's description and the toolkit's instructions, followed by the
    store's description. The supplied toolkit is not changed.
    """
    import re
    from copy import copy

    from agno.tools.function import get_entrypoint_docstring

    renamed = copy(toolkit)
    renamed.name = prefix
    renamed.id = prefix
    names = {name: f"{prefix}_{name}" for name in toolkit.FULL_TOOLS}
    pattern = re.compile(r"\b(" + "|".join(names) + r")\b")

    def qualify(text: str) -> str:
        return pattern.sub(lambda match: names[match.group(0)], text)

    described = toolkit.description_line
    tool_header = f"{header} {described}" if described else header

    def rename_functions(functions: Dict[str, Function]) -> Dict[str, Function]:
        result: Dict[str, Function] = {}
        for name, function in functions.items():
            renamed_function = function._per_run_copy()
            renamed_function.name = names.get(name, f"{prefix}_{name}")
            description = function.description or (
                get_entrypoint_docstring(function.entrypoint) if function.entrypoint else ""
            )
            renamed_function.description = f"{tool_header}\n{qualify(description)}"
            renamed_function.source_toolkit = renamed
            result[renamed_function.name] = renamed_function
        return result

    renamed.functions = rename_functions(toolkit.functions)
    renamed.async_functions = rename_functions(toolkit.async_functions)
    if toolkit.instructions:
        guidance = toolkit.instructions
        lead = ""
        if described and guidance.startswith(f"{described}\n"):
            # The description leads the toolkit's instructions and is not qualified.
            lead = f"{described}\n"
            guidance = guidance[len(lead) :]
        renamed.instructions = f"{header}\n{lead}{qualify(guidance)}"
    return renamed


def _append_filesystem_tools(
    agent: Agent,
    agent_tools: List[Union[Toolkit, Callable, Function, Dict]],
) -> None:
    """Inject the managed filesystem toolkit into this run's resolved tools."""
    filesystem = agent.filesystem_instance
    if filesystem is None:
        return

    from agno.fs.toolkit import FileSystemTools

    if any(isinstance(tool, FileSystemTools) for tool in agent_tools):
        raise ValueError(
            "filesystem manages its own FileSystemTools. Remove the manually configured "
            "FileSystemTools or disable the filesystem setting."
        )
    # Each FileSystem carries its own tool options (read_only, allow_delete, include_tools).
    if isinstance(agent.filesystem, list):
        for index, store in enumerate(agent.filesystem, start=1):
            toolkit = store.tools(add_instructions=True)
            if len(agent.filesystem) > 1:
                toolkit = _namespace_filesystem_toolkit(toolkit, index)
            agent_tools.append(toolkit)
        return
    agent_tools.append(filesystem.tools(add_instructions=True))


def get_tools(
    agent: Agent,
    run_response: RunOutput,
    run_context: RunContext,
    session: AgentSession,
    user_id: Optional[str] = None,
) -> List[Union[Toolkit, Callable, Function, Dict]]:
    from agno.agent import _default_tools, _init
    from agno.utils.callables import (
        get_resolved_knowledge,
        get_resolved_tools,
        resolve_callable_knowledge,
        resolve_callable_tools,
    )

    agent_tools: List[Union[Toolkit, Callable, Function, Dict]] = []

    # Resolve callable factories
    resolve_callable_tools(agent, run_context)
    resolve_callable_knowledge(agent, run_context)

    resolved_tools = get_resolved_tools(agent, run_context)
    resolved_knowledge = get_resolved_knowledge(agent, run_context)

    # Append client_tools (e.g., AG-UI frontend tools) if present
    if run_context.client_tools:
        resolved_tools = list(resolved_tools or []) + list(run_context.client_tools)

    # Connect tools that require connection management
    _init.connect_connectable_tools(agent)

    # Add provided tools
    if resolved_tools is not None:
        # If not running in async mode, raise if any tool is async
        _raise_if_async_tools_in_list(resolved_tools)
        agent_tools.extend(resolved_tools)

    # Read-only search over history this session compacted away. Scoped to
    # this session's archive namespace, so one session can never read another's,
    # and for a team member to its own folds, never the leader's.
    from agno.agent._messages import search_tools

    agent_tools.extend(search_tools(agent, session, run_response))

    _append_filesystem_tools(agent, agent_tools)

    # Add tools for accessing memory
    if agent.read_chat_history:
        agent_tools.append(_default_tools.get_chat_history_function(agent, session=session))
    if agent.search_chat_history:
        agent_tools.append(_default_tools.search_chat_history_function(agent, session=session))
    if agent.read_tool_call_history:
        agent_tools.append(_default_tools.get_tool_call_history_function(agent, session=session))
    if agent.search_past_sessions:
        agent_tools.append(
            _default_tools.get_search_past_sessions_function(
                agent,
                num_past_sessions_to_search=agent.num_past_sessions_to_search,
                num_past_session_runs_in_search=agent.num_past_session_runs_in_search,
                user_id=user_id,
                current_session_id=session.session_id if session else None,
            )
        )
        agent_tools.append(
            _default_tools.get_read_past_session_function(
                agent,
                user_id=user_id,
            )
        )

    if agent.enable_agentic_memory:
        agent_tools.append(
            _default_tools.get_update_user_memory_function(
                agent, user_id=user_id, run_response=run_response, async_mode=False
            )
        )

    # Read-back tools for offloaded results
    if agent._result_store is not None:
        from agno.offload.tools import get_read_result_function, get_search_result_function

        agent_tools.append(get_read_result_function(agent, run_context=run_context, async_mode=False))
        agent_tools.append(get_search_result_function(agent, run_context=run_context, async_mode=False))

    # Add learning machine tools
    if agent._learning is not None:
        learning_tools = agent._learning.get_tools(
            user_id=user_id,
            session_id=session.session_id if session else None,
            agent_id=agent.id,
            run_context=run_context,
            run_metrics=run_response.metrics,
        )
        agent_tools.extend(learning_tools)

    if agent.enable_agentic_state:
        agent_tools.append(
            Function(
                name="update_session_state",
                entrypoint=_default_tools.make_update_session_state_entrypoint(agent),
            )
        )

    # Add tools for accessing knowledge
    # Single unified path through get_relevant_docs_from_knowledge(),
    # which checks knowledge_retriever first, then falls back to knowledge.search().
    if (resolved_knowledge is not None or agent.knowledge_retriever is not None) and agent.search_knowledge:
        agent_tools.append(
            _default_tools.create_knowledge_search_tool(
                agent,
                run_response=run_response,
                run_context=run_context,
                knowledge_filters=run_context.knowledge_filters,
                enable_agentic_filters=agent.enable_agentic_knowledge_filters,
                async_mode=False,
            )
        )

    if resolved_knowledge is not None and agent.update_knowledge:
        agent_tools.append(_default_tools.create_add_to_knowledge_tool(agent, run_context=run_context))

    # Add tools for accessing skills
    if agent.skills is not None:
        agent_tools.extend(agent.skills.get_tools())

    return agent_tools


async def aget_tools(
    agent: Agent,
    run_response: RunOutput,
    run_context: RunContext,
    session: AgentSession,
    user_id: Optional[str] = None,
    check_mcp_tools: bool = True,
) -> List[Union[Toolkit, Callable, Function, Dict]]:
    from agno.agent import _default_tools, _init
    from agno.utils.callables import (
        aresolve_callable_knowledge,
        aresolve_callable_tools,
        get_resolved_knowledge,
        get_resolved_tools,
    )

    agent_tools: List[Union[Toolkit, Callable, Function, Dict]] = []

    # Resolve callable factories
    await aresolve_callable_tools(agent, run_context)
    await aresolve_callable_knowledge(agent, run_context)

    resolved_tools = get_resolved_tools(agent, run_context)
    resolved_knowledge = get_resolved_knowledge(agent, run_context)

    # Append client_tools (e.g., AG-UI frontend tools) if present
    if run_context.client_tools:
        resolved_tools = list(resolved_tools or []) + list(run_context.client_tools)

    # Connect tools that require connection management
    _init.connect_connectable_tools(agent)

    # Connect MCP tools
    await _init.connect_mcp_tools(agent)

    # Add provided tools
    if resolved_tools is not None:
        for tool in resolved_tools:
            # Alternate method of using isinstance(tool, MCPTools) to avoid imports
            is_mcp_tool = hasattr(type(tool), "__mro__") and any(c.__name__ == "MCPTools" for c in type(tool).__mro__)

            if is_mcp_tool:
                if tool.refresh_connection:  # type: ignore
                    try:
                        is_alive = await tool.is_alive()  # type: ignore
                        if not is_alive:
                            await tool.connect(force=True)  # type: ignore
                        else:
                            await tool.build_tools()  # type: ignore
                    except Exception as e:
                        log_warning(f"Failed to refresh MCP tool {str(tool)}: {str(e)}")
                        continue

                # Only add the tool if it successfully connected and built its tools
                if check_mcp_tools and not tool.initialized:  # type: ignore
                    continue

            # Add the tool (MCP tools that passed checks, or any non-MCP tool)
            agent_tools.append(tool)

    # Read-only search over history this session compacted away. Scoped to
    # this session's archive namespace, so one session can never read another's,
    # and for a team member to its own folds, never the leader's.
    from agno.agent._messages import search_tools

    agent_tools.extend(search_tools(agent, session, run_response))

    _append_filesystem_tools(agent, agent_tools)

    # Add tools for accessing memory
    if agent.read_chat_history:
        agent_tools.append(_default_tools.get_chat_history_function(agent, session=session))
    if agent.search_chat_history:
        agent_tools.append(_default_tools.search_chat_history_function(agent, session=session))
    if agent.read_tool_call_history:
        agent_tools.append(_default_tools.get_tool_call_history_function(agent, session=session))
    if agent.search_past_sessions:
        agent_tools.append(
            await _default_tools.aget_search_past_sessions_function(
                agent,
                num_past_sessions_to_search=agent.num_past_sessions_to_search,
                num_past_session_runs_in_search=agent.num_past_session_runs_in_search,
                user_id=user_id,
                current_session_id=session.session_id if session else None,
            )
        )
        agent_tools.append(
            await _default_tools.aget_read_past_session_function(
                agent,
                user_id=user_id,
            )
        )

    if agent.enable_agentic_memory:
        agent_tools.append(
            _default_tools.get_update_user_memory_function(
                agent, user_id=user_id, run_response=run_response, async_mode=True
            )
        )

    # Read-back tools for offloaded results
    if agent._result_store is not None:
        from agno.offload.tools import get_read_result_function, get_search_result_function

        agent_tools.append(get_read_result_function(agent, run_context=run_context, async_mode=True))
        agent_tools.append(get_search_result_function(agent, run_context=run_context, async_mode=True))

    # Add learning machine tools (async)
    if agent._learning is not None:
        learning_tools = await agent._learning.aget_tools(
            user_id=user_id,
            session_id=session.session_id if session else None,
            agent_id=agent.id,
            run_context=run_context,
            run_metrics=run_response.metrics,
        )
        agent_tools.extend(learning_tools)

    if agent.enable_agentic_state:
        agent_tools.append(
            Function(
                name="update_session_state",
                entrypoint=_default_tools.make_update_session_state_entrypoint(agent),
            )
        )

    # Add tools for accessing knowledge
    # Single unified path through aget_relevant_docs_from_knowledge(),
    # which checks knowledge_retriever first, then falls back to knowledge.search().
    if (resolved_knowledge is not None or agent.knowledge_retriever is not None) and agent.search_knowledge:
        agent_tools.append(
            _default_tools.create_knowledge_search_tool(
                agent,
                run_response=run_response,
                run_context=run_context,
                knowledge_filters=run_context.knowledge_filters,
                enable_agentic_filters=agent.enable_agentic_knowledge_filters,
                async_mode=True,
            )
        )

    if resolved_knowledge is not None and agent.update_knowledge:
        agent_tools.append(_default_tools.create_add_to_knowledge_tool(agent, run_context=run_context))

    # Add tools for accessing skills
    if agent.skills is not None:
        agent_tools.extend(agent.skills.get_tools())

    return agent_tools


def parse_tools(
    agent: Agent,
    tools: List[Union[Toolkit, Callable, Function, Dict]],
    model: Model,
    run_context: Optional[RunContext] = None,
    async_mode: bool = False,
) -> List[Union[Function, dict]]:
    _function_names: List[str] = []
    _functions: List[Union[Function, dict]] = []
    _toolkit_instruction_keys: Set[ToolkitKey] = set()
    _source_toolkit_last_index, _source_toolkit_members, _toolkit_keys = _group_source_toolkits(tools)
    agent._tool_instructions = []

    def toolkit_key(toolkit: Toolkit) -> ToolkitKey:
        # The key folds the toolkit's whole function surface; memoized so one
        # collection pass computes it once per toolkit, not once per member.
        key = _toolkit_keys.get(id(toolkit))
        if key is None:
            key = _toolkit_keys[id(toolkit)] = _toolkit_key(toolkit)
        return key

    def add_toolkit_instructions(toolkit: Toolkit) -> None:
        key = toolkit_key(toolkit)
        if key in _toolkit_instruction_keys:
            return
        if toolkit.add_instructions and toolkit.instructions is not None:
            if agent._tool_instructions is None:
                agent._tool_instructions = []
            agent._tool_instructions.append(toolkit.instructions)
            _toolkit_instruction_keys.add(key)

    def emits_toolkit_instructions(source_toolkit: Toolkit, index: int) -> bool:
        return _emits_toolkit_instructions(
            source_toolkit,
            index,
            key=toolkit_key(source_toolkit),
            last_index=_source_toolkit_last_index,
            members=_source_toolkit_members,
            async_mode=async_mode,
        )

    # Get output_schema from run_context
    output_schema = run_context.output_schema if run_context else None

    # Check if we need strict mode for the functions for the model
    strict = False
    if (
        output_schema is not None
        and agent.parser_model is None
        and (agent.structured_outputs or (not agent.use_json_mode))
        and model.supports_native_structured_outputs
    ):
        strict = True

    for tool_index, tool in enumerate(tools):
        # ComponentTool markers are rejected at the API boundary (Agent __init__ /
        # set_tools / add_tool), so anything reaching here is already a real tool -- no
        # per-run guard, which would tax every run to catch a case the entry points own.
        if isinstance(tool, Dict):
            # If a dict is passed, it is a builtin tool
            # that is run by the model provider and not the Agent
            _functions.append(tool)
            log_debug(f"Included builtin tool {tool}")

        elif isinstance(tool, Toolkit):
            # For each function in the toolkit and process entrypoint
            toolkit_functions = tool.get_async_functions() if async_mode else tool.get_functions()
            for name, _func in toolkit_functions.items():
                if name in _function_names:
                    log_warning(
                        f"Duplicate tool name '{name}' from toolkit '{tool.name}' "
                        f"already registered on agent; skipping the duplicate."
                    )
                    continue
                _function_names.append(name)
                _func = _func._per_run_copy()
                if isinstance(tool.name, str) and tool.name:
                    _func.owning_toolkit = tool.recorded_name
                _func._agent = agent
                if agent._team is not None:
                    _func._team = agent._team
                # Respect the function's explicit strict setting if set
                effective_strict = strict if _func.strict is None else _func.strict
                _func.process_entrypoint(strict=effective_strict)
                if strict and _func.strict is None:
                    _func.strict = True
                if agent.tool_hooks is not None:
                    _func.tool_hooks = agent.tool_hooks
                _functions.append(_func)
                log_debug(f"Added tool {name} from {tool.name}")

                # Add per-function instructions
                if _func.add_instructions and _func.instructions is not None:
                    agent._tool_instructions.append(_func.instructions)

            # Add instructions from the toolkit
            add_toolkit_instructions(tool)

        elif isinstance(tool, Function):
            source_toolkit = tool.source_toolkit if isinstance(tool.source_toolkit, Toolkit) else None
            emit_toolkit_instructions = source_toolkit is not None and emits_toolkit_instructions(
                source_toolkit, tool_index
            )
            if tool.name in _function_names:
                log_warning(f"Duplicate tool name '{tool.name}' already registered on agent; skipping the duplicate.")
                if emit_toolkit_instructions and source_toolkit is not None:
                    add_toolkit_instructions(source_toolkit)
                continue
            _function_names.append(tool.name)

            tool = tool._per_run_copy()
            # The saved toolkit name can be stale (renamed, or an MCP default name
            # holding the old command's arguments): record the live toolkit's name,
            # and no name when no live toolkit runs the function
            tool.owning_toolkit = tool.bound_toolkit.recorded_name if isinstance(tool.bound_toolkit, Toolkit) else None
            # Respect the function's explicit strict setting if set
            effective_strict = strict if tool.strict is None else tool.strict
            tool.process_entrypoint(strict=effective_strict)

            tool._agent = agent
            if agent._team is not None:
                tool._team = agent._team
            if strict and tool.strict is None:
                tool.strict = True
            if agent.tool_hooks is not None:
                tool.tool_hooks = agent.tool_hooks
            _functions.append(tool)
            log_debug(f"Added tool {tool.name}")

            # Add instructions from the Function
            if tool.add_instructions and tool.instructions is not None:
                agent._tool_instructions.append(tool.instructions)

            # DB-loaded toolkit members are bare Functions. Their live owning
            # Toolkit is restored by Registry.rehydrate_function; add its
            # guidance after all its member Functions, matching live Toolkit
            # instruction order, and only once.
            if emit_toolkit_instructions and source_toolkit is not None:
                add_toolkit_instructions(source_toolkit)

        elif callable(tool):
            try:
                function_name = tool.__name__

                if function_name in _function_names:
                    log_warning(
                        f"Duplicate tool name '{function_name}' already registered on agent; skipping the duplicate."
                    )
                    continue
                _function_names.append(function_name)

                # from_callable caches the derivation and returns an isolated
                # per-run copy, so no further copy is needed before mutating it.
                _func = Function.from_callable(tool, strict=strict)
                # Detect @approval sentinel on raw callable
                _approval_type = getattr(tool, "_agno_approval_type", None)
                if _approval_type is not None:
                    _func.approval_type = _approval_type
                    if _approval_type == "required" and not any(
                        [_func.requires_user_input, _func.requires_confirmation, _func.external_execution]
                    ):
                        _func.requires_confirmation = True
                    elif _approval_type == "audit" and not any(
                        [_func.requires_user_input, _func.requires_confirmation, _func.external_execution]
                    ):
                        raise ValueError(
                            "@approval(type='audit') requires at least one HITL flag "
                            "('requires_confirmation', 'requires_user_input', or 'external_execution') "
                            "to be set on @tool()."
                        )
                _func._agent = agent
                if agent._team is not None:
                    _func._team = agent._team
                if strict:
                    _func.strict = True
                if agent.tool_hooks is not None:
                    _func.tool_hooks = agent.tool_hooks
                _functions.append(_func)
                log_debug(f"Added tool {_func.name}")
            except Exception as e:
                log_warning(f"Could not add tool {tool}: {str(e)}")

    return _functions


def determine_tools_for_model(
    agent: Agent,
    model: Model,
    processed_tools: List[Union[Toolkit, Callable, Function, Dict]],
    run_response: RunOutput,
    run_context: RunContext,
    session: AgentSession,
    async_mode: bool = False,
) -> List[Union[Function, dict]]:
    _functions: List[Union[Function, dict]] = []

    # Get Agent tools
    if processed_tools is not None and len(processed_tools) > 0:
        log_debug("Processing tools for model")
        _functions = parse_tools(
            agent, tools=processed_tools, model=model, run_context=run_context, async_mode=async_mode
        )

    check_tools(_functions)

    # Update the session state for the functions
    if _functions or agent.context is not None:
        run_context._bind_references(run_response)
    if _functions:
        # Check if any functions need media before collecting
        needs_media = any(
            entrypoint_accepts_media(func.entrypoint)
            for func in _functions
            if isinstance(func, Function) and func.entrypoint is not None
        )

        # Only collect media if functions actually need them
        joint_images = collect_joint_images(run_response.input, session) if needs_media else None
        joint_files = collect_joint_files(run_response.input) if needs_media else None
        joint_audios = collect_joint_audios(run_response.input, session) if needs_media else None
        joint_videos = collect_joint_videos(run_response.input, session) if needs_media else None

        for func in _functions:  # type: ignore
            if isinstance(func, Function):
                func._run_context = run_context
                func._images = joint_images
                func._files = joint_files
                func._audios = joint_audios
                func._videos = joint_videos

    return _functions


# ---------------------------------------------------------------------------
# Tool Execution
# ---------------------------------------------------------------------------


def _offload_continue_result(agent: Any, run_response: Optional[RunOutput], tool: ToolExecution, content: str) -> str:
    """The tool message content for a result produced on a continue-run path.

    A result that arrives after a pause (external execution, user input, user
    feedback) is a tool result like any other: an oversized one is stored and
    the message holds the envelope. A result that ends the run stays inline,
    since it is the answer the caller receives.
    """
    result_store = _active_result_store(agent)
    if (
        result_store is None
        or run_response is None
        or run_response.session_id is None
        or run_response.run_id is None
        or tool.tool_call_error
        or tool.stop_after_tool_call
        or not result_store.should_offload(tool.tool_name, content)
    ):
        return content
    return result_store.offload_for_model(
        session_id=run_response.session_id,
        run_id=run_response.run_id,
        tool_call_id=tool.tool_call_id or tool.tool_name or "continue",
        tool_name=tool.tool_name or "continue",
        tool_args=tool.tool_args,
        output=content,
        user_id=run_response.user_id,
        shared=getattr(agent, "members", None) is not None,
    )


def handle_external_execution_update(
    agent: Agent,
    run_messages: RunMessages,
    tool: ToolExecution,
    run_response: Optional[RunOutput] = None,
):
    agent.model = cast(Model, agent.model)

    if tool.result is not None:
        for msg in run_messages.messages:
            # Skip if the message is already in the run_messages
            if msg.tool_call_id == tool.tool_call_id:
                break
        else:
            # Only text is offloaded. A list result is structured content the
            # model must receive as it is. The ToolExecution carries the
            # envelope too, so the persisted session row stays small.
            if isinstance(tool.result, str):
                tool.result = _offload_continue_result(agent, run_response, tool, tool.result)
            run_messages.messages.append(
                Message(
                    role=agent.model.tool_message_role,
                    content=tool.result,
                    tool_call_id=tool.tool_call_id,
                    tool_name=tool.tool_name,
                    tool_args=tool.tool_args,
                    tool_call_error=tool.tool_call_error,
                    stop_after_tool_call=tool.stop_after_tool_call,
                )
            )
        tool.external_execution_required = False
    else:
        raise ValueError(f"Tool {tool.tool_name} requires external execution, cannot continue run")


def _unresolved_user_input_fields(
    tool: ToolExecution, functions: Optional[Dict[str, Function]] = None
) -> List[str]:
    """Names of user-only fields that still have no value.

    Fields the developer reserved for the user (``user_input_fields``) must be
    supplied by the application after the run pauses. Model-supplied values are
    never copied into those fields, so a missing value means the requirement is
    still unresolved and the tool must not run with it.
    """
    function = (functions or {}).get(tool.tool_name or "") if tool.tool_name else None
    schema = tool.user_input_schema or []
    if function is None:
        # The function is unavailable: fall back to requiring every field in
        # the schema, so nothing unresolved can run.
        return [field.name for field in schema if field.value is None and field.name]
    # The required names come from the Function, never from the incoming
    # schema: the schema round-trips through the client, so a field removed
    # from it (or left without a value) is still unresolved. Checking only
    # the fields present in the schema would let a tampered document drop a
    # user-only field and run the tool with whatever value was left behind.
    user_only_fields = function.user_only_field_names()
    if not user_only_fields:
        # No user-only fields resolved (e.g. the entrypoint was never
        # processed): fall back to requiring every field in the schema.
        return [field.name for field in schema if field.value is None and field.name]
    answered = {field.name for field in schema if field.name and field.value is not None}
    return sorted(name for name in user_only_fields if name not in answered)


def handle_user_input_update(agent: Agent, tool: ToolExecution):
    for field in tool.user_input_schema or []:
        if not tool.tool_args:
            tool.tool_args = {}
        tool.tool_args[field.name] = field.value


def refuse_blank_answer(
    agent: Agent, run_messages: RunMessages, tool: ToolExecution, functions: Optional[Dict[str, Function]] = None
) -> bool:
    """Refuse a user-input tool call whose required field a person left blank or None, instead of running it.

    A parameter with a default in the tool's signature is optional: every user-input field is marked required,
    so the signature decides. tool_args holds what the model supplied. A blank value the model supplied is its
    own argument and is kept; a person clearing a value the model prefilled is refused like any other blank answer.
    """

    def is_blank(value: Any) -> bool:
        return isinstance(value, str) and not value.strip()

    function = (functions or {}).get(tool.tool_name or "")
    try:
        parameters = signature(function.entrypoint).parameters if function and function.entrypoint else {}
    except (TypeError, ValueError):
        parameters = {}
    # A pydantic Field default without a value (Field(...), Field(description=...)) keeps the parameter required.
    optional = {
        name
        for name, parameter in parameters.items()
        if parameter.default is not Parameter.empty
        and not (isinstance(parameter.default, FieldInfo) and parameter.default.is_required())
    }
    model_args = tool.tool_args or {}
    blank = [
        field.name
        for field in tool.user_input_schema or []
        if field.required
        and field.name not in optional
        and (field.value is None or is_blank(field.value))
        and not is_blank(model_args.get(field.name))
    ]
    if not blank:
        return False
    tool.confirmation_note = f"Required input was left blank: {', '.join(blank)}"
    reject_tool_call(agent, run_messages, tool, functions=functions)
    tool.requires_user_input = False
    tool.answered = True
    tool.confirmed = False
    tool.tool_call_error = True
    return True


def handle_get_user_input_tool_update(
    agent: Agent, run_messages: RunMessages, tool: ToolExecution, run_response: Optional[RunOutput] = None
):
    import json

    agent.model = cast(Model, agent.model)
    # Skipping tool without user_input_schema so that tool_call_id is not repeated
    if not hasattr(tool, "user_input_schema") or not tool.user_input_schema:
        return
    user_input_result = [
        {"name": user_input_field.name, "value": user_input_field.value}
        for user_input_field in tool.user_input_schema or []
    ]
    content = f"User inputs retrieved: {json.dumps(user_input_result, ensure_ascii=False)}"
    # Add the tool call result to the run_messages
    run_messages.messages.append(
        Message(
            role=agent.model.tool_message_role,
            content=_offload_continue_result(agent, run_response, tool, content),
            tool_call_id=tool.tool_call_id,
            tool_name=tool.tool_name,
            tool_args=tool.tool_args,
            metrics=MessageMetrics(duration=0),
        )
    )


def handle_ask_user_tool_update(
    agent: Agent, run_messages: RunMessages, tool: ToolExecution, run_response: Optional[RunOutput] = None
):
    import json

    agent.model = cast(Model, agent.model)
    if not hasattr(tool, "user_feedback_schema") or not tool.user_feedback_schema:
        return
    feedback_result = [
        {"question": q.question, "selected": q.selected_options or []} for q in tool.user_feedback_schema
    ]
    content = f"User feedback received: {json.dumps(feedback_result, ensure_ascii=False)}"
    run_messages.messages.append(
        Message(
            role=agent.model.tool_message_role,
            content=_offload_continue_result(agent, run_response, tool, content),
            tool_call_id=tool.tool_call_id,
            tool_name=tool.tool_name,
            tool_args=tool.tool_args,
            metrics=MessageMetrics(duration=0),
        )
    )


def _maybe_create_audit_approval(
    agent: "Agent", tool_execution: ToolExecution, run_response: RunOutput, status: str
) -> None:
    """Create an audit approval record if the tool has approval_type='audit'."""
    if getattr(tool_execution, "approval_type", None) == "audit":
        from agno.run.approval import create_audit_approval

        create_audit_approval(
            db=agent.db,
            tool_execution=tool_execution,
            run_response=run_response,
            status=status,
            agent_id=agent.id,
            agent_name=agent.name,
        )


async def _amaybe_create_audit_approval(
    agent: "Agent", tool_execution: ToolExecution, run_response: RunOutput, status: str
) -> None:
    """Async: create an audit approval record if the tool has approval_type='audit'."""
    if getattr(tool_execution, "approval_type", None) == "audit":
        from agno.run.approval import acreate_audit_approval

        await acreate_audit_approval(
            db=agent.db,
            tool_execution=tool_execution,
            run_response=run_response,
            status=status,
            agent_id=agent.id,
            agent_name=agent.name,
        )


def run_tool(
    agent: Agent,
    run_response: RunOutput,
    run_messages: RunMessages,
    tool: ToolExecution,
    functions: Optional[Dict[str, Function]] = None,
    stream_events: bool = False,
    team_mode: bool = False,
) -> Iterator[RunOutputEvent]:
    from agno.run.agent import CustomEvent

    # team_mode=True when called from team continue path with a TeamRunOutput.
    # Team-level tools need team event creators since TeamRunOutput has team_id, not agent_id.
    if team_mode:
        from agno.utils.events import (
            create_team_tool_call_completed_event,
            create_team_tool_call_error_event,
            create_team_tool_call_started_event,
        )

    agent.model = cast(Model, agent.model)
    # Execute the tool
    function_call = agent.model.get_function_call_to_run_from_tool_execution(tool, functions)
    function_call_results: List[Message] = []

    for call_result in agent.model.run_function_call(
        function_call=function_call,
        function_call_results=function_call_results,
        result_store=_active_result_store(agent),
    ):
        if isinstance(call_result, ModelResponse):
            if call_result.event == ModelResponseEvent.tool_call_started.value:
                if stream_events:
                    if team_mode:
                        yield handle_event(  # type: ignore
                            create_team_tool_call_started_event(from_run_response=run_response, tool=tool),  # type: ignore
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )
                    else:
                        yield handle_event(  # type: ignore
                            create_tool_call_started_event(from_run_response=run_response, tool=tool),
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )

            if call_result.event == ModelResponseEvent.tool_call_completed.value and call_result.tool_executions:
                tool_execution = call_result.tool_executions[0]
                tool.result = tool_execution.result
                tool.tool_call_error = tool_execution.tool_call_error
                tool.metrics = tool_execution.metrics
                if stream_events:
                    if team_mode:
                        yield handle_event(  # type: ignore
                            create_team_tool_call_completed_event(
                                from_run_response=run_response,  # type: ignore[arg-type]
                                tool=tool,
                                content=call_result.content,  # type: ignore
                            ),
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )
                        if tool.tool_call_error:
                            yield handle_event(  # type: ignore
                                create_team_tool_call_error_event(
                                    from_run_response=run_response,  # type: ignore[arg-type]
                                    tool=tool,
                                    error=str(tool.result),  # type: ignore
                                ),
                                run_response,
                                events_to_skip=agent.events_to_skip,  # type: ignore
                                store_events=agent.store_events,
                            )
                    else:
                        yield handle_event(  # type: ignore
                            create_tool_call_completed_event(
                                from_run_response=run_response, tool=tool, content=call_result.content
                            ),
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )
                        if tool.tool_call_error:
                            yield handle_event(  # type: ignore
                                create_tool_call_error_event(
                                    from_run_response=run_response, tool=tool, error=str(tool.result)
                                ),
                                run_response,
                                events_to_skip=agent.events_to_skip,  # type: ignore
                                store_events=agent.store_events,
                            )
        # Yield CustomEvent instances from sync tool generators
        elif isinstance(call_result, CustomEvent):
            if stream_events:
                yield call_result  # type: ignore

    if len(function_call_results) > 0:
        run_messages.messages.extend(function_call_results)


def reject_tool_call(
    agent: Agent, run_messages: RunMessages, tool: ToolExecution, functions: Optional[Dict[str, Function]] = None
):
    agent.model = cast(Model, agent.model)
    function_call = agent.model.get_function_call_to_run_from_tool_execution(tool, functions)
    function_call.error = tool.confirmation_note or "Function call was rejected by the user"
    function_call_result = agent.model.create_function_call_result(
        function_call=function_call,
        success=False,
    )
    run_messages.messages.append(function_call_result)


async def arun_tool(
    agent: Agent,
    run_response: RunOutput,
    run_messages: RunMessages,
    tool: ToolExecution,
    functions: Optional[Dict[str, Function]] = None,
    stream_events: bool = False,
    team_mode: bool = False,
) -> AsyncIterator[RunOutputEvent]:
    from agno.run.agent import CustomEvent

    # team_mode=True when called from team continue path with a TeamRunOutput.
    if team_mode:
        from agno.utils.events import (
            create_team_tool_call_completed_event,
            create_team_tool_call_error_event,
            create_team_tool_call_started_event,
        )

    agent.model = cast(Model, agent.model)

    # Execute the tool
    function_call = agent.model.get_function_call_to_run_from_tool_execution(tool, functions)
    function_call_results: List[Message] = []

    async for call_result in agent.model.arun_function_calls(
        function_calls=[function_call],
        function_call_results=function_call_results,
        skip_pause_check=True,
        result_store=_active_result_store(agent),
    ):
        if isinstance(call_result, ModelResponse):
            if call_result.event == ModelResponseEvent.tool_call_started.value:
                if stream_events:
                    if team_mode:
                        yield handle_event(  # type: ignore
                            create_team_tool_call_started_event(from_run_response=run_response, tool=tool),  # type: ignore
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )
                    else:
                        yield handle_event(  # type: ignore
                            create_tool_call_started_event(from_run_response=run_response, tool=tool),
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )
            if call_result.event == ModelResponseEvent.tool_call_paused.value and call_result.tool_executions:
                # A resumed tool asked again: the call stays paused with the new questions
                paused_tool = call_result.tool_executions[0]
                tool.requires_user_input = paused_tool.requires_user_input
                tool.answered = None
                # A new question: a decline of the last one does not carry over
                tool.confirmed = None
                tool.confirmation_note = None
                tool.user_input_schema = paused_tool.user_input_schema
                tool.requires_url_action = paused_tool.requires_url_action
                tool.url_requests = paused_tool.url_requests
                tool.resume_state = paused_tool.resume_state
                tool.pause_source = paused_tool.pause_source
                tool.pause_id = paused_tool.pause_id
            if call_result.event == ModelResponseEvent.tool_call_completed.value and call_result.tool_executions:
                tool_execution = call_result.tool_executions[0]
                tool.result = tool_execution.result
                tool.tool_call_error = tool_execution.tool_call_error
                tool.metrics = tool_execution.metrics
                if stream_events:
                    if team_mode:
                        yield handle_event(  # type: ignore
                            create_team_tool_call_completed_event(
                                from_run_response=run_response,  # type: ignore[arg-type]
                                tool=tool,
                                content=call_result.content,  # type: ignore
                            ),
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )
                        if tool.tool_call_error:
                            yield handle_event(  # type: ignore
                                create_team_tool_call_error_event(
                                    from_run_response=run_response,  # type: ignore[arg-type]
                                    tool=tool,
                                    error=str(tool.result),  # type: ignore
                                ),
                                run_response,
                                events_to_skip=agent.events_to_skip,  # type: ignore
                                store_events=agent.store_events,
                            )
                    else:
                        yield handle_event(  # type: ignore
                            create_tool_call_completed_event(
                                from_run_response=run_response, tool=tool, content=call_result.content
                            ),
                            run_response,
                            events_to_skip=agent.events_to_skip,  # type: ignore
                            store_events=agent.store_events,
                        )
                        if tool.tool_call_error:
                            yield handle_event(  # type: ignore
                                create_tool_call_error_event(
                                    from_run_response=run_response, tool=tool, error=str(tool.result)
                                ),
                                run_response,
                                events_to_skip=agent.events_to_skip,  # type: ignore
                                store_events=agent.store_events,
                            )
        # Yield CustomEvent instances from async tool generators
        elif isinstance(call_result, CustomEvent):
            if stream_events:
                yield call_result  # type: ignore

    if len(function_call_results) > 0:
        run_messages.messages.extend(function_call_results)


async def aresume_paused_tool(
    agent: Agent,
    run_response: RunOutput,
    run_messages: RunMessages,
    tool: ToolExecution,
    functions: Optional[Dict[str, Function]] = None,
    stream_events: bool = False,
    team_mode: bool = False,
) -> AsyncIterator[RunOutputEvent]:
    """Resume a tool that paused mid-call, handing it its stored record and the user's answers.

    team_mode=True when a team resumes its own tool: ``agent`` and ``run_response`` are then the team's.
    """
    from copy import deepcopy

    from agno.run.requirement import RunRequirement

    if tool.requires_url_action:
        answers: Dict[str, Any] = {"action": "accept" if tool.confirmed is True else None}
    else:
        answers = {field.name: field.value for field in tool.user_input_schema or []}
    asked = tool.resume_state
    # The question as asked and answered: the tool's own fields are replaced if it asks again
    answered_requirement = next((req for req in run_response.requirements or [] if req.tool_execution is tool), None)
    answered_tool = deepcopy(tool)
    answered_tool.answered = True
    answered_tool.resume_state = None
    token = tool_resume.set(ToolResume(state=asked or {}, answers=answers, declined=tool.confirmed is False))
    try:
        async for event in arun_tool(
            agent,
            run_response,
            run_messages,
            tool,
            functions=functions,
            stream_events=stream_events,
            team_mode=team_mode,
        ):
            yield event
    finally:
        tool_resume.reset(token)

    if tool.resume_state is not asked:
        if tool.resume_state == asked:
            # The same question again, an answer missing or rejected: it keeps its id and adds no history
            run_response.requirements = [
                req for req in run_response.requirements or [] if req.tool_execution is not tool
            ] + [
                RunRequirement(
                    tool_execution=tool,
                    id=answered_requirement.id if answered_requirement is not None else None,
                    created_at=answered_requirement.created_at if answered_requirement is not None else None,
                )
            ]
            return
        # A new question: the answered one stays, resolved under its own id, and the new one is added
        answered_record = RunRequirement(
            tool_execution=answered_tool,
            id=answered_requirement.id if answered_requirement is not None else None,
            created_at=answered_requirement.created_at if answered_requirement is not None else None,
        )
        kept = [
            req
            for req in run_response.requirements or []
            if req.tool_execution is not tool
            and not (
                req.tool_execution is not None
                and req.tool_execution.tool_call_id == tool.tool_call_id
                and req.tool_execution.tool_name == tool.tool_name
                and not req.is_resolved()
            )
        ]
        run_response.requirements = kept + [answered_record, RunRequirement(tool_execution=tool)]
        return
    tool.requires_user_input = False
    tool.requires_url_action = False
    tool.answered = True
    tool.resume_state = None


def _refuse_mid_call_pause(run_response: RunOutput) -> None:
    """Refuse a sync continue of a call paused mid-call, before any tool runs: only acontinue_run can resume it."""
    for _t in run_response.tools or []:
        if (_t.requires_user_input is True or _t.requires_url_action is True) and _t.resume_state is not None:
            raise ValueError(f"Tool {_t.tool_name} paused mid-call; continue the run with acontinue_run")


def handle_tool_call_updates(
    agent: Agent, run_response: RunOutput, run_messages: RunMessages, tools: List[Union[Function, dict]]
):
    agent.model = cast(Model, agent.model)
    _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)}

    _refuse_mid_call_pause(run_response)
    for _t in run_response.tools or []:
        # Case 1: Handle confirmed tools and execute them
        if _t.requires_confirmation is not None and _t.requires_confirmation is True and _functions:
            # Tool is confirmed and hasn't been run before
            if _t.confirmed is not None and _t.confirmed is True and _t.result is None:
                # Consume the generator without yielding
                deque(run_tool(agent, run_response, run_messages, _t, functions=_functions), maxlen=0)
            else:
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.confirmed = False
                _t.confirmation_note = _t.confirmation_note or "Tool call was rejected"
                _t.tool_call_error = True
            _maybe_create_audit_approval(agent, _t, run_response, "approved" if _t.confirmed is True else "rejected")
            _t.requires_confirmation = False

        # Case 2: Handle external execution required tools
        elif _t.external_execution_required is not None and _t.external_execution_required is True:
            handle_external_execution_update(agent, run_messages=run_messages, tool=_t, run_response=run_response)
            _maybe_create_audit_approval(agent, _t, run_response, "approved")

        # Case 3a: Agentic user input required
        elif _t.tool_name == "get_user_input" and _t.requires_user_input is not None and _t.requires_user_input is True:
            handle_get_user_input_tool_update(agent, run_messages=run_messages, tool=_t, run_response=run_response)
            _t.requires_user_input = False
            _t.answered = True

        # Case 3b: User feedback (ask_user) required
        elif _t.tool_name == "ask_user" and _t.requires_user_input is not None and _t.requires_user_input is True:
            handle_ask_user_tool_update(agent, run_messages=run_messages, tool=_t, run_response=run_response)
            _t.requires_user_input = False
            _t.answered = True

        # A required field answered with a blank: the call is refused, not run
        elif _t.requires_user_input is True and refuse_blank_answer(agent, run_messages, _t, functions=_functions):
            _maybe_create_audit_approval(agent, _t, run_response, "rejected")

        # Case 4: Handle user input required tools
        elif _t.requires_user_input is not None and _t.requires_user_input is True:
            unresolved_fields = _unresolved_user_input_fields(_t, _functions)
            if unresolved_fields:
                # The user has not supplied every user-only field yet, so the
                # tool must not run: reject the call the way an unconfirmed
                # tool is rejected, instead of running it with a model-chosen
                # or missing value.
                _t.confirmation_note = (
                    "Tool call was rejected: required user input was not provided for: "
                    + ", ".join(unresolved_fields)
                )
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.requires_user_input = False
                _t.answered = True
                _t.tool_call_error = True
                _maybe_create_audit_approval(agent, _t, run_response, "rejected")
            else:
                handle_user_input_update(agent, tool=_t)
                _t.requires_user_input = False
                _t.answered = True
                # Consume the generator without yielding
                deque(run_tool(agent, run_response, run_messages, _t, functions=_functions), maxlen=0)
                _maybe_create_audit_approval(agent, _t, run_response, "approved")


def handle_tool_call_updates_stream(
    agent: Agent,
    run_response: RunOutput,
    run_messages: RunMessages,
    tools: List[Union[Function, dict]],
    stream_events: bool = False,
) -> Iterator[RunOutputEvent]:
    agent.model = cast(Model, agent.model)
    _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)}

    _refuse_mid_call_pause(run_response)
    for _t in run_response.tools or []:
        # Case 1: Handle confirmed tools and execute them
        if _t.requires_confirmation is not None and _t.requires_confirmation is True and _functions:
            # Tool is confirmed and hasn't been run before
            if _t.confirmed is not None and _t.confirmed is True and _t.result is None:
                yield from run_tool(
                    agent, run_response, run_messages, _t, functions=_functions, stream_events=stream_events
                )
            else:
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.confirmed = False
                _t.confirmation_note = _t.confirmation_note or "Tool call was rejected"
                _t.tool_call_error = True
            _maybe_create_audit_approval(agent, _t, run_response, "approved" if _t.confirmed is True else "rejected")
            _t.requires_confirmation = False

        # Case 2: Handle external execution required tools
        elif _t.external_execution_required is not None and _t.external_execution_required is True:
            handle_external_execution_update(agent, run_messages=run_messages, tool=_t, run_response=run_response)
            _maybe_create_audit_approval(agent, _t, run_response, "approved")

        # Case 3a: Agentic user input required
        elif _t.tool_name == "get_user_input" and _t.requires_user_input is not None and _t.requires_user_input is True:
            handle_get_user_input_tool_update(agent, run_messages=run_messages, tool=_t, run_response=run_response)
            _t.requires_user_input = False
            _t.answered = True

        # Case 3b: User feedback (ask_user) required
        elif _t.tool_name == "ask_user" and _t.requires_user_input is not None and _t.requires_user_input is True:
            handle_ask_user_tool_update(agent, run_messages=run_messages, tool=_t, run_response=run_response)
            _t.requires_user_input = False
            _t.answered = True

        # A required field answered with a blank: the call is refused, not run
        elif _t.requires_user_input is True and refuse_blank_answer(agent, run_messages, _t, functions=_functions):
            _maybe_create_audit_approval(agent, _t, run_response, "rejected")

        # Case 4: Handle user input required tools
        elif _t.requires_user_input is not None and _t.requires_user_input is True:
            unresolved_fields = _unresolved_user_input_fields(_t, _functions)
            if unresolved_fields:
                # The user has not supplied every user-only field yet, so the
                # tool must not run: reject the call the way an unconfirmed
                # tool is rejected, instead of running it with a model-chosen
                # or missing value.
                _t.confirmation_note = (
                    "Tool call was rejected: required user input was not provided for: "
                    + ", ".join(unresolved_fields)
                )
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.requires_user_input = False
                _t.answered = True
                _t.tool_call_error = True
                _maybe_create_audit_approval(agent, _t, run_response, "rejected")
            else:
                handle_user_input_update(agent, tool=_t)
                yield from run_tool(
                    agent, run_response, run_messages, _t, functions=_functions, stream_events=stream_events
                )
                _t.requires_user_input = False
                _t.answered = True
                _maybe_create_audit_approval(agent, _t, run_response, "approved")


async def ahandle_tool_call_updates(
    agent: Agent, run_response: RunOutput, run_messages: RunMessages, tools: List[Union[Function, dict]]
):
    agent.model = cast(Model, agent.model)
    _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)}

    for _t in run_response.tools or []:
        # Case 1: Handle confirmed tools and execute them
        if _t.requires_confirmation is not None and _t.requires_confirmation is True and _functions:
            # Tool is confirmed and hasn't been run before
            if _t.confirmed is not None and _t.confirmed is True and _t.result is None:
                async for _ in arun_tool(agent, run_response, run_messages, _t, functions=_functions):
                    pass
            else:
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.confirmed = False
                _t.confirmation_note = _t.confirmation_note or "Tool call was rejected"
                _t.tool_call_error = True
            await _amaybe_create_audit_approval(
                agent, _t, run_response, "approved" if _t.confirmed is True else "rejected"
            )
            _t.requires_confirmation = False

        # Case 2: Handle external execution required tools
        elif _t.external_execution_required is not None and _t.external_execution_required is True:
            # The handler may offload an oversized result; the write must not run on the event loop.
            await asyncio.to_thread(
                handle_external_execution_update, agent, run_messages=run_messages, tool=_t, run_response=run_response
            )
            await _amaybe_create_audit_approval(agent, _t, run_response, "approved")
        # A tool that paused mid-call resumes with the answers, and may ask again
        elif (_t.requires_user_input is True or _t.requires_url_action is True) and _t.resume_state is not None:
            async for _ in aresume_paused_tool(agent, run_response, run_messages, _t, functions=_functions):
                pass
        # Case 3a: Agentic user input required
        elif _t.tool_name == "get_user_input" and _t.requires_user_input is not None and _t.requires_user_input is True:
            # The handler may offload an oversized result; the write must not run on the event loop.
            await asyncio.to_thread(
                handle_get_user_input_tool_update, agent, run_messages=run_messages, tool=_t, run_response=run_response
            )
            _t.requires_user_input = False
            _t.answered = True
        # Case 3b: User feedback (ask_user) required
        elif _t.tool_name == "ask_user" and _t.requires_user_input is not None and _t.requires_user_input is True:
            # The handler may offload an oversized result; the write must not run on the event loop.
            await asyncio.to_thread(
                handle_ask_user_tool_update, agent, run_messages=run_messages, tool=_t, run_response=run_response
            )
            _t.requires_user_input = False
            _t.answered = True
        # A required field answered with a blank: the call is refused, not run
        elif _t.requires_user_input is True and refuse_blank_answer(agent, run_messages, _t, functions=_functions):
            await _amaybe_create_audit_approval(agent, _t, run_response, "rejected")

        # Case 4: Handle user input required tools
        elif _t.requires_user_input is not None and _t.requires_user_input is True:
            unresolved_fields = _unresolved_user_input_fields(_t, _functions)
            if unresolved_fields:
                # The user has not supplied every user-only field yet, so the
                # tool must not run: reject the call the way an unconfirmed
                # tool is rejected, instead of running it with a model-chosen
                # or missing value.
                _t.confirmation_note = (
                    "Tool call was rejected: required user input was not provided for: "
                    + ", ".join(unresolved_fields)
                )
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.requires_user_input = False
                _t.answered = True
                _t.tool_call_error = True
                await _amaybe_create_audit_approval(agent, _t, run_response, "rejected")
            else:
                handle_user_input_update(agent, tool=_t)
                async for _ in arun_tool(agent, run_response, run_messages, _t, functions=_functions):
                    pass
                _t.requires_user_input = False
                _t.answered = True
                await _amaybe_create_audit_approval(agent, _t, run_response, "approved")


async def ahandle_tool_call_updates_stream(
    agent: Agent,
    run_response: RunOutput,
    run_messages: RunMessages,
    tools: List[Union[Function, dict]],
    stream_events: bool = False,
) -> AsyncIterator[RunOutputEvent]:
    agent.model = cast(Model, agent.model)
    _functions = {tool.name: tool for tool in tools if isinstance(tool, Function)}

    for _t in run_response.tools or []:
        # Case 1: Handle confirmed tools and execute them
        if _t.requires_confirmation is not None and _t.requires_confirmation is True and _functions:
            # Tool is confirmed and hasn't been run before
            if _t.confirmed is not None and _t.confirmed is True and _t.result is None:
                async for event in arun_tool(
                    agent, run_response, run_messages, _t, functions=_functions, stream_events=stream_events
                ):
                    yield event
            else:
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.confirmed = False
                _t.confirmation_note = _t.confirmation_note or "Tool call was rejected"
                _t.tool_call_error = True
            await _amaybe_create_audit_approval(
                agent, _t, run_response, "approved" if _t.confirmed is True else "rejected"
            )
            _t.requires_confirmation = False

        # Case 2: Handle external execution required tools
        elif _t.external_execution_required is not None and _t.external_execution_required is True:
            # The handler may offload an oversized result; the write must not run on the event loop.
            await asyncio.to_thread(
                handle_external_execution_update, agent, run_messages=run_messages, tool=_t, run_response=run_response
            )
            await _amaybe_create_audit_approval(agent, _t, run_response, "approved")
        # A tool that paused mid-call resumes with the answers, and may ask again
        elif (_t.requires_user_input is True or _t.requires_url_action is True) and _t.resume_state is not None:
            async for event in aresume_paused_tool(
                agent, run_response, run_messages, _t, functions=_functions, stream_events=stream_events
            ):
                yield event
        # Case 3a: Agentic user input required
        elif _t.tool_name == "get_user_input" and _t.requires_user_input is not None and _t.requires_user_input is True:
            # The handler may offload an oversized result; the write must not run on the event loop.
            await asyncio.to_thread(
                handle_get_user_input_tool_update, agent, run_messages=run_messages, tool=_t, run_response=run_response
            )
            _t.requires_user_input = False
            _t.answered = True
        # Case 3b: User feedback (ask_user) required
        elif _t.tool_name == "ask_user" and _t.requires_user_input is not None and _t.requires_user_input is True:
            # The handler may offload an oversized result; the write must not run on the event loop.
            await asyncio.to_thread(
                handle_ask_user_tool_update, agent, run_messages=run_messages, tool=_t, run_response=run_response
            )
            _t.requires_user_input = False
            _t.answered = True
        # A required field answered with a blank: the call is refused, not run
        elif _t.requires_user_input is True and refuse_blank_answer(agent, run_messages, _t, functions=_functions):
            await _amaybe_create_audit_approval(agent, _t, run_response, "rejected")

        # Case 4: Handle user input required tools
        elif _t.requires_user_input is not None and _t.requires_user_input is True:
            unresolved_fields = _unresolved_user_input_fields(_t, _functions)
            if unresolved_fields:
                # The user has not supplied every user-only field yet, so the
                # tool must not run: reject the call the way an unconfirmed
                # tool is rejected, instead of running it with a model-chosen
                # or missing value.
                _t.confirmation_note = (
                    "Tool call was rejected: required user input was not provided for: "
                    + ", ".join(unresolved_fields)
                )
                reject_tool_call(agent, run_messages, _t, functions=_functions)
                _t.requires_user_input = False
                _t.answered = True
                _t.tool_call_error = True
                await _amaybe_create_audit_approval(agent, _t, run_response, "rejected")
            else:
                handle_user_input_update(agent, tool=_t)
                async for event in arun_tool(
                    agent, run_response, run_messages, _t, functions=_functions, stream_events=stream_events
                ):
                    yield event
                _t.requires_user_input = False
                _t.answered = True
                await _amaybe_create_audit_approval(agent, _t, run_response, "approved")
