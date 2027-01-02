"""Configuration for OS Manager."""

from dataclasses import InitVar, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, List, Literal, Optional, Tuple, Union

if TYPE_CHECKING:
    from agno.compaction import Compaction
    from agno.fs import FileSystem
    from agno.models.decision import DecisionModel
    from agno.offload import ResultStore

from agno.registry._reserved import MANAGER_TEAM_ID

MANAGER_TEAM_NAME = "Super Agent"


@dataclass
class Proactive:
    """Have Super Agent share decisions and Findings in Slack.

    OSManager(proactive=True) is this with every default. On a schedule AgentOS reads what waits on
    a person under every active Goal: a proposed Task or Project, a Task in review, a failed Task,
    a Task whose run asked a question. It also considers pending Findings on active Goals. With managed roles,
    grant findings:read to existing scheduler roles to enable Finding posts.
    New items go to one model run with no tools. It raises at most one item per check.
    A Finding includes evidence and needs no approval. Confirmed delivery clears shared
    Attention and keeps the Finding on the Goal.
    Each decision is raised once. Nothing new means no model run and no post.
    Reply in the thread and tag the bot to act on the item. When Slack thread follow-ups are
    enabled, its opening post also lets people reply without tagging it.

    The channel is the audience. Everyone in it reads the Findings, evidence links and decisions
    posted there, whether or not they can see those Tasks in AgentOS. A sender's permissions are
    checked when they reply, which is after the post.

    Needs the scheduler, Company, a channel and one Slack interface that serves Super Agent.
    Without one of them AgentOS starts and says what is missing.

    Args:
        channel: The Slack channel to post to, by name ("#agentos") or by ID. The bot must be a
            member. Defaults to the AGENTOS_PROACTIVE_CHANNEL environment variable.
        cron: When to check, as a cron expression. Defaults to every 15 minutes.
        timezone: The timezone the cron is read in. Defaults to UTC.
        interface: The prefix of the Slack interface to post through, e.g. "/slack". Required
            when more than one Slack interface serves Super Agent.
        instructions: Extra instructions for the check, e.g. what to leave out of the channel.
    """

    channel: Optional[str] = None
    cron: str = "*/15 * * * *"
    timezone: str = "UTC"
    interface: Optional[str] = None
    instructions: Optional[str] = None

    def __post_init__(self) -> None:
        from agno.scheduler.cron import validate_cron_expr, validate_timezone

        if not isinstance(self.cron, str) or not self.cron.strip() or not validate_cron_expr(self.cron):
            raise ValueError(f"Proactive.cron must be a cron expression, got {self.cron!r}")
        if not isinstance(self.timezone, str) or not validate_timezone(self.timezone):
            raise ValueError(f"Proactive.timezone is not a known timezone: {self.timezone!r}")
        if self.channel is not None and not isinstance(self.channel, str):
            raise TypeError("Proactive.channel must be a string")
        # An empty channel is no channel.
        self.channel = (self.channel or "").strip() or None


@dataclass
class OSManager:
    """Configure Super Agent and its resources.

    When authorization is enforced, ordinary component run grants allow access.
    Protected tools check the caller's permissions during manager execution
    and delegated work. Ordinary agents retain their existing tool permissions.
    Direct Python calls and bound interfaces are trusted application entry points.

    AgentOS enables Goals by default on supported databases. Super Agent can use the shared
    wiki, Goal pages and Task files. Pass goals=False to AgentOS to disable these capabilities.

    Args:
        name: The manager team's display name.
        model: Model for the manager and Platform Builder. Uses the registry's first
            model if omitted. A model is required in one of these places.
        tools: Tools for the manager. These are not added to the registry.
        notes: A FileSystem for Super Agent to keep notes in. Without one Super Agent has no
            notes. Declare the FileSystem once and put its ``tools()`` in the registry to give
            the same notebook to the agents Super Agent builds. One that leaves ``user_scoped``
            unset is shared: one notebook for everyone, including when user isolation is on,
            so anyone who can chat with Super Agent can read what it noted in another
            person's chat. One declared with ``user_scoped=True`` gives each person their own
            notes. Super Agent's tools for it are named with the prefix ``notes_``, and follow
            the FileSystem's ``read_only``, ``allow_delete`` and ``include_tools``.
        learning: Learning machine for remembering users across sessions.
        review_history: Allow signed-in maintainers to review runs. False disables review, "public"
            limits evidence to public sessions, True includes private runs. Enable only for
            run stores exclusive to this deployment and a model approved for private inputs.
        manage_knowledge: Enable shared knowledge inspection, background ingestion and refresh, and confirmed deletion.
            Enabled by default for eligible local collections. Pass False to disable it.
        root: Directory or WorkspaceContextProvider for the manager to read.
            Default file exclusions apply. Extra exclusions are allowed; custom
            exemptions and allow_paths are not. Omit to disable source access.
        access_docs: Give the manager access to the Agno documentation MCP
            server. Enabled by default. Connection failures are nonfatal; pass
            False to disable documentation access in offline deployments.
        offload_tool_results: Offload large tool results for the manager and Platform Builder.
            Enabled by default on SQLite and PostgreSQL. Pass False to disable or
            a ResultStore to customize its settings.
        instructions: Extra instructions for the manager.
        required_env: Environment variables to check during diagnostics.
        num_history_runs: Number of past runs to include in the manager's context.
        compaction: Keep a long conversation with the manager inside the context window:
            its older messages are stored as they were and replaced in context by a
            summary, and the manager can search what was stored. Off by default. True
            compacts only when the model rejects a request as too long; a Compaction
            sets the size to compact at, and then every turn since the last
            compaction is sent, not only the last num_history_runs. Platform Builder
            is not compacted. Needs SqliteDb or PostgresDb.
        tool_call_limit: Maximum ordinary tool executions per manager run,
            including delegations. Defaults to 96; None disables the limit. With
            Company on, each Mini Agent run is under the same limit.
        member_tool_call_limit: Maximum ordinary tool executions per Platform Builder
            invocation. Defaults to 96; None disables the limit. Each delegation has
            its own budget, not a shared run-wide budget. Offloaded-result read-back
            tools retain their existing exemption from both limits.
        manage_evals: Platform Builder can save, run and compare evals by default with supported
            storage and targets. Set False if running the target's tools on test inputs is unsafe.
        report_finished_work: Tell a conversation when a Task or background run it started has
            finished, without waiting for the person's next message. Chat reports use a model
            run. Slack posts background results directly in the originating thread. Enabled by
            default. Pass False to disable these reports.
        proactive: Post the company's waiting decisions in a Slack channel without being asked. Off by
            default. True posts to the channel in AGENTOS_PROACTIVE_CHANNEL; pass a Proactive to
            name the channel or the schedule. A model runs only when an item is new.
        decision_model: A decision model asked, before Super Agent runs, whether an untagged reply
            in a Slack thread it follows needs an answer. Super Agent runs as usual, and can still stay
            silent itself, unless the model is confident no reply is needed, and whenever the model
            fails, times out or refuses. Used with Slack(reply_to_thread_after_mention=True).
    """

    name: str = MANAGER_TEAM_NAME
    model: Optional[Any] = None
    tools: List[Any] = field(default_factory=list)
    notes: Optional["FileSystem"] = None
    learning: Optional[Any] = None
    manage_knowledge: bool = True
    root: Optional[Union[str, Path, Any]] = None
    access_docs: bool = True
    offload_tool_results: Optional[Union[bool, "ResultStore"]] = True
    instructions: Optional[str] = None
    required_env: Tuple[str, ...] = ()
    num_history_runs: int = 5
    compaction: Optional[Union[bool, "Compaction"]] = None
    tool_call_limit: Optional[int] = 96
    member_tool_call_limit: Optional[int] = 96
    report_finished_work: bool = True
    proactive: Union[bool, Proactive, None] = False
    decision_model: Optional["DecisionModel"] = None
    manage_evals: bool = True
    # Accept the old keyword only to explain how to migrate without granting write access.
    knowledge: InitVar[Optional[Any]] = None
    review_history: Union[bool, Literal["public"]] = False

    def __post_init__(self, knowledge: Optional[Any] = None) -> None:
        if type(self.review_history) is not bool and self.review_history != "public":
            raise TypeError("OSManager.review_history must be False, 'public' or True.")
        if type(self.manage_knowledge) is not bool:
            raise TypeError("OSManager.manage_knowledge must be a bool. Register knowledge on AgentOS.")
        if knowledge is not None:
            raise TypeError(
                "OSManager(knowledge=...) was removed. For shared search only, use "
                "OSManager(manage_knowledge=False, tools=[KnowledgeManagementTools(knowledge=kb, include_tools=['search_knowledge_content'])]). "
                "For management, use AgentOS(knowledge=[kb], manager=OSManager())."
            )
        if not self.name or not self.name.strip():
            raise ValueError("OSManager.name must not be empty")
        if type(self.manage_evals) is not bool:
            raise TypeError("OSManager.manage_evals must be a bool.")
        if self.num_history_runs < 0:
            raise ValueError("OSManager.num_history_runs must not be negative")
        if self.notes is not None:
            from agno.fs import FileSystem

            if not isinstance(self.notes, FileSystem):
                raise TypeError("OSManager.notes must be a FileSystem")
        if self.proactive is True:
            self.proactive = Proactive()
        elif self.proactive is False or self.proactive is None:
            self.proactive = None
        elif not isinstance(self.proactive, Proactive):
            raise TypeError("OSManager.proactive must be True, False or a Proactive")

        if self.decision_model is not None:
            from agno.models.decision import DecisionModel

            if not isinstance(self.decision_model, DecisionModel):
                raise TypeError("OSManager.decision_model must be a DecisionModel")

        for name in ("tool_call_limit", "member_tool_call_limit"):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
                raise ValueError(f"OSManager.{name} must be a non-negative integer or None")

    @property
    def id(self) -> str:
        """The fixed, reserved id of the served manager team."""
        return MANAGER_TEAM_ID
