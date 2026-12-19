import asyncio
import json
import os
import re
import warnings
from contextlib import asynccontextmanager, suppress
from copy import deepcopy
from dataclasses import dataclass, field, replace
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator, ClassVar, Dict, Iterator, List, Optional, Set, Tuple, Union
from uuid import uuid4

from agno.agents._config import agent_dataclass
from agno.agents._media import (
    accept_media,
    cleanup_run_media,
    media_prompt_block,
    remember_uploads_root,
    remove_upload_folder,
    stage_media,
    stage_prior_media,
    uploads_root,
)
from agno.agents.base import (
    COMPACTION_CLAIM_PREFIX,
    BaseExternalAgent,
    ExternalRunMetricsEvent,
    ExternalRunResult,
    ExternalRunStructuredOutputEvent,
    run_coroutine_sync,
)
from agno.agents.codex.options import ThreadOptions, TurnOptions
from agno.exceptions import RunCancelledException, SessionBusyError
from agno.metrics import ModelMetrics, RunMetrics
from agno.models.response import ToolExecution
from agno.run.agent import (
    RunContentEvent,
    RunOutputEvent,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
)
from agno.utils.log import log_debug, log_warning

if TYPE_CHECKING:
    from openai_codex import CodexConfig

    from agno.compaction.types import CompactionResult
    from agno.session.agent import AgentSession


def _sdk() -> Any:
    """Lazy-import the openai_codex module."""
    try:
        import openai_codex  # type: ignore

        return openai_codex
    except ImportError as e:
        raise ImportError("openai-codex is required: pip install openai-codex") from e


# Accept the CLI spellings as well as the SDK enum names for the sandbox setting.
_ACCESS_TOKEN_REFUSED = (
    "The Codex access token (CODEX_ACCESS_TOKEN) was refused or has expired; create a new one on the "
    "ChatGPT Enterprise workspace's Access tokens page. No API key was used."
)
# RateLimitWindow.window_duration_mins values, as a person names the limit.
_CODEX_LIMITS = {300: "five-hour", 10080: "weekly"}
# Stands for "read OPENAI_API_KEY from the environment" where None means "use no API key".
_FROM_ENV: Any = object()

_SANDBOX_ALIASES: Dict[str, str] = {
    "read_only": "read-only",
    "readonly": "read-only",
    "workspace_write": "workspace-write",
    "full_access": "full-access",
    "danger-full-access": "full-access",
    "danger_full_access": "full-access",
}


# thread_start-only options that thread_resume does not accept.
_START_ONLY_KEYS = {"ephemeral", "service_name", "session_start_source", "thread_source"}

# codexErrorInfo values that fail the same way on every attempt, or are limits a retry would bypass.
_PERMANENT_TURN_ERRORS = {
    "contextWindowExceeded",
    "sessionBudgetExceeded",
    "usageLimitExceeded",
    "unauthorized",
    "badRequest",
    "cyberPolicy",
    "misalignmentPolicyViolation",
    "tooManyDenials",
}
# JSON-RPC codes for requests the app-server rejects as malformed.
_PERMANENT_RPC_CODES = {-32700, -32600, -32601, -32602}
# Thread items a turn holds without producing output: the person's message, a hook's prompt, reasoning
# and the compaction Codex runs on its own.
_NOT_OUTPUT_ITEMS = {"userMessage", "hookPrompt", "reasoning", "contextCompaction"}


class CodexCompactionBusyError(SessionBusyError, RuntimeError):
    """A run is writing to the thread that a caller wants to compact."""


class CodexTurnError(RuntimeError):
    """A failed Codex turn, with the app-server's codexErrorInfo value when it sent a plain one."""

    def __init__(self, message: str, codex_error_info: Optional[str] = None) -> None:
        super().__init__(message)
        self.codex_error_info = codex_error_info


def _item_root(item: Any) -> Any:
    """Unwrap a pydantic RootModel (ThreadItem) to the concrete item."""
    return getattr(item, "root", item)


def _error_info(error: Any) -> Optional[str]:
    """The plain codexErrorInfo value of a TurnError. Structured variants (connection failures) give None."""
    info = _item_root(getattr(error, "codex_error_info", None))
    value = getattr(info, "value", info)
    return value if isinstance(value, str) else None


def _coerce_args(raw: Any) -> Optional[Dict[str, Any]]:
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {"input": parsed}
        except json.JSONDecodeError:
            return {"input": raw}
    return {"input": raw}


def _text_from_content(content: Any) -> Optional[str]:
    """Join the text parts of an MCP-style content list."""
    if not isinstance(content, list):
        return None
    texts: List[str] = []
    for part in content:
        text = part.get("text") if isinstance(part, dict) else getattr(part, "text", None)
        if text:
            texts.append(str(text))
    return "\n".join(texts) if texts else None


@dataclass
class _StreamState:
    """Bookkeeping for one streamed turn."""

    text_item_ids: Set[str] = field(default_factory=set)
    current_text_item: Optional[str] = None
    emitted_text: bool = False
    tool_info: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    error: Optional[str] = None
    error_info: Optional[str] = None
    usage_first: Any = None
    usage_last: Any = None
    # The turn's answer by the SDK's final_response rule, for output_schema parsing.
    final_answer: Optional[str] = None
    final_answer_phased: bool = False
    # The turn produced an item that is neither text nor a tool call, such as an image.
    other_output: bool = False


@dataclass
class _TurnOutcome:
    """What a non-streaming turn produced, collected from the app-server notifications."""

    status: Optional[str] = None
    error: Any = None
    items: List[Any] = field(default_factory=list)
    final_response: Optional[str] = None
    usage_first: Any = None
    usage_last: Any = None


@agent_dataclass
class CodexAgent(BaseExternalAgent):
    """Adapter for OpenAI Codex via the official Codex Python SDK (openai-codex).

    Wraps the Codex SDK so a Codex agent can be used with AgentOS endpoints or
    standalone via .run() / .print_response().

    The SDK bundles the Codex CLI and runs it locally as an app-server
    subprocess. Codex runs the full agent loop itself (shell commands, file
    edits, web search, MCP tools); this adapter translates its notifications
    into Agno run events and maps each Agno session to one Codex thread.

    Args:
        name: Display name for this agent.
        id: Unique identifier (auto-generated from name if not set).
        model: Codex model id. Defaults to gpt-5.6-luna unless set in thread_options or turn_options.
        instructions: Developer instructions appended to the Codex system prompt.
        base_instructions: Replaces the Codex built-in system prompt entirely.
        sandbox_mode: "read-only", "workspace-write" or "full-access". Defaults to the Codex default.
        approval_mode: Native SDK "auto_review" or "deny_all" behavior, when explicitly selected.
        approval_policy: Native Codex policy: "on-request", "untrusted", or "never".
            With a database, a request for user review pauses the run for confirmation in the chat.
        hitl_timeout: Seconds a permission request waits for confirmation in the chat, and a
            continuation client waits (default 900).
            Also bounds cumulative human waiting within a queued or sandboxed run.
        reasoning_effort: "minimal", "low", "medium", "high" or "xhigh".
        cwd: Working directory for the agent.
        keep_uploads: Keep files attached to a run under cwd/.agno/uploads/<run_id>/ after the run.
        ephemeral: Do not persist Codex thread files. Ephemeral threads cannot be resumed.
        output_schema: Pydantic model or JSON Schema for the final answer. The run content is the parsed
            model (a dict for a JSON Schema). A model is made strict (no extra keys, every field required).
        model_provider: Native Codex model provider name.
        service_tier: Service tier used for threads and turns.
        mcp_servers: Native MCP server configuration, replacing config["mcp_servers"].
        config: Native thread config overrides; unrelated to client process configuration.
        client_options: Native CodexConfig for the app-server process.
        thread_options: Typed native thread settings. Named non-None settings take precedence.
        turn_options: Typed native turn settings. Named non-None settings take precedence.
        codex_bin: Path to a specific Codex executable. Defaults to the bundled one.
        env: Environment variables for the Codex process. OPENAI_API_KEY automatically
            authenticates API-key sessions; existing non-API-key logins are preserved.
        auth_json: Run on a ChatGPT subscription instead of an API key, signed in with the ChatGPT
            sign-in (`auth.json`): the contents of the auth.json that `codex login` writes, as
            text or a mapping. Give each agent a sign-in of its own and use it nowhere else,
            because Codex replaces its tokens as it works. The agent then never uses
            OPENAI_API_KEY and runs one piece of work at a time: a run the durable queue owns
            waits its turn, as does a workflow step and a team member; any other run, direct or
            in the background, is refused at once with AgentBusyError. The refreshed sign-in is
            saved, encrypted, in the agent's database after every run.
        access_token: Run on a ChatGPT Enterprise workspace instead of an API key: a Codex access
            token created on the workspace's Access tokens page, given to Codex as
            CODEX_ACCESS_TOKEN. The agent then never uses OPENAI_API_KEY. Codex does not replace
            this token, so the agent is not limited to one piece of work at a time and nothing
            is stored. Cannot be combined with auth_json.
        thread_kwargs: Deprecated alias for thread_options.
        turn_kwargs: Deprecated alias for turn_options.
        retries: Number of times to retry a failed run. Cancelled runs, budget and usage limits and errors
            that would fail again (context window, authentication, bad requests, policy) are not retried.
        delay_between_retries: Seconds to wait before each retry.
        exponential_backoff: Double the delay after each failed attempt.
        require_native_resume: Fail the run when the recorded native conversation cannot be resumed,
            instead of starting a new one with the history pasted into the prompt.
        strict_persistence: Fail the run when its row cannot be written, instead of logging the failure.
        sandbox: Run the whole Codex process in a computer from this sandbox each turn,
            such as DockerSandbox(image). Requires a PostgresDb on the agent or its AgentOS.

    Input must be a string. Native SDK input objects (including images, skills and
    external tool messages) are not supported by Agno's text history adapter.

    Example:
        from agno.agents.codex import CodexAgent

        agent = CodexAgent(
            name="Codex Coder",
            sandbox_mode="workspace-write",
            cwd=".",
        )

        # Standalone usage
        agent.print_response("Summarize this repository", stream=True)

        # Or deploy with AgentOS
        from agno.os import AgentOS
        AgentOS(agents=[agent])
    """

    # Model and instructions
    model: Optional[str] = None
    instructions: Optional[str] = None
    base_instructions: Optional[str] = None
    model_provider: Optional[str] = None
    reasoning_effort: Optional[str] = None
    service_tier: Optional[str] = None
    # Native tools
    mcp_servers: Optional[Dict[str, Any]] = None
    # Workspace and settings
    cwd: Optional[str] = None
    # Keep attachments staged under cwd/.agno/uploads/<run_id>/ after the run instead of deleting them.
    keep_uploads: bool = False
    sandbox_mode: Optional[str] = None
    approval_mode: Optional[str] = None
    approval_policy: Optional[str] = None
    ephemeral: Optional[bool] = None
    # Native runtime configuration
    client_options: Optional["CodexConfig"] = None
    thread_options: Optional[ThreadOptions] = None
    turn_options: Optional[TurnOptions] = None
    config: Optional[Dict[str, Any]] = None
    codex_bin: Optional[str] = None
    env: Optional[Dict[str, str]] = None
    # The ChatGPT sign-in (auth.json), one way to run on a subscription; never shown, stored as a component config or sent to a sandbox as configuration.
    auth_json: Optional[Union[str, Dict[str, Any]]] = field(default=None, repr=False)
    # A ChatGPT Enterprise Codex access token, the other way to run on a subscription; handled like auth_json.
    access_token: Optional[str] = field(default=None, repr=False)
    thread_kwargs: Dict[str, Any] = field(default_factory=dict)
    turn_kwargs: Dict[str, Any] = field(default_factory=dict)

    _supports_output_schema: ClassVar[bool] = True
    _reports_all_output: ClassVar[bool] = True
    _sdk_name: ClassVar[str] = "codex"
    _sandbox_runtime: ClassVar[Optional[str]] = "codex"
    _storable: ClassVar[bool] = True
    _unstorable_fields: ClassVar[Dict[str, str]] = {
        "client_options": "native CodexConfig describes the host process; configure it on the serving AgentOS",
        "codex_bin": "a host path; configure it on the serving AgentOS",
        "env": "process credentials; set them in the serving environment",
        "auth_json": "a credential; set it on the agent in the serving AgentOS's code",
        "access_token": "a credential; set it on the agent in the serving AgentOS's code",
    }
    _subscription_blocked_env: ClassVar[Tuple[str, ...]] = ("OPENAI_API_KEY", "CODEX_API_KEY")
    _stored_as: ClassVar[Dict[str, str]] = {"thread_kwargs": "thread_options", "turn_kwargs": "turn_options"}
    # Key under which the Codex thread id is stored in the Agno session.
    _THREAD_KEY = "codex_thread_id"

    # Fallback Agno session_id -> Codex thread id map, used when no db is configured.
    _thread_ids: Dict[str, str] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        legacy_mode: Any = self.sandbox
        if isinstance(legacy_mode, str):
            if self.sandbox_mode is not None:
                raise ValueError("Use sandbox_mode, not both sandbox and sandbox_mode")
            warnings.warn(
                "CodexAgent(sandbox=<str>) is deprecated; use sandbox_mode. sandbox= now takes a Sandbox.",
                DeprecationWarning,
                stacklevel=4,
            )
            self.sandbox_mode, self.sandbox = legacy_mode, None
        if self.auth_json is not None and self.access_token is not None:
            raise ValueError(
                "CodexAgent takes auth_json (a ChatGPT sign-in) or access_token (a ChatGPT Enterprise "
                "Codex access token), not both. Remove one."
            )
        super().__post_init__()
        self._validate_options()
        if self._effective_model()[0] is None:
            # Like a native model's default id: the default is what the thread runs and the run records.
            self.model = "gpt-5.6-luna"
        if self.require_native_resume and self._resolved_thread_options().get("ephemeral"):
            raise ValueError("Native resume requires persistent Codex threads; ephemeral mode is incompatible")
        for name in ("thread", "turn"):
            if getattr(self, f"{name}_kwargs"):
                warnings.warn(
                    f"{name}_kwargs is deprecated; use {name}_options. Named settings take precedence.",
                    DeprecationWarning,
                    stacklevel=3,
                )

    def _native_approval_settings(self) -> Tuple[str, str]:
        thread = self.thread_options if self.thread_options is not None else self.thread_kwargs
        turn = self.turn_options if self.turn_options is not None else self.turn_kwargs
        mode = self.approval_mode or turn.get("approval_mode") or thread.get("approval_mode")
        config = self.config if self.config is not None else thread.get("config") or {}
        policy = self.approval_policy or config.get("approval_policy")
        reviewer = config.get("approvals_reviewer", "user")
        if mode is not None:
            if mode not in ("auto_review", "deny_all"):
                raise ValueError("Codex approval_mode must be 'auto_review' or 'deny_all'")
            if policy is not None:
                raise ValueError("Use Codex approval_policy or approval_mode, not both")
            policy = "never" if mode == "deny_all" else "on-request"
            reviewer = "auto_review" if mode == "auto_review" else reviewer
        policy = policy or "on-request"
        if policy not in ("on-request", "untrusted", "never"):
            raise ValueError("Unsupported native Codex approval_policy")
        if reviewer not in ("user", "auto_review"):
            raise ValueError("Unsupported native Codex approvals_reviewer")
        return policy, reviewer

    @property
    def _uses_native_hitl(self) -> bool:
        if self.db is None:
            return False
        policy, reviewer = self._native_approval_settings()
        return policy != "never" and reviewer == "user"

    def _validate_options(self) -> None:
        for name, schema in (("thread", ThreadOptions), ("turn", TurnOptions)):
            options = getattr(self, f"{name}_options")
            legacy = getattr(self, f"{name}_kwargs")
            if options is not None and legacy:
                raise ValueError(f"Use {name}_options or {name}_kwargs, not both")
            values = options if options is not None else legacy
            unknown = set(values) - set(schema.__annotations__)
            if unknown:
                raise ValueError(f"Unknown {name} options: {', '.join(sorted(unknown))}")

    @staticmethod
    def _validate_input(input: Any) -> None:
        if not isinstance(input, str):
            raise TypeError(
                "CodexAgent input must be a string. Native Codex input objects are not supported; "
                "use the native SDK for images, skills or external tool messages."
            )

    def acontinue_run(self, run_response: Any = None, **kwargs: Any) -> Any:
        """Deliver reviewed native permissions to the existing execution."""
        from agno.agents._hitl import continue_run

        if not self._uses_native_hitl:
            raise ValueError("Codex continuation requires a pending native request")
        return continue_run(self, run_response, **kwargs)

    def continue_run(self, run_response: Any = None, **kwargs: Any) -> Any:
        """Synchronous native permission continuation."""
        from agno.agents._hitl import sync_events

        continuation = self.acontinue_run(run_response, **kwargs)
        return sync_events(continuation) if kwargs.get("stream") else run_coroutine_sync(continuation)

    def _subscription_env(self) -> Optional[Dict[str, str]]:
        if self.access_token is not None:
            return {"CODEX_ACCESS_TOKEN": self.access_token.strip()}
        return {} if self.auth_json is not None else None

    def _check_subscription(self) -> None:
        if self.auth_json is not None:
            from agno.agents.codex._subscription import check

            check(self)
        if self.access_token is not None and not self.access_token.strip():
            raise ValueError(
                f"{self.get_id()} is set to run on a ChatGPT Enterprise workspace, but its Codex access token "
                "is empty. Create one on the workspace's Access tokens page. OPENAI_API_KEY was not used."
            )

    def _signed_in_with_access_token(self) -> bool:
        """Whether Codex has only an access token to sign in with, here or inside a sandbox."""
        if self.access_token is not None:
            return True
        return bool(os.environ.get("CODEX_ACCESS_TOKEN")) and not os.environ.get("OPENAI_API_KEY")

    def _turn_failure(self, error: Any) -> str:
        """The message of a failed turn, saying so when it was the access token that was refused."""
        text = f"Codex turn failed: {error}"
        if self._signed_in_with_access_token() and re.search(r"\b401\b|unauthori[sz]ed", text, re.IGNORECASE):
            return f"{text.rstrip('. ')}. {_ACCESS_TOKEN_REFUSED}"
        return text

    async def _aon_subscription(self, codex: Any) -> bool:
        """Whether Codex is signed in with a ChatGPT subscription and no API key, here or inside a sandbox.

        An agent set to run on a subscription is on one. For any other, the app-server says which
        account it signed in with: an API key in the environment is not used when a ChatGPT
        sign-in is stored, and a stored API key is used when the environment has none.
        """
        if self._subscription_env() is not None or self._signed_in_with_access_token():
            return True
        try:
            account = _item_root((await asyncio.wait_for(codex.account(), 10)).account)
            return getattr(account, "type", None) == "chatgpt"
        except Exception as error:
            log_debug(f"Could not read the account of {self.get_id()}: {type(error).__name__}")
            return False

    async def _ausage_limit(self, codex: Any) -> Tuple[Optional[str], Optional[int]]:
        """Which usage limit is reached and when it resets, asked of the app-server; (None, None) when it cannot say.

        The failed turn says only that a usage limit was exceeded. ``account/rateLimits/read``
        returns the windows of the subscription, each with its share used and its reset time.
        """
        try:
            from openai_codex.generated.v2_all import GetAccountRateLimitsResponse  # type: ignore

            # The SDK has no public call for this request; its low-level client sends it.
            client = getattr(codex, "_client", None)
            if client is None or not hasattr(client, "request"):
                return None, None
            response = await asyncio.wait_for(
                client.request("account/rateLimits/read", None, response_model=GetAccountRateLimitsResponse), 10
            )
            snapshot = response.rate_limits
            windows = [w for w in (snapshot.primary, snapshot.secondary) if w is not None]
            if not windows:
                return None, None
            reached = [w for w in windows if (w.used_percent or 0) >= 100]
            if not reached:
                # No window is full, so the limit reached is another one, and these are not its name or time.
                return None, None
            # With both full, the agent can work again when the later one resets.
            window = max(reached, key=lambda w: w.resets_at or 0)
            return _CODEX_LIMITS.get(window.window_duration_mins), window.resets_at
        except Exception as error:
            log_debug(f"Could not read the usage limits of {self.get_id()}: {type(error).__name__}")
            return None, None

    async def _aturn_failure(self, codex: Any, error: Any, info: Optional[str]) -> str:
        """The message of a failed turn, saying so plainly when the ChatGPT subscription limit is reached."""
        from agno.agents._limits import limit_message, note_possible_limit, reads_like_a_limit

        text = self._turn_failure(error)
        limited = info == "usageLimitExceeded"
        # The app-server is asked about the account only for a failure that may be a limit.
        if not (limited or reads_like_a_limit(text)) or not await self._aon_subscription(codex):
            return text
        if limited:
            window, resets_at = await self._ausage_limit(codex)
            return limit_message(self.get_id(), "ChatGPT", window, resets_at, str(error), "Codex")
        note_possible_limit(self.get_id(), text)
        return text

    def _sandbox_login(self) -> Any:
        if self.auth_json is None:
            return None
        from agno.agents.codex._subscription import SandboxLogin

        return SandboxLogin(self)

    @property
    def _runs_one_at_a_time(self) -> bool:
        return self.auth_json is not None

    @asynccontextmanager
    async def _asubscription_slot(self, wait: bool = False, run_id: Optional[str] = None) -> AsyncIterator[None]:
        if self.auth_json is None:
            yield
            return
        from agno.agents.codex._subscription import one_at_a_time

        async with one_at_a_time(self, wait=wait, run_id=run_id):
            yield

    @property
    def supports_on_demand_compaction(self) -> bool:
        return self.sandbox is None and self.db is not None

    def _refuse_host_operation(self, operation: str) -> None:
        if self.sandbox is not None:
            raise ValueError(
                f"{operation} acts on this host, not the sandbox where Codex runs; "
                "pass OPENAI_API_KEY in the sandbox's env instead"
                if operation == "login_api_key"
                else f"{operation} acts on this host, not the sandbox where the Codex thread lives"
            )

    def login_api_key(self, api_key: str) -> None:
        """Store an API key in the Codex CLI auth so future runs are authenticated."""
        self._refuse_host_operation("login_api_key")
        sdk = _sdk()
        with sdk.Codex(self._codex_config(sdk)) as codex:
            codex.login_api_key(api_key)

    async def alogin_api_key(self, api_key: str) -> None:
        """Async version of login_api_key."""
        self._refuse_host_operation("login_api_key")
        sdk = _sdk()
        async with sdk.AsyncCodex(self._codex_config(sdk)) as codex:
            await codex.login_api_key(api_key)

    # ---------------------------------------------------------------------------
    # Context compaction
    # ---------------------------------------------------------------------------

    def compact(self, session_id: str, user_id: Optional[str] = None, timeout: float = 120.0) -> bool:
        """Sync version of acompact."""
        self._refuse_host_operation("compact")
        return run_coroutine_sync(self.acompact(session_id, user_id=user_id, timeout=timeout))

    async def acompact(self, session_id: str, user_id: Optional[str] = None, timeout: float = 120.0) -> bool:
        """Compact the Codex thread behind an Agno session.

        Codex keeps the conversation in its own thread. Compaction asks the app-server to
        replace the older turns with a summary so later turns fit the context window; the
        next run on the session continues from that summary. The thread, its rollout and the
        summary stay on the machine running Codex.

        Returns False when the session has no Codex thread, or its thread can no longer be
        resumed (the stored id is then forgotten, as a run would). Waits until the thread is
        idle again and raises TimeoutError if that takes longer than timeout seconds.

        Compaction opens its own app-server on the thread, so it must not overlap a run on the
        same session: two processes would append to one rollout. A run recorded as pending or
        running for the session, a turn in flight in this process, or another compaction of the
        session raises RuntimeError. While it runs, a turn started on the session is refused with
        SessionBusyError.
        """
        compacted, _ = await self._acompact_thread(session_id, user_id, timeout)
        return compacted

    def compact_session(self, session_id: str, user_id: Optional[str] = None) -> "CompactionResult":
        """Sync version of acompact_session."""
        if not self.supports_on_demand_compaction:
            return super().compact_session(session_id, user_id=user_id)
        return run_coroutine_sync(self.acompact_session(session_id, user_id=user_id))

    async def acompact_session(self, session_id: str, user_id: Optional[str] = None) -> "CompactionResult":
        """Compact the session's Codex thread and report the outcome as a CompactionResult.

        A fold is stored as a compaction record, so it is listed with the session's compactions.
        Codex reports neither token counts nor the summary, so the record carries neither.
        """
        from agno.compaction.archive import CompactionArchive
        from agno.compaction.types import CompactionRecord, CompactionResult, CompactionStatus

        if not self.supports_on_demand_compaction:
            return await super().acompact_session(session_id, user_id=user_id)
        compacted, session = await self._acompact_thread(session_id, user_id)
        if not compacted:
            return CompactionResult(
                status=CompactionStatus.NO_HISTORY,
                message="This session has no Codex conversation that can be resumed and compacted.",
            )
        record = CompactionRecord(messages_compacted=0, summary="", id=uuid4().hex, owner_id=self.get_id())
        owner_user_id = session.user_id if session is not None else user_id
        CompactionArchive(self.db, session_id, user_id=owner_user_id, owner_id=self.get_id()).write(record, [])
        return CompactionResult(
            status=CompactionStatus.COMPACTED, message="Compacted the Codex conversation.", record=record
        )

    async def _acompact_thread(
        self, session_id: str, user_id: Optional[str], timeout: float = 120.0
    ) -> Tuple[bool, Optional["AgentSession"]]:
        """Compact the session's thread. Returns whether it was compacted, and the session read for it."""
        self._refuse_host_operation("acompact")
        sdk = _sdk()
        session = await self.aget_session(session_id, user_id)
        thread_id = self._get_thread_id(session, session_id)
        if not thread_id:
            return False, session
        self._check_no_run_in_flight(session, session_id)
        claim = f"{COMPACTION_CLAIM_PREFIX}{uuid4().hex}"
        self._sessions_in_flight[session_id] = claim
        try:
            async with self._asubscription_slot(), self._new_client() as codex:
                # Resume through the high-level client: it translates the adapter's options
                # (sandbox names, approval mode, instructions) into the wire parameters that the
                # low-level thread_resume would otherwise send verbatim.
                try:
                    thread = await codex.thread_resume(thread_id, **self._thread_kwargs(sdk, resume=True))
                except Exception as e:
                    if self.require_native_resume or not self._is_missing_thread(e):
                        raise
                    log_warning(
                        f"Codex: cannot compact thread {thread_id} for session {session_id}: {e}. Forgetting it."
                    )
                    self._forget_thread(session, session_id)
                    if session is not None and self.db is not None:
                        await self.aupsert_session(session)
                    return False, session
                await thread.compact()
                await self._await_thread_idle(self._app_server_client(codex), thread_id, timeout)
        finally:
            self._release_session(session_id, claim)
        log_debug(f"Codex: compacted thread {thread_id} for session {session_id}")
        return True, session

    def _check_no_run_in_flight(self, session: Any, session_id: str) -> None:
        claimed = self._sessions_in_flight.get(session_id)
        if claimed is not None:
            compacting = claimed.startswith(COMPACTION_CLAIM_PREFIX)
            what = "is already being compacted" if compacting else f"has run {claimed} in flight"
            raise CodexCompactionBusyError(
                f"Cannot compact session {session_id}: it {what}. Wait for it to finish.",
                session_id=session_id,
            )
        run = self._run_in_flight(session)
        if run is not None:
            status = getattr(run.status, "value", run.status)
            raise CodexCompactionBusyError(
                f"Cannot compact session {session_id}: run {run.run_id} is {status}. Wait for it to finish.",
                run_id=run.run_id,
                session_id=session_id,
            )

    @staticmethod
    def _app_server_client(codex: Any) -> Any:
        """The low-level client behind an AsyncCodex, the only way to read the global
        notification queue: the SDK has no public signal for when compaction finishes."""
        client = getattr(codex, "_client", None)
        if client is None or not hasattr(client, "next_notification"):
            raise RuntimeError("This openai-codex version does not expose app-server notifications; cannot compact")
        return client

    @staticmethod
    async def _await_thread_idle(client: Any, thread_id: str, timeout: float) -> None:
        """Wait for the compaction to finish: the thread goes active, then idle again.

        The app-server reports thread/compacted on a per-turn queue the caller never
        registered, so the thread status notifications on the global queue are used instead.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        active = False
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise TimeoutError(f"Codex thread {thread_id} did not finish compacting within {timeout}s")
            try:
                notification = await asyncio.wait_for(client.next_notification(), timeout=remaining)
            except asyncio.TimeoutError as e:
                # asyncio.TimeoutError is only an alias of the builtin from Python 3.11.
                raise TimeoutError(f"Codex thread {thread_id} did not finish compacting within {timeout}s") from e
            method = getattr(notification, "method", "")
            payload = getattr(notification, "payload", None)
            if getattr(payload, "thread_id", thread_id) != thread_id:
                continue
            if method == "thread/compacted":
                # Today the app-server routes this to a per-turn queue the caller never
                # registered, so it is never seen here; kept in case that routing changes.
                return
            if method != "thread/status/changed":
                continue
            status = getattr(payload, "status", None)
            kind = getattr(getattr(status, "root", status), "type", None)
            if kind == "active":
                active = True
            elif kind == "idle" and active:
                return

    # ---------------------------------------------------------------------------
    # SDK option builders
    # ---------------------------------------------------------------------------

    def _codex_config(self, sdk: Any) -> Any:
        if self.client_options is not None and not isinstance(self.client_options, sdk.CodexConfig):
            raise TypeError("client_options must be an openai_codex.CodexConfig")
        config = replace(self.client_options) if self.client_options is not None else sdk.CodexConfig()
        if self.codex_bin is not None:
            config.codex_bin = self.codex_bin
        if self.env is not None:
            config.env = dict(self.env)
        elif config.env is not None:
            config.env = dict(config.env)
        return config

    @asynccontextmanager
    async def _new_client(self) -> AsyncIterator[Any]:
        """Create an AsyncCodex client. One app-server process per run keeps the
        client bound to the current event loop.

        An agent on a ChatGPT subscription must hold its slot (_asubscription_slot) around this: a run takes it
        before it starts, so only one client uses the login at a time."""
        subscription = self._subscription_env()
        if subscription is None:
            async with self._open_client(_sdk(), self._codex_config(_sdk())) as codex:
                yield codex
            return
        from agno.agents.codex._subscription import home, host_login

        self._check_subscription()
        sdk = _sdk()
        config = self._codex_config(sdk)
        codex_home = home(self, config.env)
        # The app-server inherits this process's environment: blank the API keys, and give the
        # agent a CODEX_HOME of its own, so no other sign-in on this host is used or replaced.
        config.env = {
            **(config.env or {}),
            **{name: "" for name in self._subscription_blocked_env},
            **subscription,
            "CODEX_HOME": str(codex_home),
        }
        # A sign-in is kept in a file there, never in the operating system's keyring.
        config.config_overrides = (*config.config_overrides, 'cli_auth_credentials_store="file"')
        if self.auth_json is None:
            # The access token is the whole credential: nothing to write before or save after.
            codex_home.mkdir(parents=True, exist_ok=True)
            async with self._open_client(sdk, config, api_key=None) as codex:
                yield codex
            return
        async with host_login(self, codex_home):
            async with self._open_client(sdk, config, api_key=None) as codex:
                yield codex

    @asynccontextmanager
    async def _open_client(self, sdk: Any, config: Any, api_key: Any = _FROM_ENV) -> AsyncIterator[Any]:
        if api_key is _FROM_ENV:
            api_key = (config.env or {}).get("OPENAI_API_KEY", os.getenv("OPENAI_API_KEY"))
        thread = self.thread_options if self.thread_options is not None else self.thread_kwargs
        native_config = self.config if self.config is not None else thread.get("config") or {}
        policy = self.approval_policy or native_config.get("approval_policy")
        if self._uses_native_hitl or (policy is not None and policy != "never"):
            from agno.agents._hitl import active_bridge
            from agno.agents.codex._hitl import human_client

            client = human_client(
                config, active_bridge(), approval_policy=policy, reviewer=self._native_approval_settings()[1]
            )
        else:
            client = sdk.AsyncCodex(config)
        async with client as codex:
            if api_key:
                # The app-server inherits the environment but requires an explicit login.
                # Keep a user's ChatGPT or other non-API-key account, as sandbox runs do.
                try:
                    account = _item_root((await codex.account()).account)
                    if account is None or account.type == "apiKey":
                        await codex.login_api_key(api_key)
                except Exception as error:
                    message = str(error).replace(api_key, "[redacted]")[:500]
                    # To preserve the original exception's traceback, build a new one from it.
                    cause = RuntimeError(f"{type(error).__name__}: {message}").with_traceback(error.__traceback__)
                    raise RuntimeError("Codex API-key authentication failed: " + message) from cause
            yield codex

    @classmethod
    def _effective_sandbox_mode(cls, config: Dict[str, Any]) -> Optional[str]:
        """Resolve sandbox access from a live or published configuration using native turn and thread precedence.

        None when nothing sets it: Codex then uses the policy configured where it runs.
        """
        mode = config.get("sandbox_mode")
        thread: Dict[str, Any] = {}
        for level in ("turn", "thread"):
            options = config.get(f"{level}_options")
            if options is None:
                options = config.get(f"{level}_kwargs")
            if level == "thread":
                thread = options or {}
            if mode is None:
                mode = (options or {}).get("sandbox")
        if mode is None:
            # The native config's sandbox_mode applies only when no sandbox is passed explicitly.
            native = config.get("config") if config.get("config") is not None else thread.get("config")
            mode = (native or {}).get("sandbox_mode") if isinstance(native, dict) else None
        mode = getattr(mode, "value", mode)
        return cls._sandbox_mode_name(mode) if isinstance(mode, str) else None

    @staticmethod
    def _sandbox_mode_name(value: str) -> str:
        return _SANDBOX_ALIASES.get(value.lower(), value.lower())

    @staticmethod
    def _to_sandbox(sdk: Any, value: str) -> Any:
        normalized = CodexAgent._sandbox_mode_name(value)
        try:
            return sdk.Sandbox(normalized)
        except ValueError as e:
            raise ValueError(
                f"Unknown sandbox {value!r}. Expected one of: read-only, workspace-write, full-access"
            ) from e

    @staticmethod
    def _to_approval_mode(sdk: Any, value: str) -> Any:
        normalized = value.lower().replace("-", "_")
        try:
            return sdk.ApprovalMode(normalized)
        except ValueError as e:
            raise ValueError(f"Unknown approval_mode {value!r}. Expected one of: auto_review, deny_all") from e

    @staticmethod
    def _to_reasoning_effort(sdk: Any, value: str) -> Any:
        types_module = getattr(sdk, "types", None)
        if types_module is None:
            types_module = import_module(f"{sdk.__name__}.types")
        return types_module.ReasoningEffort(value.lower())

    def _resolved_thread_options(self) -> Dict[str, Any]:
        self._validate_options()
        options = dict(self.thread_options if self.thread_options is not None else self.thread_kwargs)
        for key, value in {
            "model": self.model,
            "model_provider": self.model_provider,
            "developer_instructions": self.instructions,
            "base_instructions": self.base_instructions,
            "sandbox": self.sandbox_mode,
            "approval_mode": self.approval_mode,
            "cwd": self.cwd,
            "config": self.config,
            "ephemeral": self.ephemeral,
            "service_tier": self.service_tier,
        }.items():
            if value is not None:
                options[key] = value
        if options.get("config") is not None:
            options["config"] = deepcopy(options["config"])
        if self.mcp_servers is not None:
            config = options.setdefault("config", {})
            if config is None:
                config = options["config"] = {}
            config["mcp_servers"] = deepcopy(self.mcp_servers)
        return options

    def _run_model(self) -> Tuple[Optional[str], Optional[str]]:
        model, provider = self._effective_model()
        # Codex's own provider ids, spelled as Agno names the same providers.
        return model, {"openai": "OpenAI"}.get(provider.lower(), provider)

    def _effective_model(self) -> Tuple[Optional[str], str]:
        """The model and provider a turn runs on: the named setting, else the turn option,
        else the thread option, as a turn's model overrides the thread's for that turn. Reads
        the raw settings so a run that failed on invalid options can still be recorded."""
        thread = self.thread_options if self.thread_options is not None else self.thread_kwargs
        turn = self.turn_options if self.turn_options is not None else self.turn_kwargs
        model = self.model or turn.get("model") or thread.get("model")
        provider = self.model_provider or thread.get("model_provider") or "openai"
        return (str(model) if model else None), str(provider)

    def _thread_kwargs(self, sdk: Any, *, resume: bool) -> Dict[str, Any]:
        """Build native options from the settings used for Agno session bookkeeping."""
        excluded = _START_ONLY_KEYS if resume else {"include_turns"}
        options = {k: v for k, v in self._resolved_thread_options().items() if v is not None and k not in excluded}
        self._normalize_permissions(sdk, options)
        return options

    def _normalize_permissions(self, sdk: Any, options: Dict[str, Any]) -> None:
        if "sandbox" in options:
            options["sandbox"] = self._to_sandbox(sdk, options["sandbox"])
        if "approval_mode" in options:
            options["approval_mode"] = self._to_approval_mode(sdk, options["approval_mode"])
        if self._native_approval_settings()[0] == "never":
            options["approval_mode"] = self._to_approval_mode(sdk, "deny_all")

    def _turn_kwargs(self, sdk: Any, output_schema: Optional[Any] = None) -> Dict[str, Any]:
        self._validate_options()
        options = dict(self.turn_options if self.turn_options is not None else self.turn_kwargs)
        for key, value in {
            "model": self.model,
            "cwd": self.cwd,
            "sandbox": self.sandbox_mode,
            "approval_mode": self.approval_mode,
            "service_tier": self.service_tier,
            "effort": self.reasoning_effort,
            "output_schema": output_schema if output_schema is not None else self.output_schema,
        }.items():
            if value is not None:
                options[key] = value
        options = {k: v for k, v in options.items() if v is not None}
        self._normalize_permissions(sdk, options)
        if "effort" in options:
            options["effort"] = self._to_reasoning_effort(sdk, options["effort"])
        if "output_schema" in options:
            options["output_schema"] = deepcopy(self._output_json_schema(options["output_schema"], "openai"))
        return options

    # ---------------------------------------------------------------------------
    # Session <-> Codex thread mapping
    # ---------------------------------------------------------------------------

    def _get_thread_id(self, session: Any, session_id: Optional[str]) -> Optional[str]:
        if session is not None and session.session_data:
            thread_id = session.session_data.get(self._THREAD_KEY)
            if thread_id:
                return str(thread_id)
        if session_id:
            return self._thread_ids.get(session_id)
        return None

    def _remember_thread(self, session: Any, session_id: Optional[str], thread_id: Optional[str]) -> None:
        """Stash the Codex thread id on the session (persisted by the base class)
        and in memory. Ephemeral threads are never resumable, so skip them."""
        if not thread_id or self._resolved_thread_options().get("ephemeral"):
            return
        if session is not None:
            if session.session_data is None:
                session.session_data = {}
            session.session_data[self._THREAD_KEY] = thread_id
        if session_id:
            self._thread_ids[session_id] = thread_id

    def _forget_thread(self, session: Any, session_id: Optional[str]) -> None:
        if session is not None and session.session_data:
            session.session_data.pop(self._THREAD_KEY, None)
        if session_id:
            self._thread_ids.pop(session_id, None)

    @staticmethod
    def _is_active_writer(error: Exception) -> bool:
        """True when the app-server refuses a resume because a turn is running on the thread."""
        return "already has an active writer" in str(getattr(error, "message", None) or error)

    @staticmethod
    def _is_missing_thread(error: Exception) -> bool:
        """True when the app-server reports the resume target as gone, not a failed call.

        The app-server answers a resume of an unknown thread with a JSON-RPC invalid
        request error whose message reads "no rollout found for thread id ..."; a
        malformed id reads "invalid session id ...".
        """
        text = str(getattr(error, "message", None) or error)
        return "no rollout found" in text or "invalid session id" in text

    async def _open_thread(self, codex: Any, sdk: Any, session: Any, session_id: Optional[str]) -> Tuple[Any, bool]:
        """Resume the thread tied to this session, or start a new one.

        Returns (thread, resumed). Only a resume the app-server rejects because the
        thread no longer exists (rollout files removed, ephemeral thread, bad id)
        falls back to a fresh thread. Any other failure (busy server, closed
        transport, bad cwd) is raised as-is and keeps the stored thread id, so a
        transient problem cannot unlink the session from its conversation.
        """
        if self._resolved_thread_options().get("ephemeral"):
            self._forget_thread(session, session_id)
        thread_id = self._get_thread_id(session, session_id)
        self._check_native_resume(thread_id, session)
        if thread_id:
            try:
                thread = await codex.thread_resume(thread_id, **self._thread_kwargs(sdk, resume=True))
                log_debug(f"Codex: resumed thread {thread_id} for session {session_id}")
                return thread, True
            except Exception as e:
                if self._is_active_writer(e):
                    # The app-server's own guard: another turn holds the thread. Same contract
                    # as the base class's check, for a turn that slipped past it on another replica.
                    raise SessionBusyError(
                        f"Session {session_id} already has a turn in flight on Codex thread {thread_id}: {e}",
                        session_id=session_id,
                    ) from e
                if self.require_native_resume or not self._is_missing_thread(e):
                    raise
                log_warning(
                    f"Codex: could not resume thread {thread_id} for session {session_id}: {e}. Starting a new one."
                )
                self._forget_thread(session, session_id)

        thread = await codex.thread_start(**self._thread_kwargs(sdk, resume=False))
        log_debug(f"Codex: started thread {thread.id} for session {session_id}")
        self._remember_thread(session, session_id, getattr(thread, "id", None))
        return thread, False

    # ---------------------------------------------------------------------------
    # Adapter hooks
    # ---------------------------------------------------------------------------

    def _media_workspace(self) -> Optional[str]:
        """A named cwd wins; otherwise a turn cwd overrides the thread workspace."""
        if self.cwd is not None:
            return self.cwd
        turn = self.turn_options if self.turn_options is not None else self.turn_kwargs
        if turn.get("cwd") is not None:
            return turn["cwd"]
        return self._resolved_thread_options().get("cwd")

    def _media_kwargs(self, **media: Any) -> Dict[str, Any]:
        """Images go to Codex as native local-image inputs; files are written under
        cwd/.agno/uploads/<run_id>/ and named in the prompt. Audio and video are rejected."""
        return accept_media(media)

    def _turn_input(self, sdk: Any, prompt: str, staged: Any, moved_note: str = "") -> Any:
        """The turn input: plain text, or text plus native image items when media was attached."""
        if not staged:
            return f"{prompt}{moved_note}"
        files = [item for item in staged if item.kind == "file"]
        text = f"{prompt}{media_prompt_block(files)}{moved_note}" if files or moved_note else prompt
        items: List[Any] = [sdk.TextInput(text=text)]
        for item in staged:
            if item.kind == "image" and item.path:
                items.append(sdk.LocalImageInput(path=item.path))
            elif item.kind == "image" and item.url:
                items.append(sdk.ImageInput(url=item.url))
        return items

    async def _arun_adapter(
        self, input: Any, *, history: Optional[List[Dict[str, Any]]] = None, **kwargs: Any
    ) -> ExternalRunResult:
        """Stage attachments for the run, execute, then remove them unless keep_uploads is set."""
        workspace = self._media_workspace()
        media = kwargs.pop("media", None)
        run_id = kwargs.get("run_id") or str(uuid4())
        kwargs["run_id"] = run_id
        kwargs["staged_media"] = []
        restaged: List[Path] = []
        prepared = False
        created_root = False
        try:
            if media:
                created_root = not uploads_root(workspace, run_id).exists()
                kwargs["staged_media"] = stage_media(workspace, run_id, media)
            if kwargs["staged_media"]:
                remember_uploads_root(kwargs.get("session"), workspace)
            restaged, kwargs["moved_note"] = stage_prior_media(workspace, kwargs.get("session"), exclude_run_id=run_id)
            prepared = True
            return await self._arun_adapter_sdk(input, history=history, **kwargs)
        finally:
            if not self.keep_uploads or not prepared:
                cleanup_run_media(workspace, run_id, kwargs["staged_media"], created_root)
                for folder in restaged:
                    remove_upload_folder(folder)

    async def _arun_adapter_stream(
        self, input: Any, *, history: Optional[List[Dict[str, Any]]] = None, **kwargs: Any
    ) -> AsyncIterator[RunOutputEvent]:
        workspace = self._media_workspace()
        media = kwargs.pop("media", None)
        run_id = kwargs.get("run_id") or str(uuid4())
        kwargs["run_id"] = run_id
        kwargs["staged_media"] = []
        restaged: List[Path] = []
        prepared = False
        created_root = False
        try:
            if media:
                created_root = not uploads_root(workspace, run_id).exists()
                kwargs["staged_media"] = stage_media(workspace, run_id, media)
            if kwargs["staged_media"]:
                remember_uploads_root(kwargs.get("session"), workspace)
            restaged, kwargs["moved_note"] = stage_prior_media(workspace, kwargs.get("session"), exclude_run_id=run_id)
            prepared = True
            async for event in self._arun_adapter_stream_sdk(input, history=history, **kwargs):
                yield event
        finally:
            if not self.keep_uploads or not prepared:
                cleanup_run_media(workspace, run_id, kwargs["staged_media"], created_root)
                for folder in restaged:
                    remove_upload_folder(folder)

    async def _arun_adapter_sdk(
        self, input: Any, *, history: Optional[List[Dict[str, Any]]] = None, **kwargs: Any
    ) -> ExternalRunResult:
        """Non-streaming: run one turn and return the final answer."""
        self._validate_input(input)
        sdk = _sdk()
        self._thread_kwargs(sdk, resume=False)
        turn_options = self._turn_kwargs(sdk, kwargs.get("output_schema"))
        session = kwargs.get("session")
        session_id = kwargs.get("session_id")

        async with self._new_client() as codex:
            thread, resumed = await self._open_thread(codex, sdk, session, session_id)
            prompt = self._build_prompt(input, history, resumed)
            run_id = kwargs.get("run_id") or str(uuid4())
            handle = await thread.turn(
                self._turn_input(sdk, prompt, kwargs.get("staged_media"), kwargs.get("moved_note", "")), **turn_options
            )
            self._set_run_handle(run_id, handle)
            try:
                result = await self._acollect_turn(handle, kwargs.get("run_state"))
            finally:
                self._clear_run_handle(run_id)
            if result.status == "interrupted":
                raise RunCancelledException(run_id)
            if result.status == "failed":
                # The tools that completed are already in run_state for the base class to keep.
                info = _error_info(result.error)
                raise CodexTurnError(
                    await self._aturn_failure(codex, getattr(result.error, "message", None) or result.error, info),
                    info,
                )

        return ExternalRunResult(
            self._final_text(result),
            self._tools_from_items(result.items) or None,
            metrics=self._metrics_from_usage(result.usage_first, result.usage_last),
        )

    async def _acollect_turn(self, handle: Any, run_state: Optional[Dict[str, Any]] = None) -> _TurnOutcome:
        """Consume a turn's notification stream the way the SDK's run() does.

        Unlike run(), which returns items only once the turn ends, this records each tool call
        in run_state["tools"] as it completes, so a transport error later in the turn still
        leaves the work that was done for the base class to keep. It also keeps the first and
        last token usage report: a turn with tool calls makes several model requests and the
        app-server reports usage after each, so both are needed to size the whole turn.
        """
        outcome = _TurnOutcome()
        trace = (run_state or {}).get("_trace")
        async for notification in handle.stream():
            if trace:
                self._trace_item(trace, notification)
            method = getattr(notification, "method", "") or ""
            payload = getattr(notification, "payload", None)
            if payload is None:
                continue
            if method == "thread/tokenUsage/updated":
                usage = getattr(payload, "token_usage", None)
                if usage is not None:
                    if outcome.usage_first is None:
                        outcome.usage_first = usage
                    outcome.usage_last = usage
            elif method == "item/completed":
                item = getattr(payload, "item", None)
                if item is None:
                    continue
                outcome.items.append(item)
                if run_state is not None:
                    tool = self._tool_from_item(_item_root(item))
                    if tool is not None:
                        self._finish_tool(tool, _item_root(item))
                        run_state.setdefault("tools", {})[tool.tool_call_id or str(uuid4())] = tool
                    elif self._is_other_output(_item_root(item)):
                        run_state["other_output"] = True
            elif method == "turn/completed":
                turn = getattr(payload, "turn", None)
                status = getattr(turn, "status", None)
                outcome.status = getattr(status, "value", status)
                outcome.error = getattr(turn, "error", None)
                break
        # The SDK's final_response rule: the final-answer phase message, else the last message
        # without a phase.
        unphased: Optional[str] = None
        for item in reversed(outcome.items):
            root = _item_root(item)
            if getattr(root, "type", None) != "agentMessage":
                continue
            phase = getattr(root, "phase", None)
            phase = getattr(phase, "value", phase)
            if phase == "final_answer":
                outcome.final_response = getattr(root, "text", None)
                break
            if phase is None and unphased is None:
                unphased = getattr(root, "text", None)
        if outcome.final_response is None:
            outcome.final_response = unphased
        return outcome

    def _trace_item(self, trace: Any, notification: Any) -> None:
        # Capture native timing before translation synthesizes missing starts.
        # Collaboration notifications describe the operation, not the child transcript.
        with suppress(Exception):
            method = notification.method
            if method in ("item/autoApprovalReview/started", "item/autoApprovalReview/completed"):
                review = notification.payload
                status = getattr(review.review.status, "value", review.review.status)
                end = getattr(review, "completed_at_ms", None)
                trace.tool(
                    ToolExecution(
                        tool_call_id=review.review_id,
                        tool_name="approval",
                        parent_tool_call_id=getattr(review, "target_item_id", None),
                        tool_call_error=status in ("timedOut", "aborted"),
                    ),
                    completed=method.endswith("/completed"),
                    start_ns=review.started_at_ms * 1_000_000,
                    end_ns=end * 1_000_000 if end else None,
                    outcome=status,
                )
                return
            if method not in ("item/started", "item/completed"):
                return
            item = _item_root(notification.payload.item)
            if not getattr(item, "id", None):
                return
            tool: Optional[ToolExecution]
            status = getattr(item, "status", None)
            status = getattr(status, "value", status)
            if item.type == "collabAgentToolCall":
                tool = ToolExecution(tool_call_id=item.id, tool_name=getattr(item.tool, "value", item.tool))
            elif item.type == "subAgentActivity":
                # Each activity is a distinct item. A subagent can outlive this turn.
                tool = ToolExecution(tool_call_id=item.id, tool_name="subAgentActivity")
                status = getattr(item.kind, "value", item.kind)
            elif item.type in ("imageView", "imageGeneration"):
                args = {"path": _item_root(item.path)} if item.type == "imageView" else None
                tool = ToolExecution(tool_call_id=item.id, tool_name=item.type, tool_args=args)
                if getattr(item, "failure", None):
                    status = "failed"
                elif status not in ("completed", "failed", "interrupted"):
                    status = None
            else:
                tool = self._tool_from_item(item)
            if tool is None:
                return
            if item.type == "commandExecution" and tool.tool_args is not None:
                # Use Codex's parsed actions instead of guessing paths from shell syntax.
                actions = []
                for entry in (getattr(item, "command_actions", None) or [])[:10]:
                    action = _item_root(entry)
                    if action.type in ("read", "listFiles", "search"):
                        actions.append({"kind": action.type, "path": _item_root(getattr(action, "path", None))})
                if actions:
                    tool.tool_args["actions"] = actions
            tool.tool_call_error = self._tool_error_from_item(item) or status in ("failed", "interrupted")
            start = getattr(item, "started_at_ms", None)
            end = getattr(item, "completed_at_ms", None)
            exit_code = getattr(item, "exit_code", None)
            outcome = f"exit code {exit_code}" if isinstance(exit_code, int) else status
            trace.tool(
                tool,
                completed=method == "item/completed",
                start_ns=start * 1_000_000 if start else None,
                end_ns=end * 1_000_000 if end else None,
                outcome=outcome,
            )

    def _tools_from_items(self, items: List[Any]) -> List[ToolExecution]:
        tools = []
        for item in items:
            item = _item_root(item)
            tool = self._tool_from_item(item)
            if tool is not None:
                self._finish_tool(tool, item)
                tools.append(tool)
        return tools

    @classmethod
    def _finish_tool(cls, tool: ToolExecution, item: Any) -> ToolExecution:
        """Fill in a completed item's result and failure flag on its ToolExecution."""
        tool.result = cls._tool_result_from_item(item)
        tool.tool_call_error = cls._tool_error_from_item(item)
        return tool

    @staticmethod
    def _final_text(result: Any) -> str:
        final_response = getattr(result, "final_response", None)
        if final_response:
            return str(final_response)
        parts: List[str] = []
        for item in getattr(result, "items", None) or []:
            root = _item_root(item)
            if getattr(root, "type", None) == "agentMessage" and getattr(root, "text", None):
                parts.append(str(root.text))
        return "\n\n".join(parts)

    async def _arun_adapter_stream_sdk(
        self, input: Any, *, history: Optional[List[Dict[str, Any]]] = None, **kwargs: Any
    ) -> AsyncIterator[RunOutputEvent]:
        """Streaming: translate Codex app-server notifications into Agno events.

        Text arrives as item/agentMessage/delta notifications. Tool activity
        (shell commands, file changes, MCP calls, web search) arrives as
        item/started and item/completed notifications. turn/completed closes
        the stream and carries the failure status, if any.
        """
        self._validate_input(input)
        sdk = _sdk()
        self._thread_kwargs(sdk, resume=False)
        turn_options = self._turn_kwargs(sdk, kwargs.get("output_schema"))
        run_id = kwargs.get("run_id", str(uuid4()))
        session = kwargs.get("session")
        session_id = kwargs.get("session_id")
        state = _StreamState()

        async with self._new_client() as codex:
            thread, resumed = await self._open_thread(codex, sdk, session, session_id)
            prompt = self._build_prompt(input, history, resumed)
            handle = await thread.turn(
                self._turn_input(sdk, prompt, kwargs.get("staged_media"), kwargs.get("moved_note", "")), **turn_options
            )
            self._set_run_handle(run_id, handle)
            try:
                trace = (kwargs.get("run_state") or {}).get("_trace")
                async for notification in handle.stream():
                    if trace:
                        self._trace_item(trace, notification)
                    for event in self._translate_notification(notification, run_id=run_id, state=state):
                        yield event
            finally:
                self._clear_run_handle(run_id)
            if state.other_output and kwargs.get("run_state") is not None:
                kwargs["run_state"]["other_output"] = True
            # While Codex is still running: it is asked which usage limit was reached and when it resets.
            failure = await self._aturn_failure(codex, state.error, state.error_info) if state.error else None

        if failure is not None:
            raise CodexTurnError(failure, state.error_info)
        metrics = self._metrics_from_usage(state.usage_first, state.usage_last)
        if metrics is not None:
            yield ExternalRunMetricsEvent(run_id=run_id, agent_id=self.get_id(), metrics=metrics)
        if kwargs.get("output_schema") is not None and state.final_answer is not None:
            # The streamed text joins commentary and the final answer; only the answer is the JSON.
            yield ExternalRunStructuredOutputEvent(
                run_id=run_id, agent_id=self.get_id(), structured_output=state.final_answer
            )

    # Codex usage field -> Agno metrics field
    _USAGE_FIELDS = (
        ("input_tokens", "input_tokens"),
        ("output_tokens", "output_tokens"),
        ("total_tokens", "total_tokens"),
        ("cached_input_tokens", "cache_read_tokens"),
        ("cache_write_input_tokens", "cache_write_tokens"),
        ("reasoning_output_tokens", "reasoning_tokens"),
    )

    def _metrics_from_usage(self, first: Any, last: Any) -> Optional[RunMetrics]:
        """Map a turn's token usage to RunMetrics from its first and last usage reports.

        Each thread/tokenUsage/updated carries ``last`` (one model request) and ``total`` (the
        thread so far). A turn with tool calls makes several requests, so the turn's usage is
        the growth of the thread total over the turn: the final total minus the total before
        the turn, which is the first report's total minus its own request. Reading only
        ``last`` would count a single request. Codex reports input_tokens inclusive of the
        cached prefix, like the OpenAI API, and reports no cost.
        """
        first_last = getattr(first, "last", None)
        first_total = getattr(first, "total", None)
        final_total = getattr(last, "total", None)
        if first_last is None or first_total is None or final_total is None:
            return None
        counts: Dict[str, Any] = {}
        for codex_field, agno_field in self._USAGE_FIELDS:
            before_turn = int(getattr(first_total, codex_field, 0) or 0) - int(getattr(first_last, codex_field, 0) or 0)
            counts[agno_field] = max(0, int(getattr(final_total, codex_field, 0) or 0) - before_turn)
        model_id, provider = self._effective_model()
        model = ModelMetrics(id=model_id or "", provider=provider, **counts)
        return self._build_metrics(model, [model])

    # ---------------------------------------------------------------------------
    # Notification translation
    # ---------------------------------------------------------------------------

    async def _ainterrupt_run(self, handle: Any) -> None:
        await handle.interrupt()

    def _is_retryable_error(self, error: Exception) -> bool:
        if not super()._is_retryable_error(error):
            return False
        if getattr(error, "codex_error_info", None) in _PERMANENT_TURN_ERRORS:
            return False
        rpc_error = getattr(_sdk(), "JsonRpcError", None)
        return not (
            rpc_error is not None
            and isinstance(error, rpc_error)
            and getattr(error, "code", None) in _PERMANENT_RPC_CODES
        )

    def _content_event(self, run_id: str, content: str, reasoning: Optional[str] = None) -> RunContentEvent:
        return RunContentEvent(
            run_id=run_id,
            agent_id=self.get_id(),
            agent_name=self.name or "",
            content=content,
            reasoning_content=reasoning,
        )

    def _translate_notification(
        self, notification: Any, *, run_id: str, state: _StreamState
    ) -> Iterator[RunOutputEvent]:
        method = getattr(notification, "method", "") or ""
        payload = getattr(notification, "payload", None)
        if payload is None:
            return

        if method == "thread/tokenUsage/updated":
            usage = getattr(payload, "token_usage", None)
            if usage is not None:
                if state.usage_first is None:
                    state.usage_first = usage
                state.usage_last = usage
            return

        if method == "item/agentMessage/delta":
            delta = getattr(payload, "delta", "") or ""
            if not delta:
                return
            item_id = getattr(payload, "item_id", None) or ""
            if item_id != state.current_text_item:
                # Separate consecutive assistant messages (commentary, then final answer)
                if state.emitted_text:
                    yield self._content_event(run_id, "\n\n")
                state.current_text_item = item_id
            state.text_item_ids.add(item_id)
            state.emitted_text = True
            yield self._content_event(run_id, str(delta))

        elif method in ("item/reasoning/summaryTextDelta", "item/reasoning/textDelta"):
            delta = getattr(payload, "delta", "") or ""
            if delta:
                yield self._content_event(run_id, "", reasoning=str(delta))

        elif method == "item/started":
            item = _item_root(getattr(payload, "item", None))
            if getattr(item, "type", None) == "agentMessage":
                return  # text follows as deltas
            tool = self._tool_from_item(item)
            if tool is not None:
                state.tool_info[tool.tool_call_id or ""] = {"name": tool.tool_name, "args": tool.tool_args}
                yield ToolCallStartedEvent(run_id=run_id, agent_id=self.get_id(), agent_name=self.name or "", tool=tool)

        elif method == "item/completed":
            item = _item_root(getattr(payload, "item", None))
            if getattr(item, "type", None) == "agentMessage":
                item_id = getattr(item, "id", "") or ""
                text = getattr(item, "text", "") or ""
                phase = getattr(item, "phase", None)
                phase = getattr(phase, "value", phase)
                if phase == "final_answer":
                    state.final_answer, state.final_answer_phased = text, True
                elif phase is None and not state.final_answer_phased:
                    state.final_answer = text
                # Only emit the full text when no deltas were streamed for this item
                if text and item_id not in state.text_item_ids:
                    if state.emitted_text:
                        yield self._content_event(run_id, "\n\n")
                    state.emitted_text = True
                    state.current_text_item = item_id
                    yield self._content_event(run_id, str(text))
                return
            tool = self._tool_from_item(item)
            if tool is None:
                state.other_output = state.other_output or self._is_other_output(item)
                return
            if (tool.tool_call_id or "") not in state.tool_info:
                # No item/started arrived for this tool; emit it so args are visible
                state.tool_info[tool.tool_call_id or ""] = {"name": tool.tool_name, "args": tool.tool_args}
                yield ToolCallStartedEvent(
                    run_id=run_id,
                    agent_id=self.get_id(),
                    agent_name=self.name or "",
                    tool=ToolExecution(
                        tool_call_id=tool.tool_call_id, tool_name=tool.tool_name, tool_args=tool.tool_args
                    ),
                )
            self._finish_tool(tool, item)
            yield ToolCallCompletedEvent(run_id=run_id, agent_id=self.get_id(), agent_name=self.name or "", tool=tool)

        elif method == "turn/completed":
            turn = getattr(payload, "turn", None)
            status = getattr(turn, "status", None)
            status_value = getattr(status, "value", status)
            if status_value == "failed":
                error = getattr(turn, "error", None)
                state.error = getattr(error, "message", None) or "turn failed"
                state.error_info = _error_info(error) or state.error_info
            elif status_value == "interrupted":
                raise RunCancelledException(run_id)

        elif method == "error":
            error = getattr(payload, "error", None)
            message = getattr(error, "message", None) or str(error)
            if getattr(payload, "will_retry", False):
                log_debug(f"Codex: transient error, retrying: {message}")
            else:
                state.error = message
                state.error_info = _error_info(error) or state.error_info

    @staticmethod
    def _is_other_output(item: Any) -> bool:
        """Whether a completed thread item is output that is neither text nor a tool call, such as an
        image Codex made or a plan it wrote."""
        item_type = getattr(item, "type", None)
        return item_type is not None and item_type != "agentMessage" and item_type not in _NOT_OUTPUT_ITEMS

    @staticmethod
    def _tool_from_item(item: Any) -> Optional[ToolExecution]:
        """Map a Codex thread item to an Agno ToolExecution (without result)."""
        item_type = getattr(item, "type", None)
        item_id = getattr(item, "id", None) or str(uuid4())

        if item_type == "commandExecution":
            args: Dict[str, Any] = {"command": str(getattr(item, "command", "") or "")}
            cwd = getattr(item, "cwd", None)
            if cwd:
                args["cwd"] = str(cwd)
            return ToolExecution(tool_call_id=item_id, tool_name="shell", tool_args=args)

        if item_type == "mcpToolCall":
            server = getattr(item, "server", "") or ""
            tool = getattr(item, "tool", "") or ""
            return ToolExecution(
                tool_call_id=item_id,
                tool_name=f"mcp__{server}__{tool}",
                tool_args=_coerce_args(getattr(item, "arguments", None)),
            )

        if item_type == "dynamicToolCall":
            return ToolExecution(
                tool_call_id=item_id,
                tool_name=str(getattr(item, "tool", None) or "tool"),
                tool_args=_coerce_args(getattr(item, "arguments", None)),
            )

        if item_type == "fileChange":
            changes: List[Dict[str, Any]] = []
            for change in getattr(item, "changes", None) or []:
                kind = _item_root(getattr(change, "kind", None))
                kind_name = getattr(kind, "type", None) or (str(kind) if kind is not None else None)
                changes.append({"path": str(getattr(change, "path", "") or ""), "kind": kind_name})
            return ToolExecution(tool_call_id=item_id, tool_name="apply_patch", tool_args={"changes": changes})

        if item_type == "webSearch":
            return ToolExecution(
                tool_call_id=item_id,
                tool_name="web_search",
                tool_args={"query": str(getattr(item, "query", "") or "")},
            )

        return None

    @staticmethod
    def _tool_error_from_item(item: Any) -> bool:
        """Whether a completed Codex item is a failed tool call.

        Codex marks failure on the item's status (failed, declined) for every item kind. A
        command that exited non-zero and an MCP call whose server reported an error are
        failures too; an MCP server that returns its error as a text result (isError on the
        MCP side) still arrives with status failed and error unset.
        """
        status = getattr(item, "status", None)
        if getattr(status, "value", status) in ("failed", "declined"):
            return True
        if getattr(item, "type", None) == "commandExecution":
            return getattr(item, "exit_code", None) not in (None, 0)
        if getattr(item, "type", None) in ("mcpToolCall", "dynamicToolCall"):
            return getattr(item, "error", None) is not None
        return False

    @staticmethod
    def _tool_result_from_item(item: Any) -> str:
        """Render a completed Codex thread item's outcome as the tool result string."""
        item_type = getattr(item, "type", None)
        status = getattr(item, "status", None)
        status_value = getattr(status, "value", status)

        if item_type == "commandExecution":
            output = str(getattr(item, "aggregated_output", None) or "")
            exit_code = getattr(item, "exit_code", None)
            if exit_code not in (None, 0):
                output = f"{output}\n[exit code {exit_code}]".strip()
            if not output and status_value in ("failed", "declined"):
                output = f"command {status_value}"
            return output

        if item_type in ("mcpToolCall", "dynamicToolCall"):
            error = getattr(item, "error", None)
            if error is not None:
                return f"error: {getattr(error, 'message', error)}"
            result = getattr(item, "result", None)
            if result is not None:
                text = _text_from_content(getattr(result, "content", None))
                if text:
                    return text
                structured = getattr(result, "structured_content", None)
                if structured is not None:
                    return json.dumps(structured, default=str)
                return str(result)
            text = _text_from_content(getattr(item, "content_items", None))
            if text:
                return text
            return str(status_value or "completed")

        if item_type == "fileChange":
            lines: List[str] = []
            if status_value:
                lines.append(f"status: {status_value}")
            for change in getattr(item, "changes", None) or []:
                kind = _item_root(getattr(change, "kind", None))
                kind_name = getattr(kind, "type", None) or (str(kind) if kind is not None else "update")
                lines.append(f"{kind_name} {getattr(change, 'path', '')}")
                diff = getattr(change, "diff", None)
                if diff:
                    lines.append(str(diff))
            return "\n".join(lines)

        if item_type == "webSearch":
            results = getattr(item, "results", None)
            return json.dumps(results, default=str) if results else "completed"

        return str(status_value or "completed")
