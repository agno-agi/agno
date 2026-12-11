"""Initialization and configuration trait for Team."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agno.compaction.compaction import Compaction
    from agno.learn.machine import LearningMachine
    from agno.offload.store import ResultStore
    from agno.team.mode import TeamMode
    from agno.team.team import Team

from os import getenv
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Literal,
    Optional,
    Tuple,
    Type,
    Union,
    cast,
)
from uuid import uuid4

from pydantic import BaseModel

from agno.agent import Agent
from agno.agent.followup import FollowupConfig, resolve_followup_settings
from agno.compaction._setup import disable_compaction_without_records, set_compaction
from agno.compression.manager import CompressionManager
from agno.db.base import AsyncBaseDb, BaseDb
from agno.eval.base import BaseEval
from agno.filters import FilterExpr
from agno.guardrails import BaseGuardrail
from agno.knowledge.protocol import KnowledgeProtocol
from agno.media.storage.base import AsyncMediaStorage, MediaStorage
from agno.memory import MemoryManager
from agno.models.base import Model
from agno.models.fallback import FallbackConfig
from agno.models.message import Message
from agno.models.utils import get_model
from agno.run.agent import RunEvent
from agno.run.team import (
    TeamRunEvent,
)
from agno.session import SessionSummaryManager, TeamSession
from agno.skills import Skills
from agno.tools import Toolkit
from agno.tools.function import Function
from agno.utils.log import (
    log_debug,
    log_error,
    log_exception,
    log_info,
    log_warning,
    set_log_level_to_debug,
    set_log_level_to_info,
    use_team_logger,
)
from agno.utils.safe_formatter import SafeFormatter
from agno.utils.string import generate_id_from_name


def __init__(
    team: "Team",
    members: Union[List[Union[Agent, "Team"]], Callable[..., List]],
    *,
    id: Optional[str] = None,
    model: Optional[Union[Model, str]] = None,
    fallback_config: Optional[FallbackConfig] = None,
    fallback_models: Optional[List[Union[Model, str]]] = None,
    name: Optional[str] = None,
    role: Optional[str] = None,
    mode: Optional["TeamMode"] = None,
    respond_directly: bool = False,
    determine_input_for_members: bool = True,
    delegate_to_all_members: bool = False,
    max_iterations: int = 10,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    session_state: Optional[Dict[str, Any]] = None,
    add_session_state_to_context: bool = False,
    enable_agentic_state: bool = False,
    overwrite_db_session_state: bool = False,
    resolve_in_context: bool = True,
    cache_session: bool = False,
    add_team_history_to_members: bool = False,
    num_team_history_runs: int = 3,
    search_past_sessions: Optional[bool] = False,
    num_past_sessions_to_search: Optional[int] = None,
    num_past_session_runs_in_search: Optional[int] = None,
    description: Optional[str] = None,
    instructions: Optional[Union[str, List[str], Callable]] = None,
    use_instruction_tags: bool = False,
    expected_output: Optional[str] = None,
    additional_context: Optional[str] = None,
    markdown: bool = False,
    add_datetime_to_context: bool = False,
    add_location_to_context: bool = False,
    datetime_format: Optional[str] = None,
    timezone_identifier: Optional[str] = None,
    add_name_to_context: bool = False,
    add_member_tools_to_context: bool = False,
    system_message: Optional[Union[str, Callable, Message]] = None,
    system_message_role: str = "system",
    introduction: Optional[str] = None,
    additional_input: Optional[List[Union[str, Dict, BaseModel, Message]]] = None,
    dependencies: Optional[Dict[str, Any]] = None,
    add_dependencies_to_context: bool = False,
    knowledge: Optional[Union[KnowledgeProtocol, Callable[..., KnowledgeProtocol]]] = None,
    knowledge_filters: Optional[Union[Dict[str, Any], List[FilterExpr]]] = None,
    add_knowledge_to_context: bool = False,
    enable_agentic_knowledge_filters: Optional[bool] = False,
    update_knowledge: bool = False,
    knowledge_retriever: Optional[Callable[..., Optional[List[Union[Dict, str]]]]] = None,
    references_format: Literal["json", "yaml"] = "json",
    share_member_interactions: bool = False,
    get_member_information_tool: bool = False,
    search_knowledge: bool = True,
    add_search_knowledge_instructions: bool = True,
    read_chat_history: bool = False,
    search_chat_history: bool = False,
    store_media: bool = True,
    media_storage: Optional[Union[MediaStorage, AsyncMediaStorage]] = None,
    store_tool_messages: bool = True,
    store_history_messages: bool = False,
    send_media_to_model: bool = True,
    add_history_to_context: bool = False,
    num_history_runs: Optional[int] = None,
    num_history_messages: Optional[int] = None,
    max_tool_calls_from_history: Optional[int] = None,
    skills: Optional[Skills] = None,
    tools: Optional[Union[List[Union[Toolkit, Callable, Function, Dict]], Callable[..., List]]] = None,
    tool_call_limit: Optional[int] = None,
    tool_choice: Optional[Union[str, Dict[str, Any]]] = None,
    tool_hooks: Optional[List[Callable]] = None,
    pre_hooks: Optional[List[Union[Callable[..., Any], BaseGuardrail, BaseEval]]] = None,
    post_hooks: Optional[List[Union[Callable[..., Any], BaseGuardrail, BaseEval]]] = None,
    input_schema: Optional[Type[BaseModel]] = None,
    output_schema: Optional[Union[Type[BaseModel], Dict[str, Any]]] = None,
    parser_model: Optional[Union[Model, str]] = None,
    parser_model_prompt: Optional[str] = None,
    output_model: Optional[Union[Model, str]] = None,
    output_model_prompt: Optional[str] = None,
    use_json_mode: bool = False,
    parse_response: bool = True,
    db: Optional[Union[BaseDb, AsyncBaseDb]] = None,
    checkpoint: Optional[Literal["runs", "tool-batch", "tools"]] = None,
    enable_agentic_memory: bool = False,
    update_memory_on_run: bool = False,
    add_memories_to_context: Optional[bool] = None,
    memory_manager: Optional[MemoryManager] = None,
    enable_session_summaries: bool = False,
    session_summary_manager: Optional[SessionSummaryManager] = None,
    add_session_summary_to_context: Optional[bool] = None,
    learning: Optional[Union[bool, LearningMachine]] = None,
    add_learnings_to_context: bool = True,
    compress_tool_results: bool = False,
    compression_manager: Optional["CompressionManager"] = None,
    compaction: Optional[Union[bool, "Compaction"]] = None,
    offload_tool_results: Optional[Union[bool, "ResultStore"]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    reasoning_model: Optional[Union[Model, str]] = None,
    reasoning_agent: Optional[Agent] = None,
    followups: Union[bool, FollowupConfig] = False,
    num_followups: Optional[int] = None,
    followup_model: Optional[Union[Model, str]] = None,
    stream: Optional[bool] = None,
    stream_events: Optional[bool] = None,
    store_events: bool = False,
    events_to_skip: Optional[List[Union[RunEvent, TeamRunEvent]]] = None,
    store_member_responses: bool = False,
    stream_member_events: bool = True,
    debug_mode: bool = False,
    debug_level: Literal[1, 2] = 1,
    show_members_responses: bool = False,
    retries: int = 0,
    delay_between_retries: int = 1,
    exponential_backoff: bool = False,
    telemetry: bool = True,
    cache_callables: bool = True,
    callable_tools_cache_key: Optional[Callable[..., Optional[str]]] = None,
    callable_knowledge_cache_key: Optional[Callable[..., Optional[str]]] = None,
    callable_members_cache_key: Optional[Callable[..., Optional[str]]] = None,
):
    from agno.utils.callables import is_callable_factory

    team.members = members

    team.model = model  # type: ignore[assignment]
    if fallback_config is not None:
        if fallback_models:
            log_warning("Both fallback_config and fallback_models provided. Using fallback_config.")
        team.fallback_config = fallback_config
    elif fallback_models:
        team.fallback_config = FallbackConfig(on_error=fallback_models)
    else:
        team.fallback_config = None

    team.name = name
    team.id = id
    team.role = role

    team.respond_directly = respond_directly
    team.determine_input_for_members = determine_input_for_members
    team.delegate_to_all_members = delegate_to_all_members
    team.max_iterations = max_iterations

    # Resolve TeamMode: explicit mode wins, otherwise infer from booleans
    from agno.team.mode import TeamMode

    if mode is not None:
        team.mode = mode
        # Normalize booleans deterministically so conflicting flags can't leak through
        if mode == TeamMode.route:
            team.respond_directly = True
            team.delegate_to_all_members = False
        elif mode == TeamMode.broadcast:
            team.delegate_to_all_members = True
            team.respond_directly = False
        elif mode in (TeamMode.coordinate, TeamMode.tasks):
            team.respond_directly = False
            team.delegate_to_all_members = False
    else:
        if team.respond_directly:
            team.mode = TeamMode.route
        elif team.delegate_to_all_members:
            team.mode = TeamMode.broadcast
        else:
            team.mode = TeamMode.coordinate

    team.user_id = user_id
    team.session_id = session_id
    team.session_state = session_state
    team.add_session_state_to_context = add_session_state_to_context
    team.enable_agentic_state = enable_agentic_state
    team.overwrite_db_session_state = overwrite_db_session_state
    team.resolve_in_context = resolve_in_context
    team.cache_session = cache_session

    team.add_history_to_context = add_history_to_context
    team.num_history_runs = num_history_runs
    team.num_history_messages = num_history_messages
    if team.num_history_messages is not None and team.num_history_runs is not None:
        log_warning("num_history_messages and num_history_runs cannot be set at the same time. Using num_history_runs.")
        team.num_history_messages = None
    if team.num_history_messages is None and team.num_history_runs is None:
        team.num_history_runs = 3

    team.max_tool_calls_from_history = max_tool_calls_from_history

    team.add_team_history_to_members = add_team_history_to_members
    team.num_team_history_runs = num_team_history_runs

    team.search_past_sessions = search_past_sessions
    team.num_past_sessions_to_search = num_past_sessions_to_search
    team.num_past_session_runs_in_search = num_past_session_runs_in_search

    team.description = description
    team.instructions = instructions
    team.use_instruction_tags = use_instruction_tags
    team.expected_output = expected_output
    team.additional_context = additional_context
    team.markdown = markdown
    team.add_datetime_to_context = add_datetime_to_context
    team.add_location_to_context = add_location_to_context
    team.datetime_format = datetime_format
    team.add_name_to_context = add_name_to_context
    team.timezone_identifier = timezone_identifier
    team.add_member_tools_to_context = add_member_tools_to_context
    team.system_message = system_message
    team.system_message_role = system_message_role
    team.introduction = introduction
    team.additional_input = additional_input

    team.dependencies = dependencies
    team.add_dependencies_to_context = add_dependencies_to_context

    team.knowledge = knowledge
    team.knowledge_filters = knowledge_filters
    team.enable_agentic_knowledge_filters = enable_agentic_knowledge_filters
    team.update_knowledge = update_knowledge
    team.add_knowledge_to_context = add_knowledge_to_context
    team.knowledge_retriever = knowledge_retriever
    team.references_format = references_format

    team.share_member_interactions = share_member_interactions
    team.get_member_information_tool = get_member_information_tool
    team.search_knowledge = search_knowledge
    team.add_search_knowledge_instructions = add_search_knowledge_instructions
    team.read_chat_history = read_chat_history
    team.search_chat_history = search_chat_history

    team.store_media = store_media
    team.media_storage = media_storage
    team.store_tool_messages = store_tool_messages
    team.store_history_messages = store_history_messages
    team.send_media_to_model = send_media_to_model

    team.skills = skills

    if tools is None:
        team.tools = None
    elif is_callable_factory(tools, excluded_types=(Toolkit, Function)):
        team.tools = tools  # type: ignore[assignment]
    else:
        # A ComponentTool is not a runnable tool, and must fail here,
        # at construction -- not at the first run.
        from agno.tools.component import raise_if_component_tool

        init_tools = list(tools) if tools else []  # type: ignore[arg-type]
        for tool in init_tools:
            raise_if_component_tool(
                tool, "Team", "To let this team delegate to the component, add it to members=[...]."
            )
        team.tools = init_tools
    team.tool_choice = tool_choice
    team.tool_call_limit = tool_call_limit
    team.tool_hooks = tool_hooks

    # Initialize hooks
    team.pre_hooks = pre_hooks
    team.post_hooks = post_hooks

    team.input_schema = input_schema
    team.output_schema = output_schema
    team.parser_model = parser_model  # type: ignore[assignment]
    team.parser_model_prompt = parser_model_prompt
    team.output_model = output_model  # type: ignore[assignment]
    team.output_model_prompt = output_model_prompt
    team.use_json_mode = use_json_mode
    team.parse_response = parse_response

    team.db = db
    team.checkpoint = checkpoint

    team.enable_agentic_memory = enable_agentic_memory
    team.update_memory_on_run = update_memory_on_run

    team.add_memories_to_context = add_memories_to_context
    team.memory_manager = memory_manager
    team.enable_session_summaries = enable_session_summaries
    team.session_summary_manager = session_summary_manager
    team.add_session_summary_to_context = add_session_summary_to_context

    team.learning = learning
    team.add_learnings_to_context = add_learnings_to_context

    # Context compression settings
    team.compress_tool_results = compress_tool_results
    team.compression_manager = compression_manager

    # Compaction settings
    team.compaction = compaction

    # Result offloading settings
    team.offload_tool_results = offload_tool_results
    team._result_store = None
    team._inherited_result_store = None
    team._result_store_setting = None

    team.metadata = metadata

    team.reasoning_model = reasoning_model  # type: ignore[assignment]
    team.reasoning_agent = reasoning_agent

    team.followups = followups
    team.num_followups = resolve_followup_settings(followups, num_followups, followup_model)
    team.followup_model = followup_model  # type: ignore[assignment]

    team.stream = stream
    team.stream_events = stream_events
    team.store_events = store_events
    team.store_member_responses = store_member_responses

    team.events_to_skip = events_to_skip
    if team.events_to_skip is None:
        team.events_to_skip = [
            RunEvent.run_content,
            TeamRunEvent.run_content,
            TeamRunEvent.run_intermediate_content,
        ]
    team.stream_member_events = stream_member_events

    team.debug_mode = debug_mode
    if debug_level not in [1, 2]:
        log_warning(f"Invalid debug level: {debug_level}. Setting to 1.")
        debug_level = 1
    team.debug_level = debug_level
    team.show_members_responses = show_members_responses

    team.retries = retries
    team.delay_between_retries = delay_between_retries
    team.exponential_backoff = exponential_backoff

    team.telemetry = telemetry

    # TODO: Remove these
    # Images generated during this session
    team.images = None
    # Audio generated during this session
    team.audio = None
    # Videos generated during this session
    team.videos = None

    # Team session
    team._cached_session = None
    team._cached_session_db = None

    team._tool_instructions = None

    # True if we should parse a member response model
    team._member_response_model = None

    team._formatter = None

    team._hooks_normalised = False

    # List of MCP tools that were initialized on the last run
    team._mcp_tools_initialized_on_run = []
    # List of connectable tools that were initialized on the last run
    team._connectable_tools_initialized_on_run = []

    # Internal resolved LearningMachine instance
    team._learning = None

    # Lazy-initialized shared thread pool executor for background tasks (memory, learning, etc.)
    team._background_executor = None

    # Callable factory settings
    team.cache_callables = cache_callables
    team.callable_tools_cache_key = callable_tools_cache_key
    team.callable_knowledge_cache_key = callable_knowledge_cache_key
    team.callable_members_cache_key = callable_members_cache_key
    team._callable_tools_cache = {}
    team._callable_knowledge_cache = {}
    team._callable_members_cache = {}

    _resolve_models(
        team,
    )
    disable_compaction_without_records(team)


def background_executor(team: "Team") -> Any:
    """Lazy initialization of shared thread pool executor for background tasks.

    Handles memory creation and learning updates concurrently.
    Initialized only on first use (runtime, not instantiation) and reused across runs.
    """
    if team._background_executor is None:
        from concurrent.futures import ThreadPoolExecutor

        team._background_executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="agno-bg")
    return team._background_executor


def cached_session(team: "Team") -> Optional[TeamSession]:
    return team._cached_session


def set_id(team: "Team") -> None:
    """Set the ID of the team if not set yet.

    If the ID is not provided, generate a deterministic UUID from the name.
    If the name is not provided, generate a random UUID.
    """
    if team.id is None:
        team.id = generate_id_from_name(team.name)


def _set_debug(team: "Team", debug_mode: Optional[bool] = None) -> None:
    # Get the debug level from the environment variable or the default debug level
    debug_level: Literal[1, 2] = (
        cast(Literal[1, 2], int(env)) if (env := getenv("AGNO_DEBUG_LEVEL")) in ("1", "2") else team.debug_level
    )
    # If the default debug mode is set, or passed on run, or via environment variable, set the debug mode to True
    if team.debug_mode or debug_mode or getenv("AGNO_DEBUG", "false").lower() == "true":
        set_log_level_to_debug(source_type="team", level=debug_level)
    else:
        set_log_level_to_info(source_type="team")


def _set_telemetry(team: "Team") -> None:
    """Override telemetry settings based on environment variables."""

    telemetry_env = getenv("AGNO_TELEMETRY")
    if telemetry_env is not None:
        team.telemetry = telemetry_env.lower() == "true"


def _initialize_member(team: "Team", member: Union["Team", Agent], debug_mode: Optional[bool] = None) -> None:
    from agno.agents.base import BaseExternalAgent
    from agno.team.team import Team

    # Set debug mode for all members
    if debug_mode:
        member.debug_mode = True
        member.debug_level = team.debug_level

    # Members offload through the team's store. One store plus the shared
    # session id means a member can read back a result the leader or another
    # member stored, so a result id in the task text is enough to hand over a
    # large payload. A member's own ResultStore keeps its settings but is
    # bound to the team's database, so its results stay reachable from the
    # rest of the team. The binding is redone on every team initialization:
    # a member moved to another team follows that team, a team without
    # offloading clears a store an earlier team handed down, and the member's
    # own declared setting is never modified. Membership is permanent in
    # every other respect too (team_id, the team session), so the binding
    # stays with the member between team runs.
    if isinstance(member, (Agent, Team)):
        _bind_member_result_store(team, member)

    if isinstance(member, Agent):
        member.team_id = team.id
        member._team = team
        member.set_id()

        # Inherit team primary model if agent has no explicit model
        if member.model is None and team.model is not None:
            member.model = team.model
            log_info(f"Agent '{member.name or member.id}' inheriting model from Team: {team.model.id}")

    elif isinstance(member, BaseExternalAgent):
        # A harness agent (Claude Code, Codex) runs its own model and tools. Nothing is set on it:
        # the same instance can also run on its own, so the team passes its id on each member call.
        # That makes the member keep its own state, and with a sandbox its own computer binding, in a
        # session per team session and member.
        pass

    elif isinstance(member, Team):
        member.parent_team_id = team.id
        member.set_id()
        # Initialize the sub-team's model first so it has its model set
        member._set_default_model()
        # Then let the sub-team initialize its own members so they inherit from the sub-team
        # Only iterate if members is a static list (not a callable factory)
        if isinstance(member.members, list):
            for sub_member in member.members:
                member._initialize_member(sub_member, debug_mode=debug_mode)


def propagate_run_hooks_in_background(team: "Team", run_in_background: bool = True) -> None:
    """
    Propagate _run_hooks_in_background setting to this team and all nested members recursively.

    This method sets _run_hooks_in_background on the team and all its members (agents and nested teams).
    For nested teams, it recursively propagates the setting to their members as well.

    Args:
        run_in_background: Whether hooks should run in background. Defaults to True.
    """
    from agno.team.team import Team

    team._run_hooks_in_background = run_in_background

    # Only iterate if members is a static list (not a callable factory)
    if not isinstance(team.members, list):
        return

    for member in team.members:
        if hasattr(member, "_run_hooks_in_background"):
            member._run_hooks_in_background = run_in_background

        # If it's a nested team, recursively propagate to its members
        if isinstance(member, Team):
            member.propagate_run_hooks_in_background(run_in_background)


def _set_default_model(team: "Team") -> None:
    # Set the default model
    if team.model is None:
        try:
            from agno.models.openai import OpenAIResponses
        except ModuleNotFoundError as e:
            log_exception(e)
            log_error(
                "Agno agents use `openai` as the default model provider. Please provide a `model` or install `openai`."
            )
            exit(1)

        log_info("Setting default model to OpenAI Responses")
        team.model = OpenAIResponses(id="gpt-5.4")


def _set_memory_manager(team: "Team") -> None:
    if team.db is None:
        log_warning("Database not provided. Memories will not be stored.")

    if team.memory_manager is None:
        team.memory_manager = MemoryManager(model=team.model, db=team.db)
    else:
        if team.memory_manager.model is None:
            team.memory_manager.model = team.model
        if team.memory_manager.db is None:
            team.memory_manager.db = team.db

    if team.add_memories_to_context is None:
        team.add_memories_to_context = (
            team.update_memory_on_run or team.enable_agentic_memory or team.memory_manager is not None
        )


def _set_session_summary_manager(team: "Team") -> None:
    if team.enable_session_summaries and team.session_summary_manager is None:
        team.session_summary_manager = SessionSummaryManager(model=team.model)

    if team.session_summary_manager is not None:
        if team.session_summary_manager.model is None:
            team.session_summary_manager.model = team.model

    if team.add_session_summary_to_context is None:
        team.add_session_summary_to_context = team.enable_session_summaries or team.session_summary_manager is not None


def _bind_member_result_store(team: "Team", member: Union[Agent, "Team"]) -> None:
    """Give ``member`` the store it runs with inside ``team``."""
    from agno.offload.store import ResultStore

    inherited = member._inherited_result_store
    declares_own_store = isinstance(member.offload_tool_results, ResultStore)
    if not (
        member._result_store is None
        or member._result_store is inherited
        or member._result_store.db is not team.db
        # A member on the team's defaults takes the team's settings, even when
        # it built a store of its own on the same database earlier.
        or (team._result_store is not None and not declares_own_store)
    ):
        return
    store: Optional[ResultStore] = None
    # An explicit False keeps the member out of the team's store.
    if team._result_store is not None and member.offload_tool_results is not False:
        # A compressing member cannot take the team's store: compression
        # rewrites the tool messages that hold stored-result envelopes. The
        # member has to opt out of one of the two.
        if getattr(member, "compress_tool_results", False):
            member_name = member.name or member.id or "member"
            raise ValueError(
                f"Member '{member_name}' has compress_tool_results enabled and would inherit the "
                "team's result store; the two cannot run together. Set offload_tool_results=False "
                "on the member or disable its compression."
            )
        if declares_own_store:
            from agno.offload.setup import build_result_store

            # Settings only: a member store that names its own db or fs would
            # put payloads where the rest of the team cannot read them. A
            # sub-team may carry no db of its own; its members bind against
            # the database of the store it inherited, so their declared
            # settings survive one nesting level down.
            bind_db = team.db if team.db is not None else team._result_store.db
            if member.offload_tool_results.db is not None or member.offload_tool_results._fs is not None:  # type: ignore[union-attr]
                log_warning(
                    f"Member '{member.name or member.id}' declared a ResultStore with its own db or "
                    "filesystem; inside a team only its settings apply and payloads go to the team's "
                    "database, so the rest of the team can read them."
                )
            settings = ResultStore.from_dict(member.offload_tool_results.to_dict())  # type: ignore[union-attr]
            store = (
                build_result_store(setting=settings, db=bind_db, owner=member, owner_kind="member")
                or team._result_store
            )
        else:
            store = team._result_store
    elif member.offload_tool_results:
        from agno.offload.setup import build_result_store

        # The team does not offload, but this member asked to. Its setting is
        # explicit, so honour it rather than dropping it: the team's setting
        # governs the team's own tool results, not whether a member's
        # configuration survives being added to a team. Without this the store
        # is overwritten with None below, silently, while the member's public
        # ``offload_tool_results`` still reports what the caller set, so the
        # member looks configured and offloads nothing.
        #
        # Truthiness, not ``declares_own_store``: ``offload_tool_results=True``
        # is the documented way to ask for the defaults and has to survive the
        # same way a ResultStore does. None and False both fall through to the
        # assignment below and leave the member without a store, which is what
        # they mean.
        #
        # Payloads go to the member's own db when it has one, falling back to
        # the team's. There is no team store for them to be readable from here,
        # so nothing is gained by forcing them onto the team's database.
        bind_db = member.db if member.db is not None else team.db
        store = build_result_store(setting=member.offload_tool_results, db=bind_db, owner=member, owner_kind="member")
    member._result_store = store
    member._inherited_result_store = store


def _set_result_store(team: "Team") -> None:
    """Resolve ``team.offload_tool_results`` into the store the run uses.

    A None store means offloading is off. The public setting keeps whatever the
    caller passed, so a failure never rewrites their configuration.
    """
    from agno.offload.setup import build_result_store

    # Compression rewrites the tool messages that hold stored-result
    # envelopes, so the two features refuse to run together.
    if team.compress_tool_results and team.offload_tool_results:
        raise ValueError(
            "offload_tool_results and compress_tool_results cannot be enabled together: "
            "compression rewrites the tool messages that hold stored-result envelopes. "
            "Disable one of the two."
        )
    team._result_store = build_result_store(
        setting=team.offload_tool_results, db=team.db, owner=team, owner_kind="team"
    )
    team._result_store_setting = team.offload_tool_results


def _ensure_result_store(team: "Team") -> None:
    """Keep ``team._result_store`` in step with the setting and the db.

    Mirrors the agent's resolution: a cleared setting drops the store, and a
    changed setting object or a changed db rebuilds it, so payloads never keep
    flowing to a database the sessions left. A store handed down by a parent
    team is the parent's to manage.
    """
    if team._result_store is not None and team._result_store is team._inherited_result_store:
        return
    if not team.offload_tool_results:
        team._result_store = None
        team._result_store_setting = None
        return
    if (
        team._result_store is not None
        and team._result_store_setting is team.offload_tool_results
        and team._result_store.db is team.db
    ):
        return
    _set_result_store(team)


def _set_compression_manager(team: "Team") -> None:
    if team.compress_tool_results and team.compression_manager is None:
        team.compression_manager = CompressionManager(
            model=team.model,
        )
    elif team.compression_manager is not None and team.compression_manager.model is None:
        # If compression manager exists but has no model, use the team's model
        team.compression_manager.model = team.model

    if team.compression_manager is not None:
        if team.compression_manager.model is None:
            team.compression_manager.model = team.model
        if team.compression_manager.compress_tool_results:
            team.compress_tool_results = True


def _set_learning_machine(team: "Team") -> None:
    """Initialize LearningMachine with team's db and model.

    Sets the internal _learning field without modifying the public learning field.

    Handles:
    - learning=True: Create default LearningMachine
    - learning=False/None: Disabled
    - learning=LearningMachine(...): Use provided, inject db/model
    """
    from agno.learn.machine import LearningMachine

    team._learning_init_attempted = True

    if team.learning is None or team.learning is False:
        team._learning = None
        return

    if team.db is None:
        log_warning("Database not provided. LearningMachine not initialized.")
        team._learning = None
        return

    if team.learning is True:
        team._learning = LearningMachine(db=team.db, model=team.model, user_profile=True, user_memory=True)
        return

    if isinstance(team.learning, LearningMachine):
        if team.learning.db is None:
            team.learning.db = team.db
        if team.learning.model is None:
            team.learning.model = team.model
        if (
            team.learning.learned_knowledge
            and team.learning.knowledge is None
            and getattr(team, "knowledge", None) is not None
        ):
            team.learning.knowledge = team.knowledge
        team._learning = team.learning

        # PROPOSE/HITL modes need chat history for multi-turn confirmation
        if team._learning.requires_history and not team.add_history_to_context:
            team.add_history_to_context = True


def _initialize_session(
    team: "Team",
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
) -> Tuple[str, Optional[str]]:
    """Initialize the session for the team."""

    if session_id is None:
        if team.session_id:
            session_id = team.session_id
        else:
            session_id = str(uuid4())
            # We make the session_id sticky to the agent instance if no session_id is provided
            team.session_id = session_id

    log_debug(f"Session ID: {session_id}", center=True)

    # Use the default user_id when necessary
    if user_id is None or user_id == "":
        user_id = team.user_id

    return session_id, user_id


def _initialize_session_state(
    team: "Team",
    session_state: Dict[str, Any],
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Initialize the session state for the team."""
    if user_id:
        session_state["current_user_id"] = user_id
    if session_id is not None:
        session_state["current_session_id"] = session_id
    if run_id is not None:
        session_state["current_run_id"] = run_id
    return session_state


def _has_async_db(team: "Team") -> bool:
    """Return True if the db the team is equipped with is an Async implementation"""
    return team.db is not None and isinstance(team.db, AsyncBaseDb)


def _resolve_models(team: "Team") -> None:
    """Resolve model strings to Model instances."""
    from agno.metrics import ModelType

    if team.model is not None:
        team.model = get_model(team.model)
        if team.model is not None:
            team.model.model_type = ModelType.MODEL
    if team.reasoning_model is not None:
        team.reasoning_model = get_model(team.reasoning_model)
        if team.reasoning_model is not None:
            team.reasoning_model.model_type = ModelType.REASONING_MODEL
    if team.parser_model is not None:
        team.parser_model = get_model(team.parser_model)
        if team.parser_model is not None:
            team.parser_model.model_type = ModelType.PARSER_MODEL
    if team.output_model is not None:
        team.output_model = get_model(team.output_model)
        if team.output_model is not None:
            team.output_model.model_type = ModelType.OUTPUT_MODEL

    # Follow-up slots resolve strings like the siblings but keep the instance's
    # model_type: follow-up metrics are attributed explicitly at the call site, and
    # the same instance may also serve as the main model.
    if team.followup_model is not None:
        team.followup_model = get_model(team.followup_model)
    if isinstance(team.followups, FollowupConfig) and isinstance(team.followups.model, str):
        # Resolve on a copy: one config object may be shared across components.
        team.followups = replace(team.followups, model=get_model(team.followups.model))

    if team.fallback_config is not None:
        team.fallback_config.resolve_models()

    from agno.compaction.compaction import Compaction as _Compaction

    if isinstance(team.compaction, _Compaction) and team.compaction.model is None:
        team.compaction.model = team.model


def set_checkpoint(team: "Team") -> None:
    """Resolve the team's checkpoint setting. Mirrors agent.set_checkpoint.

    Constructor default is None so that OS-level inheritance can fill it. If
    still None at first run, fall back to "runs" (today's terminal-only
    behavior).

    "tools" is reserved for 3.0 (see ADR-006) and raises NotImplementedError.
    """
    if team.checkpoint is None:
        team.checkpoint = "runs"
    elif team.checkpoint == "tools":
        raise NotImplementedError(
            'checkpoint="tools" is reserved for the 3.0 runs-table split and not available yet. Use "tool-batch" or "runs".'
        )
    elif team.checkpoint not in ("runs", "tool-batch"):
        raise ValueError(
            f'Invalid checkpoint level: {team.checkpoint!r}. Expected one of: "runs", "tool-batch", "tools".'
        )


def initialize_team(team: "Team", debug_mode: Optional[bool] = None) -> None:
    # Make sure for the team, we are using the team logger
    use_team_logger()

    if team.delegate_to_all_members and team.respond_directly:
        log_warning(
            "`delegate_to_all_members` and `respond_directly` are both enabled. The task will be delegated to all members, but `respond_directly` will be disabled."
        )
        team.respond_directly = False
        # The mode has to follow, or the prompt keeps describing route while the run
        # holds the broadcast tool.
        from agno.team.mode import TeamMode

        team.mode = TeamMode.broadcast

    set_checkpoint(team)

    _set_default_model(team)

    # Set debug mode
    _set_debug(team, debug_mode=debug_mode)

    # Set the team ID if not set
    team.set_id()

    # Set the memory manager and session summary manager
    if team.update_memory_on_run or team.enable_agentic_memory or team.memory_manager is not None:
        _set_memory_manager(team)
    if team.enable_session_summaries or team.session_summary_manager is not None:
        _set_session_summary_manager(team)
    if team.compress_tool_results or team.compression_manager is not None:
        _set_compression_manager(team)
    if team.compaction is not None:
        set_compaction(team)
    # Offloading and tool-result compression cannot run together: compression
    # rewrites the tool messages that hold stored-result envelopes. Refuse the
    # combination loudly instead of silently favouring one of them.
    # Resolved when a setting is present or when a store exists.
    if team.offload_tool_results or team._result_store is not None:
        if team.compress_tool_results:
            raise ValueError(
                "offload_tool_results and compress_tool_results cannot be enabled together: "
                "compression rewrites the tool messages that hold stored-result envelopes. "
                "Disable one of the two."
            )
        _ensure_result_store(team)
    if team.learning is not None and team.learning is not False:
        _set_learning_machine(team)

    log_debug(f"Team ID: {team.id}", center=True)

    # Initialize formatter
    if team._formatter is None:
        team._formatter = SafeFormatter()

    # Only initialize members if they are a static list (not a callable factory)
    if isinstance(team.members, list):
        for member in team.members:
            _initialize_member(team, member, debug_mode=team.debug_mode)


def add_tool(team: "Team", tool: Union[Toolkit, Callable, Function, Dict]) -> None:
    from agno.tools.component import raise_if_component_tool
    from agno.utils.callables import is_callable_factory

    raise_if_component_tool(tool, "Team", "To let this team delegate to the component, add it to members=[...].")
    if is_callable_factory(team.tools, excluded_types=(Toolkit, Function)):
        raise RuntimeError(
            "Cannot add_tool() when tools is a callable factory. Use set_tools() to replace the factory."
        )
    if not team.tools:
        team.tools = []
    team.tools.append(tool)  # type: ignore[union-attr]


def set_tools(team: "Team", tools: Union[List[Union[Toolkit, Callable, Function, Dict]], Callable[..., List]]) -> None:
    from agno.tools.component import raise_if_component_tool
    from agno.utils.callables import is_callable_factory

    if is_callable_factory(tools, excluded_types=(Toolkit, Function)):
        team.tools = tools  # type: ignore[assignment]
        team._callable_tools_cache.clear()
    else:
        concrete_tools = list(tools) if tools else []  # type: ignore[arg-type]
        for tool in concrete_tools:
            raise_if_component_tool(
                tool, "Team", "To let this team delegate to the component, add it to members=[...]."
            )
        team.tools = concrete_tools


async def _connect_mcp_tools(team: "Team") -> None:
    """Connect the MCP tools to the agent."""
    if team.tools is not None and isinstance(team.tools, list):
        for tool in team.tools:
            # Alternate method of using isinstance(tool, MCPTools) to avoid imports
            if (
                hasattr(type(tool), "__mro__")
                and any(c.__name__ == "MCPTools" for c in type(tool).__mro__)
                and not tool.initialized  # type: ignore
            ):
                try:
                    # Connect the MCP server
                    await tool.connect()  # type: ignore
                    team._mcp_tools_initialized_on_run.append(tool)  # type: ignore[union-attr]
                except Exception as e:
                    log_warning(f"Error connecting tool: {str(e)}")


async def _disconnect_mcp_tools(team: "Team") -> None:
    """Disconnect the MCP tools from the agent."""
    for tool in team._mcp_tools_initialized_on_run:  # type: ignore[union-attr]
        try:
            await tool.close()
        except Exception as e:
            log_warning(f"Error disconnecting tool: {str(e)}")
    team._mcp_tools_initialized_on_run = []


def _connect_connectable_tools(team: "Team") -> None:
    """Connect tools that require connection management (e.g., database connections)."""
    if team.tools and isinstance(team.tools, list):
        for tool in team.tools:
            if (
                hasattr(tool, "requires_connect")
                and tool.requires_connect  # type: ignore
                and hasattr(tool, "connect")
                and tool not in team._connectable_tools_initialized_on_run  # type: ignore[operator]
            ):
                try:
                    tool.connect()  # type: ignore
                    team._connectable_tools_initialized_on_run.append(tool)  # type: ignore[union-attr]
                except Exception as e:
                    log_warning(f"Error connecting tool: {str(e)}")


def _disconnect_connectable_tools(team: "Team") -> None:
    """Disconnect tools that require connection management."""
    for tool in team._connectable_tools_initialized_on_run:  # type: ignore[union-attr]
        if hasattr(tool, "close"):
            try:
                tool.close()  # type: ignore
            except Exception as e:
                log_warning(f"Error disconnecting tool: {str(e)}")
    team._connectable_tools_initialized_on_run = []
