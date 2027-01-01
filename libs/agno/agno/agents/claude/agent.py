import copy
import os
import warnings
from dataclasses import field, fields
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncIterator,
    Awaitable,
    ClassVar,
    Dict,
    Iterator,
    List,
    Literal,
    Optional,
    Tuple,
    Union,
    cast,
)
from uuid import uuid4

from agno.agents._config import agent_dataclass
from agno.agents._hitl import live_native_run
from agno.agents._media import (
    accept_media,
    cleanup_run_media,
    inline_blocks,
    media_prompt_block,
    remember_uploads_root,
    remove_upload_folder,
    stage_media,
    stage_prior_media,
    uploads_root,
)
from agno.agents.base import (
    BaseExternalAgent,
    ExternalContinuation,
    ExternalRunMetricsEvent,
    ExternalRunResult,
    ExternalRunStructuredOutputEvent,
    ExternalRunWarningEvent,
    run_coroutine_sync,
)
from agno.db.base import AsyncBaseDb, BaseDb
from agno.exceptions import ModelProviderError, RunNotContinuableError
from agno.metrics import BaseMetrics, ModelMetrics, RunMetrics
from agno.models.message import Message
from agno.models.response import ToolExecution
from agno.run.agent import (
    RunContentEvent,
    RunOutput,
    RunOutputEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)
from agno.run.base import RunStatus
from agno.run.cancel import araise_if_cancelled
from agno.utils.log import log_debug, log_warning

if TYPE_CHECKING:
    from claude_agent_sdk import ClaudeAgentOptions
    from claude_agent_sdk.types import (
        EffortLevel,
        McpServerConfig,
        PermissionMode,
        SdkPluginConfig,
        SettingSource,
        SystemPromptCustom,
        SystemPromptFile,
        SystemPromptPreset,
        ToolsPreset,
    )


def _copy_config(value: Any) -> Any:
    """Copy configuration containers while preserving SDK callbacks and service objects."""
    if isinstance(value, dict):
        return {key: _copy_config(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy_config(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_copy_config(item) for item in value)
    return value


def _sdk() -> Any:
    """Lazy-import the claude_agent_sdk module."""
    try:
        import claude_agent_sdk  # type: ignore

        return claude_agent_sdk
    except ImportError as e:
        raise ImportError("claude-agent-sdk is required: pip install claude-agent-sdk") from e


# Result subtypes for limits the user configured; a retry would grant a fresh allowance.
_LIMIT_SUBTYPES = {"error_max_turns", "error_max_budget_usd", "error_max_structured_output_retries"}
_OAUTH_TOKEN_REFUSED = (
    "The Claude Code OAuth token was refused or has expired; make a new one with `claude setup-token`. "
    "No API key was used."
)
# RateLimitInfo.rate_limit_type values, as a person names the limit.
_CLAUDE_LIMITS = {
    "five_hour": "five-hour",
    "seven_day": "weekly",
    "seven_day_opus": "weekly Opus",
    "seven_day_sonnet": "weekly Sonnet",
    "overage": "extra usage",
}
# claude_agent_sdk.types.EffortLevel; Claude Code ignores any other value with only a warning on stderr.
_EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
# AssistantMessage.error values that fail the same way on every attempt.
_PERMANENT_ASSISTANT_ERRORS = {"authentication_failed", "billing_error", "invalid_request"}
# Claude Code settings for every run. A run ends when Claude Code ends its turn, and nothing calls
# Claude Code again when background work finishes. With the first setting Claude Code has no
# background option on its Bash and subagent tools, and a command that reaches its time limit is
# stopped. With the second Claude Code may give one foreground command a time limit of up to two
# hours; its own maximum is ten minutes. A run in a sandbox is still bounded by the sandbox's
# execution_timeout, which covers the whole turn.
_FOREGROUND_ENV = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1", "BASH_MAX_TIMEOUT_MS": "7200000"}
# Turns off Claude Code's auto-memory: the notes it keeps per working directory under ~/.claude/projects.
_AUTO_MEMORY_ENV = "CLAUDE_CODE_DISABLE_AUTO_MEMORY"


class ClaudeResultError(RuntimeError):
    """An error result from Claude Code, with the fields the SDK's own ResultError carries."""

    def __init__(
        self,
        message: str,
        *,
        subtype: Optional[str] = None,
        errors: Optional[List[str]] = None,
        api_error_status: Optional[int] = None,
        assistant_error: Optional[str] = None,
        subscription_limit: bool = False,
    ) -> None:
        super().__init__(message)
        self.subtype = subtype
        self.errors = errors
        self.api_error_status = api_error_status
        self.assistant_error = assistant_error
        # The agent's Claude subscription limit is reached; the same run fails the same way until it resets.
        self.subscription_limit = subscription_limit


async def _ask_user_question(sdk: Any, arguments: Dict[str, Any], native: Dict[str, Any]) -> Any:
    """Pause for Claude's AskUserQuestion as user feedback and hand the selections back to Claude.

    Claude reads the answers from the allowed tool input, keyed by question text; a multi-select answer
    is comma-separated. When every question is skipped, Claude is told the user declined to answer.
    """
    from agno.agents._hitl import current_bridge

    questions = arguments.get("questions")
    if (
        not isinstance(questions, list)
        or not questions
        or not all(isinstance(q, dict) and q.get("question") for q in questions)
    ):
        raise ValueError("AskUserQuestion has no questions to ask")
    asked = [
        {
            "question": str(q["question"]),
            "header": q.get("header"),
            "options": [
                {"label": str(o.get("label", "")), "description": o.get("description")}
                for o in q.get("options") or []
                if isinstance(o, dict)
            ],
            "multi_select": q.get("multiSelect") is True,
        }
        for q in questions
    ]
    selections = await current_bridge().ask("AskUserQuestion", arguments, native, asked)
    answers = {q["question"]: ", ".join(selected) for q, selected in zip(asked, selections) if selected}
    if not answers:
        return sdk.PermissionResultDeny(message="The user declined to answer these questions")
    return sdk.PermissionResultAllow(updated_input={**arguments, "answers": answers})


@agent_dataclass
class ClaudeAgent(BaseExternalAgent):
    """Adapter for the Claude Agent SDK (claude-agent-sdk).

    Wraps a per-run Claude Agent SDK client so it can be used with AgentOS
    endpoints or standalone via .run() / .print_response().

    The Claude Agent SDK runs Claude Code as a subprocess. Tool execution is handled
    internally by the SDK. tools selects built-in tools; allowed_tools pre-approves calls.

    A run ends when Claude Code ends its turn, so Claude Code runs every command and subagent in
    the foreground and the run waits for it. Claude Code may give one command a time limit of up
    to two hours. A run in a sandbox is still bounded by the sandbox's execution_timeout.

    Args:
        name: Display name for this agent.
        id: Unique identifier (auto-generated from name if not set).
        system_prompt: Optional system prompt for the agent.
        model: Model to use. Defaults to claude-sonnet-4-6 unless set in options.
        effort: Reasoning effort: "low", "medium", "high", "xhigh" or "max". Unset uses Claude Code's default.
        tools: Built-in tool names or the Claude Code tool preset. An empty list disables built-in tools.
        allowed_tools: Tool calls to auto-approve; this does not limit the available tool set.
        disallowed_tools: List of tools to block.
        permission_mode: SDK permission mode, such as "default", "acceptEdits" or "dontAsk".
        max_turns: Maximum number of turns.
        max_budget_usd: Maximum cost budget in USD.
        cwd: Working directory for the agent.
        keep_uploads: Keep files attached to a run under cwd/.agno/uploads/<run_id>/ after the run.
        mcp_servers: MCP server configurations for custom tools.
        output_schema: Pydantic model or JSON Schema for the final answer. The run content is the
            parsed model (a dict for a JSON Schema); the streamed text is Claude's reply around it.
        setting_sources: Filesystem settings to load; [] disables user/project/local settings and
            Claude Code's auto-memory for the working directory.
        strict_mcp_config: Use only explicitly configured MCP servers when True.
        skills: Available skill names, or "all". Include "Skill" when explicitly selecting tools.
        plugins: Native SDK plugin configurations.
        oauth_token: Run on a Claude subscription instead of an API key. Pass the token that
            `claude setup-token` prints. When set, the agent never uses ANTHROPIC_API_KEY, so an
            expired or refused token fails the run instead of billing the API key. Leave it
            unset to use the API key.
        options: Native ClaudeAgentOptions for advanced configuration. Non-None constructor
            fields override these options, including empty collections and False. Agno owns
            native session selection and token streaming; configure them through run/arun.
            Configuration containers are copied per run; callbacks and services retain identity.
        options_kwargs: Deprecated dictionary alternative to options. Cannot be combined with
            options. Retains legacy precedence over constructor fields; migrate to options
            for explicit constructor precedence. Conflicting runtime settings are rejected.
        retries: Number of times to retry a failed run. Cancelled runs, max_turns / max_budget_usd limits
            and errors that would fail again (authentication, billing, invalid requests) are not retried.
        delay_between_retries: Seconds to wait before each retry.
        exponential_backoff: Double the delay after each failed attempt.
        require_native_resume: Fail the run when the recorded native conversation cannot be resumed,
            instead of starting a new one with the history pasted into the prompt.
        strict_persistence: Fail the run when its row cannot be written, instead of logging the failure.
        sandbox: Run the whole Claude Code process in a computer from this sandbox each turn,
            such as DockerSandbox(image). Requires a PostgresDb on the agent or its AgentOS.

    Example:
        from agno.agents.claude import ClaudeAgent

        agent = ClaudeAgent(
            name="Claude Coder",
            allowed_tools=["Read", "Edit", "Bash"],
            permission_mode="acceptEdits",
            max_turns=10,
        )

        # Standalone usage
        agent.print_response("Read main.py and summarize it", stream=True)

        # Or deploy with AgentOS
        from agno.os import AgentOS
        AgentOS(agents=[agent])
    """

    # Model and instructions
    model: Optional[str] = None
    effort: Optional["EffortLevel"] = None
    system_prompt: Optional[Union[str, "SystemPromptPreset", "SystemPromptCustom", "SystemPromptFile"]] = None
    # Workspace and settings
    cwd: Optional[Union[str, Path]] = None
    # Keep attachments staged under cwd/.agno/uploads/<run_id>/ after the run instead of deleting them.
    keep_uploads: bool = False
    project_key: Optional[str] = None
    setting_sources: Optional[List["SettingSource"]] = None
    # Tools and permissions
    tools: Optional[Union[List[str], "ToolsPreset"]] = None
    allowed_tools: Optional[List[str]] = None
    disallowed_tools: Optional[List[str]] = None
    permission_mode: Optional["PermissionMode"] = None
    mcp_servers: Optional[Union[Dict[str, "McpServerConfig"], str, Path]] = None
    strict_mcp_config: Optional[bool] = None
    # Extensions
    skills: Optional[Union[List[str], Literal["all"]]] = None
    plugins: Optional[List["SdkPluginConfig"]] = None
    # Execution limits
    max_turns: Optional[int] = None
    max_budget_usd: Optional[float] = None
    # A Claude Code OAuth token; never shown, stored as a component config or sent to a sandbox as configuration.
    oauth_token: Optional[str] = field(default=None, repr=False)
    # Advanced native configuration
    options: Optional["ClaudeAgentOptions"] = None
    options_kwargs: Dict[str, Any] = field(default_factory=dict)

    _sdk_name: ClassVar[str] = "claude-agent-sdk"
    _sandbox_runtime: ClassVar[Optional[str]] = "claude"
    _storable: ClassVar[bool] = True
    _unstorable_fields: ClassVar[Dict[str, str]] = {
        "options": "native ClaudeAgentOptions carry callbacks and services; use the named parameters instead",
        "options_kwargs": "deprecated; use the named parameters instead",
        "oauth_token": "a credential; set it on the agent in the serving AgentOS's code",
    }
    _subscription_blocked_env: ClassVar[Tuple[str, ...]] = (
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
    )
    # Key under which the SDK session id is stored in the Agno session.
    _SESSION_KEY = "claude_sdk_session_id"
    _store_warning_logged: bool = field(default=False, init=False, repr=False)
    _warn_unstable_project_key: bool = field(default=False, init=False, repr=False)
    _store_skipped_logged: bool = field(default=False, init=False, repr=False)
    _supports_output_schema: ClassVar[bool] = True
    _reports_all_output: ClassVar[bool] = True
    _STRUCTURED_OUTPUT_TOOL = "StructuredOutput"
    # Message.provider_data key holding the SDK session id and transcript uuid behind a message.
    _MESSAGE_REF_KEY = "claude_sdk"
    _CONTINUE_PROMPT = "Continue from where you left off."

    # Fallback Agno session_id -> SDK session id map, used when no db is configured.
    _sdk_session_ids: Dict[str, str] = field(default_factory=dict, init=False, repr=False)

    @property
    def _uses_native_hitl(self) -> bool:
        opts = self._option_values()
        mode = self.permission_mode if self.permission_mode is not None else opts.get("permission_mode")
        mode = self.options_kwargs.get("permission_mode", mode)
        return (
            self.db is not None
            and mode not in ("bypassPermissions", "dontAsk")
            and not opts.get("can_use_tool")
            and not opts.get("permission_prompt_tool_name")
        )

    def __post_init__(self) -> None:
        if self.options is not None and self.options_kwargs:
            raise ValueError("Use options or options_kwargs, not both.")
        if self.options is not None and not isinstance(self.options, _sdk().ClaudeAgentOptions):
            raise TypeError("options must be a claude_agent_sdk.ClaudeAgentOptions instance.")
        if self.options_kwargs:
            warnings.warn(
                "options_kwargs is deprecated; use options=ClaudeAgentOptions(...) or named parameters. "
                "Named parameters override options; options_kwargs retains legacy precedence.",
                DeprecationWarning,
                stacklevel=2,
            )
        self._validate_runtime_options(self._option_values())
        if self.effort is not None and self.effort not in _EFFORT_LEVELS:
            raise ValueError(f"effort must be one of {', '.join(_EFFORT_LEVELS)}, not {self.effort!r}.")
        if self._effective_model() is None:
            # Like a native model's default id: the default is what the SDK runs and the run records.
            self.model = "claude-sonnet-4-6"
        # Without id or name, get_id() is random per process, so the default key cannot be shared across replicas.
        self._warn_unstable_project_key = self.project_key is None and self.id is None and self.name is None
        super().__post_init__()
        if self.project_key is None:
            self.project_key = self.get_id()

    def _subscription_env(self) -> Optional[Dict[str, str]]:
        return {"CLAUDE_CODE_OAUTH_TOKEN": self.oauth_token.strip()} if self.oauth_token is not None else None

    def _check_subscription(self) -> None:
        if self.oauth_token is not None and not self.oauth_token.strip():
            raise ValueError(
                f"{self.get_id()} is set to run on a Claude subscription, but its OAuth token is empty. Make one with "
                "`claude setup-token`. ANTHROPIC_API_KEY was not used."
            )

    def _signed_in_with_oauth_token(self) -> bool:
        """Whether Claude Code has only an OAuth token to sign in with, here or inside a sandbox."""
        if self.oauth_token is not None:
            return True
        return bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")) and not os.environ.get("ANTHROPIC_API_KEY")

    def _subscription_limit(self, error: ClaudeResultError, limit_reached: Any) -> ClaudeResultError:
        """The error to raise for a failed run: one that says the subscription limit is reached, when it is.

        Claude Code reports the limit with a rate limit event whose ``status`` is "rejected" and
        that names the limit and when it resets. A temporary 429, which a retry can pass, carries
        the same ``error == "rate_limit"`` on its assistant message and a rejected event too. Its
        event names no limit, or names the one Claude Code worked out from the usage so far, with
        the share of it used; it is left as it is. So is an agent on an API key: its rate limits
        are the API's.
        """
        from agno.agents._limits import limit_message, note_possible_limit

        if not self._signed_in_with_oauth_token():
            return error
        used = getattr(limit_reached, "utilization", None)
        reached = (
            limit_reached is not None
            # Only a subscription limit is named. Claude Code says of the unnamed one: "not your usage limit".
            and getattr(limit_reached, "rate_limit_type", None) is not None
            # A limit named with part of it still unused is a warning about usage, not the limit reached.
            and not (isinstance(used, (int, float)) and used < 1)
            # With extra usage allowed the run carried on, so a later failure is about something else.
            and getattr(limit_reached, "overage_status", None) not in ("allowed", "allowed_warning")
            and error.subtype not in _LIMIT_SUBTYPES
        )
        if not reached:
            note_possible_limit(self.get_id(), error)
            return error
        window = _CLAUDE_LIMITS.get(str(getattr(limit_reached, "rate_limit_type", None)))
        return ClaudeResultError(
            limit_message(
                self.get_id(), "Claude", window, getattr(limit_reached, "resets_at", None), str(error), "Claude Code"
            ),
            subtype=error.subtype,
            errors=error.errors,
            api_error_status=error.api_error_status,
            assistant_error=error.assistant_error,
            subscription_limit=True,
        )

    def _run_model(self) -> Tuple[Optional[str], Optional[str]]:
        return self._effective_model(), "Anthropic"

    def _effective_model(self) -> Optional[str]:
        """The model the SDK is asked to run, in the precedence _build_options applies."""
        return self.options_kwargs.get("model") or self.model or self._option_values().get("model")

    def _option_values(self) -> Dict[str, Any]:
        if self.options is not None:
            return {item.name: getattr(self.options, item.name) for item in fields(self.options) if item.init}
        return dict(self.options_kwargs)

    @staticmethod
    def _effective_access_settings(config: Dict[str, Any]) -> Dict[str, Any]:
        """Tool and permission settings of a live or stored configuration, with the precedence a run uses."""
        options = config.get("options")
        legacy = config.get("options_kwargs") or {}
        if options is not None:
            merged = {item.name: getattr(options, item.name) for item in fields(options) if item.init}
        else:
            merged = dict(legacy)
        for name in ("tools", "disallowed_tools", "permission_mode", "mcp_servers", "plugins"):
            if config.get(name) is not None:
                merged[name] = config[name]
        merged.update(legacy)
        return merged

    @staticmethod
    def _validate_runtime_options(opts: Dict[str, Any]) -> None:
        for name in ("resume", "session_id", "continue_conversation", "fork_session"):
            if opts.get(name):
                raise ValueError(
                    f"ClaudeAgent manages {name}; use run/arun(session_id=...) for conversation continuity."
                )
        # Raw CLI arguments must not bypass the same session/streaming contract.
        reserved_flags = {"resume", "session-id", "continue", "fork-session", "include-partial-messages"}
        for flag in opts.get("extra_args", {}):
            if flag.lstrip("-") in reserved_flags:
                raise ValueError(f"ClaudeAgent manages extra_args[{flag!r}]; use run/arun configuration instead.")

    def _transcript_store(self, agno_session_id: Optional[str]) -> Optional[Any]:
        """The transcript store for this run, or None when transcripts stay on local disk.

        No store is attached when the database lacks transcript storage, when the caller
        supplies a session_store of their own, or when file checkpointing is enabled, since
        the SDK refuses to combine the two.
        """
        if self.db is None or agno_session_id is None:
            return None
        base = AsyncBaseDb if isinstance(self.db, AsyncBaseDb) else BaseDb
        if type(self.db).append_transcript_entries is base.append_transcript_entries:
            if not self._store_warning_logged:
                log_warning(
                    f"{type(self.db).__name__} does not support Claude transcript storage, so transcripts stay on "
                    "this machine's disk and another replica cannot resume them. Use PostgresDb or SqliteDb "
                    "(sync or async) to store transcripts in the database."
                )
                self._store_warning_logged = True
            return None
        opts = self._option_values()
        if opts.get("session_store") is not None or "session_store" in self.options_kwargs:
            if not self._store_skipped_logged:
                log_debug("ClaudeAgent uses the configured session_store; Agno transcript storage is off.")
                self._store_skipped_logged = True
            return None
        if opts.get("enable_file_checkpointing"):
            if not self._store_skipped_logged:
                log_warning(
                    "ClaudeAgent cannot store transcripts in the database while enable_file_checkpointing is set; "
                    "transcripts stay on local disk and other replicas resume from Agno history only."
                )
                self._store_skipped_logged = True
            return None
        from agno.agents.claude.session_store import AgnoSessionStore

        store = AgnoSessionStore(self.db, self.project_key or self.get_id(), agno_session_id)
        if self._warn_unstable_project_key:
            log_warning(
                f"ClaudeAgent has no id, name or project_key; transcripts are stored under the generated key "
                f"'{self.project_key}' and other processes will not resume them. Set id or project_key."
            )
            self._warn_unstable_project_key = False
        return store

    def _build_options(
        self,
        *,
        streaming: bool = False,
        resume: Optional[str] = None,
        agno_session_id: Optional[str] = None,
        session_store: Optional[Any] = None,
        output_schema: Optional[Any] = None,
    ) -> Any:
        """Build ClaudeAgentOptions from agent config.

        The transcript store is taken from session_store when given, otherwise created for
        agno_session_id.
        """
        sdk = _sdk()

        opts = self._option_values()
        self._validate_runtime_options(opts)
        for name in (
            "system_prompt",
            "model",
            "effort",
            "tools",
            "allowed_tools",
            "disallowed_tools",
            "permission_mode",
            "max_turns",
            "max_budget_usd",
            "cwd",
            "mcp_servers",
            "setting_sources",
            "strict_mcp_config",
            "skills",
            "plugins",
        ):
            value = getattr(self, name)
            if value is not None:
                opts[name] = value
        if output_schema is not None:
            opts["output_format"] = {
                "type": "json_schema",
                "schema": self._output_json_schema(output_schema, "anthropic"),
            }

        # Keep the old dictionary's precedence during migration, without allowing it to
        # override the native session selected by Agno or disable requested streaming.
        opts.update(self.options_kwargs)
        subscription = self._subscription_env()
        if subscription is not None:
            self._check_subscription()
            # Claude Code inherits this process's environment, where a variable cannot be removed:
            # an empty value is one it does not use.
            opts["env"] = {
                **(opts.get("env") or {}),
                **{name: "" for name in self._subscription_blocked_env},
                **subscription,
            }
        # A variable set in the agent's options or in this process's environment keeps its value.
        # An empty value is one Claude Code does not use, so it counts as not set.
        env = dict(opts.get("env") or {})
        for name, value in _FOREGROUND_ENV.items():
            preset = env[name] if name in env else os.environ.get(name)
            if not preset:
                env[name] = value
            elif preset != value:
                log_debug(f"ClaudeAgent keeps {name}={preset}; its own setting would be {value}")
        # setting_sources=[] asks for an agent that loads nothing from the host. Claude Code's
        # auto-memory is not a setting source, so it would still load the notes kept for this cwd.
        sources = opts.get("setting_sources")
        if sources is not None and len(sources) == 0:
            if not (env.get(_AUTO_MEMORY_ENV) or os.environ.get(_AUTO_MEMORY_ENV)):
                env[_AUTO_MEMORY_ENV] = "1"
        opts["env"] = env
        partial = opts.get("include_partial_messages", False)
        if (partial and not streaming) or ("include_partial_messages" in self.options_kwargs and partial != streaming):
            raise ValueError("ClaudeAgent manages include_partial_messages; use run/arun(stream=...).")
        opts["include_partial_messages"] = streaming
        opts["resume"] = resume
        opts = _copy_config(opts)
        # Echo the prompt with its transcript uuid so a run can later be continued from it.
        opts["extra_args"] = {"replay-user-messages": None, **(opts.get("extra_args") or {})}
        store = session_store if session_store is not None else self._transcript_store(agno_session_id)
        if store is not None:
            opts["session_store"] = store
        if self._uses_native_hitl:
            from agno.agents._hitl import current_bridge

            async def can_use_tool(name: str, arguments: Dict[str, Any], context: Any) -> Any:
                native = {"sdk": "claude", "tool_call_id": getattr(context, "tool_use_id", None)}
                if name == "AskUserQuestion":
                    return await _ask_user_question(sdk, arguments, native)
                allowed = await current_bridge().request(name, arguments, native)
                if allowed:
                    return sdk.PermissionResultAllow(updated_input=arguments)
                return sdk.PermissionResultDeny(message="The user rejected this action")

            opts["can_use_tool"] = can_use_tool
        return sdk.ClaudeAgentOptions(**opts)

    # ---------------------------------------------------------------------------
    # Agno session <-> SDK session mapping
    # ---------------------------------------------------------------------------

    def _get_sdk_session_id(self, session: Any, session_id: Optional[str]) -> Optional[str]:
        if session is not None and session.session_data:
            sdk_session_id = session.session_data.get(self._SESSION_KEY)
            if sdk_session_id:
                return str(sdk_session_id)
        if session_id:
            return self._sdk_session_ids.get(session_id)
        return None

    def _remember_sdk_session(self, session: Any, session_id: Optional[str], sdk_session_id: Optional[str]) -> None:
        """Stash the SDK session id on the session (persisted by the base class) and in memory."""
        if not sdk_session_id:
            return
        if session is not None:
            if session.session_data is None:
                session.session_data = {}
            session.session_data[self._SESSION_KEY] = sdk_session_id
        if session_id:
            self._sdk_session_ids[session_id] = sdk_session_id

    def _forget_sdk_session(self, session: Any, session_id: Optional[str]) -> None:
        if session is not None and session.session_data:
            session.session_data.pop(self._SESSION_KEY, None)
        if session_id:
            self._sdk_session_ids.pop(session_id, None)

    def _media_workspace(self) -> Optional[Union[str, Path]]:
        """Stage files in the workspace selected by the same precedence as SDK options."""
        cwd = self.cwd if self.cwd is not None else self._option_values().get("cwd")
        return self.options_kwargs.get("cwd", cwd)

    def _media_kwargs(self, **media: Any) -> Dict[str, Any]:
        """Images and files are written under cwd/.agno/uploads/<run_id>/ and named in the prompt.
        Images and PDFs also travel inside the message as content blocks, so Claude Code sees them
        without reading the file back through a tool; other files it opens with its Read tool.
        Audio and video are rejected."""
        return accept_media(media)

    async def _aquery(
        self, input: Any, history: Optional[List[Dict[str, Any]]], *, streaming: bool, **kwargs: Any
    ) -> AsyncIterator[Any]:
        """Stage attachments for the run, query, then remove them unless keep_uploads is set."""
        workspace = self._media_workspace()
        media = kwargs.pop("media", None)
        run_id = kwargs.get("run_id") or str(uuid4())
        kwargs["run_id"] = run_id
        staged: List[Any] = []
        restaged: List[Path] = []
        prepared = False
        created_root = False
        try:
            if media:
                created_root = not uploads_root(workspace, run_id).exists()
                staged = stage_media(workspace, run_id, media)
            if staged:
                remember_uploads_root(kwargs.get("session"), workspace)
            if staged and input is not None:
                kwargs["inline_media"] = inline_blocks(staged)
                input = f"{input}{media_prompt_block(staged)}"
            # Restore earlier inputs in this workspace and describe any relocated paths.
            continuation: Optional[ExternalContinuation] = kwargs.get("continuation")
            restaged, moved_note = stage_prior_media(
                workspace,
                kwargs.get("session"),
                exclude_run_id=run_id,
                until_run_id=continuation.source_run_id if continuation is not None else None,
            )
            if moved_note and input is not None:
                input = f"{input}{moved_note}"
            prepared = True
            async for message in self._aquery_sdk(input, history, streaming=streaming, **kwargs):
                yield message
        finally:
            if not self.keep_uploads or not prepared:
                cleanup_run_media(workspace, run_id, staged, created_root)
                for folder in restaged:
                    remove_upload_folder(folder)

    async def _aquery_sdk(
        self, input: Any, history: Optional[List[Dict[str, Any]]], *, streaming: bool, **kwargs: Any
    ) -> AsyncIterator[Any]:
        """Run a client against the SDK session tied to this Agno session, recording its id.

        Without transcript storage on the db, the SDK transcript lives on local disk under the
        agent's cwd, so a stored id may not be resumable (another host, changed cwd, deleted
        transcript). If the SDK reports the session as missing before any message arrives, start
        a fresh SDK session seeded with the Agno history; other failures keep the stored id.
        """
        sdk = _sdk()
        session = kwargs.get("session")
        session_id = kwargs.get("session_id")
        run_state = kwargs.get("run_state")
        continuation: Optional[ExternalContinuation] = kwargs.get("continuation")
        store = self._transcript_store(session.session_id) if session is not None else None
        if continuation is not None:
            resume = await self._afork_sdk_session(continuation.anchor, store)
        else:
            resume = self._get_sdk_session_id(session, session_id)
        self._check_native_resume(resume, session)

        while True:
            if run_state is not None:
                run_state.clear()
            options = self._build_options(
                streaming=streaming, resume=resume, session_store=store, output_schema=kwargs.get("output_schema")
            )
            prompt = self._build_prompt(input, history, resumed=resume is not None)
            prompt_uuid = str(uuid4())
            request = self._prompt_message(prompt, kwargs.get("inline_media"), prompt_uuid)
            received = False
            assistant_error: Optional[str] = None
            # The last rate limit report that said a limit is reached, when Claude Code sent one.
            limit_reached: Any = None
            run_id = kwargs.get("run_id") or str(uuid4())
            client = sdk.ClaudeSDKClient(options=options)
            try:
                await client.connect()
                await araise_if_cancelled(run_id)
                await client.query(request)
                self._set_run_handle(run_id, client)
                async for message in self._aprompt_response(sdk, client, prompt_uuid, run_id):
                    self._record_message_ref(sdk, message, run_state)
                    if isinstance(message, sdk.UserMessage) and not self._tool_result_ids(sdk, message):
                        # The echoed prompt is bookkeeping only; adapters never see it.
                        continue
                    if isinstance(message, sdk.AssistantMessage) and getattr(message, "error", None):
                        assistant_error = message.error
                    reported = getattr(message, "rate_limit_info", None)
                    if reported is not None:
                        limit_reached = reported if getattr(reported, "status", None) == "rejected" else None
                    if isinstance(message, sdk.ResultMessage):
                        try:
                            self._check_result_message(
                                sdk, message, assistant_error, oauth_token=self._signed_in_with_oauth_token()
                            )
                        except ClaudeResultError as error:
                            limited = self._subscription_limit(error, limit_reached)
                            if limited is error:
                                raise
                            raise limited from None
                    if not isinstance(message, sdk.SystemMessage):
                        received = True
                    if run_state is not None and self._is_other_output(sdk, message):
                        run_state["other_output"] = True
                    sdk_session_id = None
                    if isinstance(message, sdk.SystemMessage) and getattr(message, "subtype", None) == "init":
                        sdk_session_id = (getattr(message, "data", {}) or {}).get("session_id")
                    elif isinstance(message, sdk.ResultMessage):
                        sdk_session_id = getattr(message, "session_id", None)
                    if sdk_session_id:
                        self._remember_sdk_session(session, session_id, sdk_session_id)
                        if run_state is not None:
                            run_state["session_id"] = sdk_session_id
                    yield message
                return
            except Exception as e:
                await araise_if_cancelled(run_id)
                if (
                    self.require_native_resume
                    or resume is None
                    or received
                    or continuation is not None
                    or not self._is_missing_session(sdk, e)
                ):
                    raise
                log_warning(
                    f"Claude SDK: could not resume session {resume} for session {session_id}: {e}. Starting a new one."
                )
                self._forget_sdk_session(session, session_id)
                resume = None
            finally:
                self._clear_run_handle(run_id)
                await client.disconnect()

    async def _ainterrupt_run(self, handle: Any) -> None:
        await handle.interrupt()

    # ---------------------------------------------------------------------------
    # Continue from a message boundary
    # ---------------------------------------------------------------------------

    @staticmethod
    def _prompt_message(prompt: str, blocks: Optional[List[Dict[str, Any]]], prompt_uuid: str) -> Any:
        """The prompt as one user message that carries ``prompt_uuid``. Claude Code echoes the message
        back with that id when it takes the prompt in. With attachments the content is the text
        followed by the image and document blocks."""

        async def stream() -> AsyncIterator[Dict[str, Any]]:
            content: Any = [{"type": "text", "text": prompt}, *blocks] if blocks else prompt
            yield {
                "type": "user",
                "message": {"role": "user", "content": content},
                "parent_tool_use_id": None,
                "uuid": prompt_uuid,
            }

        return stream()

    async def _aprompt_response(self, sdk: Any, client: Any, prompt_uuid: str, run_id: str) -> AsyncIterator[Any]:
        """The messages of the run, ending with the result that answers the prompt sent as ``prompt_uuid``.

        Claude Code also runs turns it starts itself, and each ends with a result of its own. On a
        resumed conversation it first reports a background command that did not outlive the process
        that started it; the result of that notice is a success with no turn and no text, sent before
        the prompt is taken in. Such a result is not the answer: it is left out and reading goes on.
        """
        echoed = False
        while True:
            result: Any = None
            async for message in client.receive_response():
                if isinstance(message, sdk.UserMessage) and getattr(message, "uuid", None) == prompt_uuid:
                    echoed = True
                if isinstance(message, sdk.ResultMessage):
                    result = message
                    if self._started_by_claude_code(message, prompt_uuid, echoed):
                        break
                yield message
            if result is None:
                raise ClaudeResultError(
                    "Claude Code stopped before it answered this prompt. Anything it did before stopping is "
                    "recorded in this run. Run it again."
                )
            if not self._started_by_claude_code(result, prompt_uuid, echoed):
                return
            # A cancel that arrived during that turn ends the run here; the prompt is not waited for.
            await araise_if_cancelled(run_id)
            log_debug(f"Claude SDK: skipped the result of a turn Claude Code started before the prompt of run {run_id}")

    @staticmethod
    def _started_by_claude_code(result: Any, prompt_uuid: str, echoed: bool) -> bool:
        """Whether a result ends a turn Claude Code started itself, before it took the prompt in.

        Claude Code names what started a turn in the result's ``origin``. A turn that took the prompt
        in echoes the prompt first, and newer versions also name it in the result.
        """
        origin = getattr(result, "origin", None)
        kind = origin.get("kind") if isinstance(origin, dict) else None
        if kind is None or kind == "human" or echoed:
            return False
        named = list(getattr(result, "user_message_uuids", None) or [])
        named.append(getattr(result, "user_message_uuid", None))
        return prompt_uuid not in named

    @staticmethod
    def _is_other_output(sdk: Any, message: Any) -> bool:
        """Whether a message holds output that reaches the run as neither content nor a tool call:
        an assistant block that is not text, a tool call or thinking, such as the result of a tool
        Anthropic runs, or the compaction a ``/compact`` prompt asked for."""
        if isinstance(message, sdk.SystemMessage):
            compaction = (getattr(message, "data", {}) or {}).get("compact_metadata") or {}
            # Claude Code also compacts on its own during a turn; that is not the turn's work.
            return compaction.get("trigger") == "manual"
        if not isinstance(message, sdk.AssistantMessage) or not isinstance(getattr(message, "content", None), list):
            return False
        known = tuple(
            cls
            for cls in (sdk.TextBlock, sdk.ToolUseBlock, getattr(sdk, "ThinkingBlock", None))
            if isinstance(cls, type)
        )
        return any(not isinstance(block, known) for block in message.content)

    @staticmethod
    def _tool_result_ids(sdk: Any, message: Any) -> List[str]:
        content = getattr(message, "content", None)
        if not isinstance(content, list):
            return []
        return [block.tool_use_id for block in content if isinstance(block, sdk.ToolResultBlock)]

    def _record_message_ref(self, sdk: Any, message: Any, run_state: Optional[Dict[str, Any]]) -> None:
        """Remember which transcript uuid produced each top-level prompt, tool call, tool result and reply."""
        uuid = getattr(message, "uuid", None)
        if run_state is None or not uuid or getattr(message, "parent_tool_use_id", None):
            return
        # Transcript order: parallel tool results can arrive in a different order than their calls.
        order = run_state.setdefault("order", {})
        if uuid not in order:
            order[uuid] = len(order)
        if isinstance(message, sdk.AssistantMessage):
            run_state["final"] = uuid
            run_state["last"] = uuid
            run_state["final_text"] = (
                "".join(block.text for block in message.content if isinstance(block, sdk.TextBlock))
                if not any(isinstance(block, sdk.ToolUseBlock) for block in message.content)
                else None
            )
            for block in message.content:
                if isinstance(block, sdk.ToolUseBlock):
                    run_state[f"call:{block.id}"] = uuid
        elif isinstance(message, sdk.UserMessage):
            run_state["last"] = uuid
            result_ids = self._tool_result_ids(sdk, message)
            for tool_use_id in result_ids:
                run_state[f"result:{tool_use_id}"] = uuid
            if not result_ids:
                run_state.setdefault("prompt", uuid)

    def _annotate_run_output(self, run: RunOutput, run_state: Dict[str, Any]) -> None:
        """Store each message's transcript position and mark the end of each tool batch as a checkpoint.

        A fork keeps every transcript entry up to a position. Tool results from one batch of
        parallel calls can sit in the transcript in a different order than Agno lists them, so a
        checkpoint is only exposed where the kept messages and the kept transcript agree: at a
        tool result that is later in the transcript than every tool result before it and earlier
        than every tool result after it.
        """
        # The stream includes progress before tool calls. When the SDK identifies the final
        # answer in that stream, keep the progress in the events, out of the completed reply.
        answer = run_state.get("stream_result")
        if (
            run.status == RunStatus.completed
            and isinstance(run.content, str)
            and answer
            and answer == run_state.get("last_assistant_text")
            and run.content != answer
            and run.content.endswith(answer)
            and run.messages
            and run.messages[-1].content == run.content
        ):
            run.content = run.messages[-1].content = answer
        sdk_session_id = run_state.get("session_id")
        if not sdk_session_id or not run.messages:
            return
        if run.status in (RunStatus.error, RunStatus.cancelled):
            # The base class puts the error text in a synthetic assistant
            # message. It is not a transcript entry; retain the error in
            # run.content and end the messages at the work actually received.
            run.messages.pop()
            if run_state.get("final_text") and run_state.get("last") == run_state.get("final"):
                run.messages.append(Message(role="assistant", content=run_state["final_text"]))
        order: Dict[str, int] = run_state.get("order") or {}
        last = len(run.messages) - 1
        for index, message in enumerate(run.messages):
            if (message.provider_data or {}).get(self._MESSAGE_REF_KEY):
                continue
            if message.role == "user":
                key = "prompt"
            elif message.role == "tool":
                key = f"result:{message.tool_call_id}"
            elif message.tool_calls:
                key = f"call:{message.tool_calls[0].get('id')}"
            elif index == last:
                key = "final"
            else:
                continue
            uuid = run_state.get(key)
            if uuid is None:
                continue
            ref: Dict[str, Any] = {"session_id": sdk_session_id, "uuid": uuid}
            if uuid in order:
                ref["position"] = order[uuid]
            message.provider_data = {**(message.provider_data or {}), self._MESSAGE_REF_KEY: ref}
        for message in run.messages:
            if message.role == "tool":
                message.checkpoint_status = None
                message.checkpoint_created_at = None
        for index in self._checkpoint_indexes(run.messages):
            message = run.messages[index]
            message.checkpoint_status = RunStatus.running.value
            message.checkpoint_created_at = message.created_at

    def _ref(self, message: Message) -> Optional[Dict[str, Any]]:
        return (message.provider_data or {}).get(self._MESSAGE_REF_KEY)

    @staticmethod
    def _tool_batches(messages: List[Message]) -> List[List[int]]:
        """Zero-based indexes of tool results, grouped into batches issued before the next reply.

        Parallel calls produce one batch; a fork can only keep a batch whole, because its results
        may sit in the transcript in a different order than Agno lists them.
        """
        batches: List[List[int]] = []
        current: List[int] = []
        last_result_position: Optional[int] = None
        for index, message in enumerate(messages):
            if message.role == "tool":
                current.append(index)
                position = ((message.provider_data or {}).get("claude_sdk") or {}).get("position")
                if position is not None:
                    last_result_position = max(last_result_position or -1, position)
            elif message.role == "assistant" and message.tool_calls:
                # A call issued before the previous result arrived belongs to the same parallel batch;
                # a call issued after it starts a new, sequential step.
                position = ((message.provider_data or {}).get("claude_sdk") or {}).get("position")
                parallel = (
                    current
                    and position is not None
                    and last_result_position is not None
                    and position < last_result_position
                )
                if current and not parallel:
                    batches.append(current)
                    current = []
                    last_result_position = None
            else:
                if current:
                    batches.append(current)
                current = []
                last_result_position = None
        if current:
            batches.append(current)
        return batches

    def _checkpoint_indexes(self, messages: List[Message]) -> List[int]:
        """Zero-based indexes of the last tool result of each batch: the only places a fork is exact."""
        return [
            batch[-1] for batch in self._tool_batches(messages) if all(self._ref(messages[index]) for index in batch)
        ]

    def _batch_end(self, messages: List[Message], index: int) -> int:
        """Move a boundary inside a batch of tool results to the end of that batch."""
        if index <= 0 or index > len(messages) or messages[index - 1].role != "tool":
            return index
        for batch in self._tool_batches(messages):
            if index - 1 in batch:
                return batch[-1] + 1
        return index

    def _batch_anchor(self, messages: List[Message], index: int) -> Optional[Dict[str, Any]]:
        """The transcript entry a fork must keep up to so the whole batch ending at index is kept."""
        for batch in self._tool_batches(messages):
            if index - 1 in batch:
                refs = [self._ref(messages[i]) or {} for i in batch]
                if not all(refs):
                    return None
                return max(refs, key=lambda r: r.get("position", -1)) or None
        return self._ref(messages[index - 1])

    async def _afork_sdk_session(self, anchor: Dict[str, Any], store: Any) -> Optional[str]:
        """Fork the stored SDK transcript at the anchor; None starts a fresh SDK session."""
        if store is None:
            raise RunNotContinuableError("Continuing a ClaudeAgent run requires a database with transcript storage")
        up_to: Optional[str] = anchor["uuid"]
        if anchor.get("before"):
            key = {"project_key": store.project_key, "session_id": anchor["session_id"]}
            entries = await store.load(key) or []
            entry = next((entry for entry in entries if entry.get("uuid") == up_to), None)
            if entry is None:
                raise RunNotContinuableError(f"Claude SDK transcript entry {up_to} was not found")
            up_to = entry.get("parentUuid")
            if up_to is None:
                return None
        forked = await _sdk().fork_session_via_store(
            store, anchor["session_id"], directory=self.cwd, up_to_message_id=up_to
        )
        return forked.session_id

    def _build_continuation(
        self,
        source: RunOutput,
        *,
        continue_from: Union[int, Literal["end", "last_user"]],
        fork: bool,
        input: Optional[str],
    ) -> Tuple[Any, str, ExternalContinuation]:
        """Resolve a boundary in a stored run into the prompt, run id and kept transcript for the replay."""
        from agno.agent._run import _resolve_continue_from
        from agno.utils.message import safe_truncation_index

        status = getattr(source.status, "value", source.status)
        if status == RunStatus.cancelled.value:
            raise RunNotContinuableError(f"Cannot continue run {source.run_id}: run is cancelled")
        if not fork and status == RunStatus.completed.value:
            # Like native agents: a finished run is never rewritten in place. Its continuation is a
            # new sibling run with fork lineage, which also keeps the background path's PENDING row new.
            fork = True
        messages = source.messages or []
        if not messages:
            raise ValueError("The run has no messages to continue from")
        requested = _resolve_continue_from(source, continue_from=continue_from)
        index = 0 if requested == 0 else safe_truncation_index(messages, requested)
        if not 0 <= index <= len(messages):
            raise ValueError(f"continue_from must resolve to a message boundary between 0 and {len(messages)}")
        index = self._batch_end(messages, index)
        # The boundary message decides the mode: a user message without new input is replayed from
        # just before it; index 0 drops everything and needs new input; anything else continues after.
        boundary = messages[index - 1] if index > 0 else messages[0]
        ref = self._batch_anchor(messages, index) if boundary.role == "tool" else self._ref(boundary)
        if not ref:
            raise ValueError(
                "This run has no Claude SDK transcript position at that boundary; "
                "only runs recorded with transcript storage can be continued"
            )
        replay = index > 0 and input is None and boundary.role == "user"
        if index == 0:
            if input is None:
                raise ValueError("continue_from=0 drops the whole transcript; provide input to start the branch")
            prompt: Any = input
            kept: List[Any] = []
            tools = None
            record_input: Any = input
            before = True
        elif replay:
            prompt = boundary.content if boundary.content else None
            if prompt is None and index == 1 and source.input is not None:
                prompt = source.input.input_content
            if prompt is None:
                raise ValueError("The selected user message has no content to replay")
            kept = copy.deepcopy(messages[: index - 1])
            call_ids = {message.tool_call_id for message in kept if message.tool_call_id}
            tools = [copy.deepcopy(tool) for tool in source.tools or [] if tool.tool_call_id in call_ids] or None
            record_input = prompt
            before = True
        else:
            prompt = input or self._CONTINUE_PROMPT
            kept = copy.deepcopy(messages[:index])
            call_ids = {message.tool_call_id for message in kept if message.tool_call_id}
            tools = [copy.deepcopy(tool) for tool in source.tools or [] if tool.tool_call_id in call_ids] or None
            record_input = input
            before = False
        forked_from_message_index = source.forked_from_message_index
        # A fork cut before the messages it copied keeps only copied ones, so the work continued here is its own
        if forked_from_message_index is not None and forked_from_message_index > len(kept):
            forked_from_message_index = len(kept)
        continuation = ExternalContinuation(
            messages=kept,
            tools=tools,
            source_input=copy.deepcopy(source.input),
            record_input=record_input,
            anchor={"session_id": ref["session_id"], "uuid": ref["uuid"], "before": before},
            forked_from_run_id=source.run_id if fork else source.forked_from_run_id,
            forked_from_message_index=index if fork else forked_from_message_index,
            source_run_id=source.run_id,
        )
        return prompt, str(uuid4()) if fork else str(source.run_id), continuation

    @staticmethod
    def _check_continue_args(
        requirements: Any,
        updated_tools: Any,
        regenerate: bool,
        replace_original: Optional[bool],
        additional_instructions: Optional[str],
    ) -> None:
        if requirements or updated_tools:
            raise ValueError("ClaudeAgent runs have no human-in-the-loop requirements to resolve")
        if regenerate or replace_original is not None or additional_instructions is not None:
            raise ValueError("ClaudeAgent does not support regenerate; use continue_from='last_user' with fork=True")

    def continue_run(
        self,
        run_response: Optional[RunOutput] = None,
        *,
        run_id: Optional[str] = None,
        requirements: Optional[List[Any]] = None,
        updated_tools: Optional[List[ToolExecution]] = None,
        input: Optional[str] = None,
        continue_from: Union[int, Literal["end", "last_user"]] = "end",
        fork: bool = False,
        regenerate: bool = False,
        replace_original: Optional[bool] = None,
        additional_instructions: Optional[str] = None,
        stream: bool = False,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        **kwargs: Any,
    ) -> Union[RunOutput, Iterator[Union[RunOutputEvent, RunOutput]]]:
        """Continue a stored run from a message boundary by forking its SDK transcript there.

        continue_from accepts "end", "last_user" or a message index. With fork=True the replay is a new
        sibling run. A finished run is always continued as a new sibling run with fork lineage, as native
        agents do, whatever fork is set to. Files the agent changed are not rewound.
        """
        source = run_response or self.get_run_output(run_id or "", session_id, user_id)
        if live_native_run(source):
            from agno.agents._hitl import continue_run, sync_events

            continuation = continue_run(
                self,
                run_response,
                run_id=run_id,
                session_id=session_id,
                user_id=user_id,
                requirements=requirements,
                updated_tools=updated_tools,
                input=input,
                fork=fork,
                regenerate=regenerate,
                continue_from=continue_from,
                additional_instructions=additional_instructions,
                stream=stream,
            )
            return sync_events(continuation) if stream else run_coroutine_sync(continuation)
        self._check_continue_args(requirements, updated_tools, regenerate, replace_original, additional_instructions)
        source = run_response or self.get_run_output(run_id or "", session_id, user_id)
        if source is None:
            raise ValueError(f"Run {run_id} not found in session {session_id}")
        prompt, new_run_id, continuation = self._build_continuation(
            source, continue_from=continue_from, fork=fork, input=input
        )
        return self.run(
            prompt,
            stream=stream,
            session_id=source.session_id,
            user_id=user_id or source.user_id,
            run_id=new_run_id,
            continuation=continuation,
            **kwargs,
        )

    def acontinue_run(
        self,
        run_response: Optional[RunOutput] = None,
        *,
        run_id: Optional[str] = None,
        requirements: Optional[List[Any]] = None,
        updated_tools: Optional[List[ToolExecution]] = None,
        input: Optional[str] = None,
        continue_from: Union[int, Literal["end", "last_user"]] = "end",
        fork: bool = False,
        regenerate: bool = False,
        replace_original: Optional[bool] = None,
        additional_instructions: Optional[str] = None,
        stream: bool = False,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        **kwargs: Any,
    ) -> Any:
        """Async continue_run: returns a coroutine, or an async iterator when stream=True."""
        if regenerate:
            raise ValueError("Claude continuation does not support regenerate")
        resolved = kwargs.pop("_hitl_resolved", False)
        if self._uses_native_hitl and run_response is None and not resolved:

            async def dispatch():
                source = await self.aget_run_output(run_id or "", session_id, user_id)
                result = self.acontinue_run(
                    source,
                    run_id=run_id,
                    session_id=session_id,
                    user_id=user_id,
                    requirements=requirements,
                    updated_tools=updated_tools,
                    input=input,
                    continue_from=continue_from,
                    fork=fork,
                    regenerate=regenerate,
                    replace_original=replace_original,
                    additional_instructions=additional_instructions,
                    stream=stream,
                    _hitl_resolved=True,
                    **kwargs,
                )
                if stream:
                    async for event in result:
                        yield event
                else:
                    yield await result

            if stream:
                return dispatch()

            async def result():
                async for item in dispatch():
                    return item

            return result()
        if live_native_run(run_response):
            from agno.agents._hitl import continue_run

            return continue_run(
                self,
                run_response,
                run_id=run_id,
                session_id=session_id,
                user_id=user_id,
                requirements=requirements,
                updated_tools=updated_tools,
                stream=stream,
                input=input,
                fork=fork,
                regenerate=regenerate,
                continue_from=continue_from,
                additional_instructions=additional_instructions,
            )
        self._check_continue_args(requirements, updated_tools, regenerate, replace_original, additional_instructions)
        kwargs.pop("background_tasks", None)
        call = dict(
            run_response=run_response,
            run_id=run_id,
            input=input,
            continue_from=continue_from,
            fork=fork,
            session_id=session_id,
            user_id=user_id,
            **kwargs,
        )
        if stream:
            return self._acontinue_stream(**call)
        return self._acontinue(**call)

    async def _aresolve_continuation(
        self,
        run_response: Optional[RunOutput],
        run_id: Optional[str],
        session_id: Optional[str],
        user_id: Optional[str],
        continue_from: Union[int, Literal["end", "last_user"]],
        fork: bool,
        input: Optional[str],
    ) -> Tuple[RunOutput, Any, str, ExternalContinuation]:
        source = run_response or await self.aget_run_output(run_id or "", session_id, user_id)
        if source is None:
            raise ValueError(f"Run {run_id} not found in session {session_id}")
        prompt, new_run_id, continuation = self._build_continuation(
            source, continue_from=continue_from, fork=fork, input=input
        )
        return source, prompt, new_run_id, continuation

    async def _acontinue(
        self, *, run_response, run_id, input, continue_from, fork, session_id, user_id, **kwargs: Any
    ) -> RunOutput:
        source, prompt, new_run_id, continuation = await self._aresolve_continuation(
            run_response, run_id, session_id, user_id, continue_from, fork, input
        )
        run = self.arun(
            prompt,
            stream=False,
            session_id=source.session_id,
            user_id=user_id or source.user_id,
            run_id=new_run_id,
            continuation=continuation,
            **kwargs,
        )
        return await cast(Awaitable[RunOutput], run)

    async def _acontinue_stream(
        self, *, run_response, run_id, input, continue_from, fork, session_id, user_id, **kwargs: Any
    ) -> AsyncIterator[Any]:
        source, prompt, new_run_id, continuation = await self._aresolve_continuation(
            run_response, run_id, session_id, user_id, continue_from, fork, input
        )
        stream = self.arun(
            prompt,
            stream=True,
            session_id=source.session_id,
            user_id=user_id or source.user_id,
            run_id=new_run_id,
            continuation=continuation,
            **kwargs,
        )
        async for item in cast(AsyncIterator[Any], stream):
            yield item

    @staticmethod
    def _is_missing_session(sdk: Any, error: Exception) -> bool:
        """True when the resume target has no transcript, as opposed to a failed run such as an API error."""
        reported = [error, getattr(error, "result", None), *(getattr(error, "errors", None) or [])]
        if any("No conversation found" in str(part) for part in reported if part):
            return True
        # SDKs without ResultError report a missing transcript only as a bare exit-code ProcessError.
        result_error = getattr(sdk, "ResultError", None)
        return isinstance(error, sdk.ProcessError) and not (
            result_error is not None and isinstance(error, result_error)
        )

    @staticmethod
    def _mirror_warning(message: Any) -> Optional[Dict[str, Any]]:
        if getattr(message, "subtype", None) != "mirror_error":
            return None
        warning = {
            "type": "transcript_persistence_failed",
            "message": "The response completed, but part of its transcript could not be persisted. "
            "Resuming on another replica may lose context.",
            "error": str(getattr(message, "error", "") or (getattr(message, "data", {}) or {}).get("error", "")),
        }
        log_warning(warning["message"])
        return warning

    def _is_retryable_error(self, error: Exception) -> bool:
        if not super()._is_retryable_error(error):
            return False
        # Read by attribute so the SDK's own ResultError classifies the same way.
        if isinstance(error, RunNotContinuableError):
            return False
        if getattr(error, "subtype", None) in _LIMIT_SUBTYPES or getattr(error, "subscription_limit", False):
            return False
        if getattr(error, "api_error_status", None) in ModelProviderError.NON_RETRYABLE_STATUS_CODES:
            return False
        if getattr(error, "assistant_error", None) in _PERMANENT_ASSISTANT_ERRORS:
            return False
        cli_not_found = getattr(_sdk(), "CLINotFoundError", None)
        return cli_not_found is None or not isinstance(error, cli_not_found)

    def _metrics_from_result(self, message: Any) -> Optional[RunMetrics]:
        """Map the ResultMessage's usage and cost to RunMetrics.

        Like the native Anthropic model, input_tokens excludes the cached prefix, which is
        reported in cache_read_tokens and cache_write_tokens. Per-model entries come from the
        CLI's modelUsage map so subagents on other models are listed separately.
        """
        usage = getattr(message, "usage", None) or {}
        cost = getattr(message, "total_cost_usd", None)
        model_usage = getattr(message, "model_usage", None) or {}
        if not usage and not model_usage and cost is None:
            return None

        def _int(source: Dict[str, Any], *keys: str) -> int:
            for key in keys:
                if source.get(key) is not None:
                    return int(source[key])
            return 0

        details: List[ModelMetrics] = []
        for model_id, entry in model_usage.items():
            if not isinstance(entry, dict):
                continue
            entry_cost = entry.get("costUSD", entry.get("cost_usd"))
            input_tokens = _int(entry, "inputTokens", "input_tokens")
            output_tokens = _int(entry, "outputTokens", "output_tokens")
            details.append(
                ModelMetrics(
                    id=str(model_id),
                    provider="anthropic",
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    total_tokens=input_tokens + output_tokens,
                    cache_read_tokens=_int(entry, "cacheReadInputTokens", "cache_read_input_tokens"),
                    cache_write_tokens=_int(entry, "cacheCreationInputTokens", "cache_creation_input_tokens"),
                    cost=float(entry_cost) if entry_cost is not None else None,
                )
            )
        input_tokens = _int(usage, "input_tokens")
        output_tokens = _int(usage, "output_tokens")
        totals = BaseMetrics(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            cache_read_tokens=_int(usage, "cache_read_input_tokens"),
            cache_write_tokens=_int(usage, "cache_creation_input_tokens"),
            cost=float(cost) if cost is not None else None,
        )
        if not details:
            details.append(ModelMetrics(id=self._effective_model() or "", provider="anthropic", **totals.__dict__))
        additional: Dict[str, Any] = {}
        if getattr(message, "num_turns", None) is not None:
            additional["num_turns"] = int(message.num_turns)
        if getattr(message, "duration_api_ms", None) is not None:
            additional["api_duration"] = int(message.duration_api_ms) / 1000
        return self._build_metrics(totals, details, additional)

    @staticmethod
    def _check_result_message(
        sdk: Any, message: Any, assistant_error: Optional[str] = None, oauth_token: bool = False
    ) -> None:
        """Raise if the SDK reported an error result so the base class can surface it."""
        if not isinstance(message, sdk.ResultMessage):
            return
        is_error = bool(getattr(message, "is_error", False))
        subtype = getattr(message, "subtype", None)
        if is_error or (subtype and subtype != "success"):
            # `message.result` carries the human-readable error text in the
            # invalid-model case where subtype="success" but is_error=True.
            detail = (
                getattr(message, "errors", None)
                or getattr(message, "result", None)
                or getattr(message, "stop_reason", None)
            )
            status = getattr(message, "api_error_status", None)
            refused = oauth_token and (assistant_error == "authentication_failed" or status == 401)
            text = f"Claude SDK error (is_error={is_error}, subtype={subtype}): {detail}"
            raise ClaudeResultError(
                f"{text.rstrip('. ')}. {_OAUTH_TOKEN_REFUSED}" if refused else text,
                subtype=subtype,
                errors=getattr(message, "errors", None),
                api_error_status=getattr(message, "api_error_status", None),
                assistant_error=assistant_error,
            )

    async def _arun_adapter(
        self, input: Any, *, history: Optional[List[Dict[str, Any]]] = None, **kwargs: Any
    ) -> ExternalRunResult:
        """Non-streaming: collect all messages and return final content."""
        sdk = _sdk()

        warnings: List[Dict[str, Any]] = []
        assistant_text = ""
        final_result = ""
        tools: Dict[str, ToolExecution] = {}
        metrics: Optional[RunMetrics] = None
        structured_output: Any = None
        hidden_tool_ids: set = set()

        async for message in self._aquery(input, history, streaming=False, **kwargs):
            # Share the live accumulator so the base class can persist work
            # already completed if the SDK raises before returning a result.
            if kwargs.get("run_state") is not None:
                kwargs["run_state"]["tools"] = tools
            warning = self._mirror_warning(message)
            if warning is not None:
                warnings.append(warning)
            if isinstance(message, sdk.AssistantMessage):
                # Accumulate every text block; multiple blocks per message are valid
                for block in message.content:
                    if isinstance(block, sdk.TextBlock):
                        assistant_text += block.text
                    elif isinstance(block, sdk.ToolUseBlock):
                        if block.name == self._STRUCTURED_OUTPUT_TOOL:
                            hidden_tool_ids.add(block.id)
                            continue
                        tools[block.id] = ToolExecution(
                            tool_call_id=block.id,
                            tool_name=block.name,
                            tool_args=block.input,
                            parent_tool_call_id=getattr(message, "parent_tool_use_id", None),
                        )

            elif isinstance(message, sdk.UserMessage) and isinstance(message.content, list):
                for block in message.content:
                    if isinstance(block, sdk.ToolResultBlock):
                        if block.tool_use_id in hidden_tool_ids:
                            continue
                        tool = tools.setdefault(
                            block.tool_use_id,
                            ToolExecution(
                                tool_call_id=block.tool_use_id,
                                parent_tool_call_id=getattr(message, "parent_tool_use_id", None),
                            ),
                        )
                        result = block.content
                        tool.result = (
                            " ".join(getattr(item, "text", str(item)) for item in result)
                            if isinstance(result, list)
                            else str(result or "")
                        )
                        tool.tool_call_error = bool(getattr(block, "is_error", False))

            elif isinstance(message, sdk.ResultMessage):
                if hasattr(message, "result") and message.result:
                    final_result = str(message.result)
                metrics = self._metrics_from_result(message)
                structured_output = getattr(message, "structured_output", None)

        # Prefer ResultMessage.result, fall back to accumulated assistant text
        return ExternalRunResult(
            final_result or assistant_text,
            list(tools.values()) or None,
            warnings or None,
            metrics=metrics,
            structured_output=structured_output,
        )

    async def _arun_adapter_stream(
        self, input: Any, *, history: Optional[List[Dict[str, Any]]] = None, **kwargs: Any
    ) -> AsyncIterator[RunOutputEvent]:
        """Streaming: yield token-level events using include_partial_messages.

        With include_partial_messages=True, the SDK yields StreamEvent objects
        containing raw Anthropic API events (content_block_delta, etc.) alongside
        the normal complete messages. We use StreamEvent for token-level text
        streaming and tool call tracking, while still handling complete messages
        for tool results and session management.
        """
        sdk = _sdk()

        run_id = kwargs.get("run_id", str(uuid4()))

        # Track whether we got any StreamEvents (token-level streaming)
        got_stream_events = False
        # Track whether any text was emitted; a local command or a blocked prompt only has the result's text
        got_text = False
        # Track tool call IDs already emitted via AssistantMessage to avoid duplicates
        emitted_tool_ids: set = set()
        # Carry tool identity and delegation lineage forward to ToolCallCompleted.
        tool_info_map: Dict[str, Dict[str, Any]] = {}

        async for message in self._aquery(input, history, streaming=True, **kwargs):
            warning = self._mirror_warning(message)
            if warning is not None:
                yield ExternalRunWarningEvent(run_id=run_id, agent_id=self.get_id(), warning=warning)
            if isinstance(message, sdk.StreamEvent):
                got_stream_events = True
                event = message.event
                event_type = event.get("type", "")

                if event_type == "content_block_delta":
                    delta = event.get("delta", {})
                    delta_type = delta.get("type", "")

                    if delta_type == "text_delta":
                        # Token-level text streaming
                        text = delta.get("text", "")
                        if text:
                            got_text = True
                            yield RunContentEvent(
                                run_id=run_id,
                                agent_id=self.get_id(),
                                agent_name=self.name or "",
                                content=text,
                            )

            elif isinstance(message, sdk.ResultMessage):
                metrics = self._metrics_from_result(message)
                if metrics is not None:
                    yield ExternalRunMetricsEvent(run_id=run_id, agent_id=self.get_id(), metrics=metrics)
                structured_output = getattr(message, "structured_output", None)
                if structured_output is not None:
                    yield ExternalRunStructuredOutputEvent(
                        run_id=run_id, agent_id=self.get_id(), structured_output=structured_output
                    )
                elif got_text and isinstance(message.result, str) and message.result.strip():
                    if kwargs.get("run_state") is not None:
                        kwargs["run_state"]["stream_result"] = message.result
                elif not got_text and message.result:
                    yield RunContentEvent(
                        run_id=run_id,
                        agent_id=self.get_id(),
                        agent_name=self.name or "",
                        content=str(message.result),
                    )

            elif isinstance(message, sdk.AssistantMessage):
                if kwargs.get("run_state") is not None and not getattr(message, "parent_tool_use_id", None):
                    kwargs["run_state"]["last_assistant_text"] = "".join(
                        block.text for block in message.content if isinstance(block, sdk.TextBlock)
                    )
                # Always extract tool calls from complete AssistantMessage
                # (has full name + args). For text, only use if no StreamEvents.
                for block in message.content:
                    if isinstance(block, sdk.TextBlock):
                        if not got_stream_events and block.text:
                            got_text = True
                            yield RunContentEvent(
                                run_id=run_id,
                                agent_id=self.get_id(),
                                agent_name=self.name or "",
                                content=block.text,
                            )
                    elif isinstance(block, sdk.ToolUseBlock):
                        tool_name = getattr(block, "name", "unknown")
                        tool_input = getattr(block, "input", {})
                        tool_id = getattr(block, "id", str(uuid4()))
                        if tool_name == self._STRUCTURED_OUTPUT_TOOL:
                            emitted_tool_ids.add(tool_id)
                            continue
                        if tool_id not in emitted_tool_ids:
                            emitted_tool_ids.add(tool_id)
                            tool_args = tool_input if isinstance(tool_input, dict) else {"input": tool_input}
                            parent_tool_call_id = getattr(message, "parent_tool_use_id", None)
                            tool_info_map[tool_id] = {
                                "name": tool_name,
                                "args": tool_args,
                                "parent_tool_call_id": parent_tool_call_id,
                            }
                            yield ToolCallStartedEvent(
                                run_id=run_id,
                                agent_id=self.get_id(),
                                agent_name=self.name or "",
                                tool=ToolExecution(
                                    tool_call_id=tool_id,
                                    tool_name=tool_name,
                                    tool_args=tool_args,
                                    parent_tool_call_id=parent_tool_call_id,
                                ),
                            )

            elif isinstance(message, sdk.UserMessage):
                # Tool results arrive as ToolResultBlock inside UserMessage
                content = message.content
                if isinstance(content, list):
                    for block in content:
                        if isinstance(block, sdk.ToolResultBlock):
                            tool_use_id = getattr(block, "tool_use_id", str(uuid4()))
                            if tool_use_id in emitted_tool_ids and tool_use_id not in tool_info_map:
                                continue  # the structured output tool's acknowledgement
                            result_content = getattr(block, "content", "")
                            if isinstance(result_content, list):
                                result_str = " ".join(getattr(item, "text", str(item)) for item in result_content)
                            else:
                                result_str = str(result_content) if result_content else ""
                            # Look up tool name from the corresponding ToolCallStarted
                            info = tool_info_map.get(tool_use_id, {})
                            yield ToolCallCompletedEvent(
                                run_id=run_id,
                                agent_id=self.get_id(),
                                agent_name=self.name or "",
                                tool=ToolExecution(
                                    tool_call_id=tool_use_id,
                                    tool_name=info.get("name", ""),
                                    tool_args=info.get("args"),
                                    result=result_str,
                                    tool_call_error=bool(getattr(block, "is_error", False)),
                                    parent_tool_call_id=info.get(
                                        "parent_tool_call_id", getattr(message, "parent_tool_use_id", None)
                                    ),
                                ),
                            )
