"""Create Super Agent and Platform Builder."""

import asyncio
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Sequence, Tuple, cast
from weakref import ref

from agno.agent import Agent
from agno.agents.base import BaseExternalAgent
from agno.os.manager.config import OSManager
from agno.os.manager.prompts import (
    ATTENTION_INSTRUCTIONS,
    BACKGROUND_RUNS_NOT_SHOWN_INSTRUCTIONS,
    BACKGROUND_RUNS_SHOWN_INSTRUCTIONS,
    BUILDER_EVAL_INSTRUCTIONS,
    BUILDER_INSTRUCTIONS,
    COMPANY_FILES_INSTRUCTIONS,
    COMPANY_INSTRUCTIONS,
    DOCS_INSTRUCTIONS,
    EARLIER_TURNS_INSTRUCTIONS,
    EVAL_INSTRUCTIONS,
    FINDING_ROUTINE_INSTRUCTIONS,
    FINISHED_WORK_ON_ASKING_INSTRUCTIONS,
    FINISHED_WORK_REPORTS_INSTRUCTIONS,
    FOCUSED_EXECUTION_INSTRUCTIONS,
    GITHUB_INSTRUCTIONS,
    LINKED_WORK_INSTRUCTIONS,
    MANAGE_KNOWLEDGE,
    MANAGER_INSTRUCTIONS,
    MEMORY_INSTRUCTIONS,
    NO_PRIVATE_PLACE_INSTRUCTIONS,
    NOTEBOOK_FILE_ACCESS_INSTRUCTIONS,
    NOTES_AND_RULES_INSTRUCTIONS,
    NOTES_INSTRUCTIONS,
    PERSON_INSTRUCTIONS,
    PERSONAL_NOTES_INSTRUCTIONS,
    PRIVATE_MEMORY_INSTRUCTIONS,
    READING_INSTRUCTIONS,
    REMEMBER_INSTRUCTIONS,
    REMEMBER_KNOWLEDGE,
    REMEMBER_NO_NOTE,
    REMEMBER_NO_NOTE_WITH_WIKI,
    REMEMBER_NO_PERSON,
    REMEMBER_NOTE,
    REMEMBER_PERSON,
    REMEMBER_PERSON_NOTE,
    REMEMBER_RULE,
    RULES_INSTRUCTIONS,
    SANDBOX_CHANGES_INSTRUCTIONS,
    SOURCE_INSTRUCTIONS,
    TASK_ROUTINE_INSTRUCTIONS,
)
from agno.registry._reserved import BUILDER_ID, RESERVED_MANAGER_IDS, RESERVED_MEMBER_IDS, _listed
from agno.run.authorization import _caller_authorization, requires_permission
from agno.team import Team

if TYPE_CHECKING:
    from agno.os.app import AgentOS
    from agno.tools.eval import EvalTools


@dataclass
class _Manager:
    """Super Agent, its configuration and Platform Builder."""

    config: OSManager
    team: Team
    builder: Agent
    instructions: "_ManagerInstructions"
    eval_tools: Optional["EvalTools"] = None

    def _bind_management(self, os: "AgentOS") -> None:
        """Refresh private tools and their instructions after component discovery."""
        from agno.db.base import BaseDb
        from agno.os.routers.evals.schemas import EvalSuiteInput

        if (self.config.manage_knowledge and os.knowledge_instances) or self.instructions.knowledge:
            from agno.os.manager.knowledge import bind_knowledge

            bind_knowledge(os)

        # Saved suites need a local catalog, not a predeclared suite. A version-aware
        # server can also run Studio targets that are absent from the code roster.
        versioned = "version" in EvalSuiteInput.model_fields
        db = os.db
        enabled = (
            self.config.manage_evals
            and isinstance(db, BaseDb)
            and all(
                callable(getattr(db, method, None)) and getattr(type(db), method, None) is not getattr(BaseDb, method)
                for method in (
                    "create_eval_suite",
                    "get_eval_suite",
                    "get_eval_suites",
                    "update_eval_suite",
                    "create_eval_run",
                    "get_eval_run",
                    "get_eval_runs",
                )
            )
            and (
                versioned
                or any(agent.id not in RESERVED_MANAGER_IDS for agent in os._agents)
                or any(team.id not in RESERVED_MANAGER_IDS for team in os._teams)
            )
        )
        # A restricted application toolkit owns the whole capability. Never invoke
        # application tool factories at discovery time or replace their results.
        managed = None
        tools = self.builder.tools
        if enabled and isinstance(tools, list) and isinstance(self.team.tools, list):
            from agno.tools.eval import EvalTools

            custom = [t for t in [*self.team.tools, *tools] if t is not self.eval_tools]
            if not any(isinstance(t, EvalTools) for t in custom) and not _tool_names(custom).intersection(
                {"get_evals", "save_eval_suite", "run_eval_suite"}
            ):
                if self.eval_tools is not None and self.eval_tools in tools:
                    return
                managed = EvalTools(os)
                managed._manager_binding = ref(managed)

        if managed is self.eval_tools:
            return
        if isinstance(tools, list):
            self.builder.tools = [t for t in tools if t is not self.eval_tools]
            if managed is not None:
                self.builder.tools.append(managed)
        self.eval_tools = managed
        self.instructions.evals = managed is not None
        if isinstance(self.builder.instructions, list):
            guidance = (
                "Omit version for code-defined targets. Pin the exact Studio version for drafts."
                if versioned
                else "Only registered targets support evals here. Omit version. Decline requests for Studio versions."
            )
            prompts = [p for p in self.builder.instructions if p not in (BUILDER_EVAL_INSTRUCTIONS, guidance)]
            if managed is not None:
                prompts.extend([BUILDER_EVAL_INSTRUCTIONS, guidance])
            self.builder.instructions = prompts

    @property
    def components(self) -> List[Any]:
        return [self.team, self.builder]

    def owns(self, component: Any) -> bool:
        """Check whether this object is the manager team or one of its members."""
        return any(component is owned for owned in self.components)

    def manifest(self) -> Dict[str, Any]:
        """Default description and prompts for the public manager team."""
        from agno.os.config import Manifest

        entries = {
            self.config.id: Manifest(
                description="Runs your agents, keeps company work on record, builds components and checks the AgentOS.",
                quick_prompts=[
                    "What can you help me do?",
                    "What agents and workflows can I run?",
                    "Run diagnostics and explain any issues",
                ],
            ),
        }
        return entries


_CATALOG_LIMIT = 20

# Sentences that describe the linked-work block, and the ones said in their place to a model that is
# not sent it.
_SAID_WITH_THE_BLOCK = (
    LINKED_WORK_INSTRUCTIONS,
    BACKGROUND_RUNS_SHOWN_INSTRUCTIONS,
    PERSON_INSTRUCTIONS,
    ATTENTION_INSTRUCTIONS,
)
_SAID_WITHOUT_THE_BLOCK = (BACKGROUND_RUNS_NOT_SHOWN_INSTRUCTIONS,)
# The sentences on what AgentOS says before each message. The ones a run is told are said as one list.
_BEFORE_EACH_MESSAGE = (*_SAID_WITH_THE_BLOCK, FINISHED_WORK_REPORTS_INSTRUCTIONS)


def _remembers_people(learning: Any) -> bool:
    """Whether Super Agent keeps a memory of each person: learning with a user profile or a user memory."""
    if learning is True:
        return True
    return bool(getattr(learning, "user_profile", False) or getattr(learning, "user_memory", False))


def _coding_agent_label(coding: Dict[str, Any], access: Optional[str]) -> str:
    """What the list of components says of a coding agent: where it works, which repositories it has
    ready, and whether it can change files."""
    if not coding.get("sandbox"):
        label = "coding agent on the API host"
    else:
        ready = coding.get("repositories") or []
        if not ready:
            label = "coding agent in a sandbox, clones any repository"
        else:
            listed = ", ".join(
                "/".join(item["url"].split("/")[-2:]) + (f" ({item['branch']})" if item.get("branch") else "")
                for item in ready[:5]
            )
            more = f" and {len(ready) - 5} more" if len(ready) > 5 else ""
            label = f"coding agent in a sandbox with {listed}{more} ready, clones any other repository"
    if access == "read-only":
        return label.replace("coding agent", "read-only agent", 1)
    if access == "unknown":
        return label.replace("coding agent", "agent", 1) + ", write access not set"
    return label


class _ManagerInstructions:
    """Super Agent's instructions for one run: the fixed text, the company details, the company's
    rules and the components the caller can run."""

    def __init__(self, base: List[str], runner: Any, config: OSManager, company_db: Any = None):
        from agno.company.details import _company_instructions
        from agno.os.manager.company_rules import CompanyRules

        self.base = base
        self.runner = runner
        # Recomputed from registered capabilities on discovery and resync.
        self.knowledge = False
        self.knowledge_jobs = False
        self.evals = False
        # The instructions given as OSManager(instructions=...). They are the one part that is a
        # template: {user_id} and the run's other variables are filled in. Every other part reaches
        # the model as written, because the team itself substitutes nothing. The company's rules,
        # its name and description and the components' descriptions are text people stored, and a
        # brace or a dollar sign in them is not a variable.
        self.template = config.instructions or None
        self.company: Any = _company_instructions(company_db, base) if company_db is not None else None
        # The text of wiki/rules.md, read for each run. It is in the instructions, so a run that is
        # continued after a confirmation still holds it.
        self.rules: Any = CompanyRules(company_db) if company_db is not None else None
        # Whether this model is sent the linked-work block. When it is not, the sentences that
        # describe the block are left out too.
        self.linked_work: Any = None
        # Returns what to say about proactive posts, or None when they are not turned on.
        self.proactive: Any = None

    def _said(self, parts: List[str], run_context: Any = None) -> List[str]:
        from agno.run.background import turn_from_run_route

        if self.template is not None:
            from agno.team._messages import _format_message_with_state_variables

            parts = [
                _format_message_with_state_variables(cast(Any, None), part, run_context=run_context)
                if part is self.template
                else part
                for part in parts
            ]
        shown = self.linked_work is None or self.linked_work()
        left_out = list(_SAID_WITHOUT_THE_BLOCK if shown else _SAID_WITH_THE_BLOCK)
        # Slack delivers background results directly into the originating thread.
        slack = (getattr(run_context, "metadata", None) or {}).get("slack_thread_ts")
        reported = (slack or (shown and turn_from_run_route.get())) and any(
            part is FINISHED_WORK_REPORTS_INSTRUCTIONS for part in parts
        )
        left_out.append(FINISHED_WORK_ON_ASKING_INSTRUCTIONS if reported else FINISHED_WORK_REPORTS_INSTRUCTIONS)
        said: List[str] = []
        in_list = False
        for part in parts:
            if any(part is other for other in left_out):
                continue
            # The operator can enable or disable management and resync the same team.
            if self.knowledge_jobs and part.startswith(MEMORY_INSTRUCTIONS):
                part = part.replace(REMEMBER_KNOWLEDGE, MANAGE_KNOWLEDGE)
            listed = any(part is other for other in _BEFORE_EACH_MESSAGE)
            if listed and in_list:
                said[-1] += part
            else:
                said.append(part)
            in_list = listed
        if self.evals:
            said.append(EVAL_INSTRUCTIONS)
        return said

    def __copy__(self) -> "_ManagerInstructions":
        # Holds no run state. A run copy of the team keeps this object, so the copy is
        # recognized as the same component.
        return self

    def _kind_rows(self, kind: str, run_context: Any) -> Tuple[List[Dict[str, Any]], bool]:
        """Published components of one kind that the runner admits, without the framework's own.

        The second value is True when the stored query returned a full page. Drafts and permissions are
        filtered after the query, so a full page can hide published components behind it.
        """
        actor = getattr(run_context, "user_id", None)
        stored, _ = self.runner._list_db_component_rows(kind, limit=_CATALOG_LIMIT + 1, user_id=actor)
        rows: List[Dict[str, Any]] = []
        seen: set = set()
        for row in [*self.runner._admitted_code_components(kind), *stored]:
            component_id = row.get("id")
            if component_id in seen or component_id in RESERVED_MANAGER_IDS or row.get("status") == "draft":
                continue
            seen.add(component_id)
            # Code-defined and published coding agents carry the same fields, so they read the same.
            coding = row.get("coding_agent")
            label = _coding_agent_label(coding, row.get("repository_access")) if coding else kind
            rows.append({**row, "kind": kind, "label": label})
        return rows, len(stored) > _CATALOG_LIMIT

    @staticmethod
    def _read_check(authority: Any, row: Dict[str, Any]) -> Any:
        return replace(authority.context, resource_type=row["kind"] + "s", resource_id=row["id"], action="read")

    @staticmethod
    def _catalog(rows: List[Dict[str, Any]], more: bool = False) -> List[str]:
        lines = []
        for row in rows[:_CATALOG_LIMIT]:
            description = (row.get("description") or "").strip().split("\n")[0][:120]
            name = row.get("name") or row["id"]
            lines.append(f"- {name} ({row['label']}, id {row['id']})" + (f": {description}" if description else ""))
        if more or len(rows) > _CATALOG_LIMIT:
            lines.append("More exist: call list_agents, list_teams or list_workflows.")
        return ["Components you can run:\n" + "\n".join(lines)] if lines else []

    def __call__(self, run_context: Any = None) -> List[str]:
        base = self.company(run_context) if self.company is not None else list(self.base)
        rules = self.rules.read(run_context) if self.rules is not None else None
        if rules:
            base = [*base, rules]
        proactive = self.proactive() if self.proactive is not None else None
        if proactive:
            base = [*base, proactive]
        authority = _caller_authorization(run_context)
        if self.company is not None:
            from agno.company.findings import _require_reporting

            try:
                _require_reporting(authority)
                base.append(FINDING_ROUTINE_INSTRUCTIONS)
            except PermissionError:
                base.append(TASK_ROUTINE_INSTRUCTIONS)
        # One entry past the limit shows that more exist. Nothing after it is listed or checked.
        rows: List[Dict[str, Any]] = []
        more = False
        try:
            for kind in ("agent", "team", "workflow"):
                if len(rows) > _CATALOG_LIMIT:
                    break
                found, full_page = self._kind_rows(kind, run_context)
                more = more or full_page
                for row in found:
                    if authority is None or authority.provider.check(self._read_check(authority, row)):
                        rows.append(row)
                    if len(rows) > _CATALOG_LIMIT:
                        break
        except Exception as exc:
            from agno.utils.log import log_warning

            log_warning(f"Component catalog unavailable for this run: {exc}")
            return self._said(base, run_context)
        return self._said([*base, *self._catalog(rows, more)], run_context)

    async def __acall__(self, run_context: Any = None) -> List[str]:
        base = await self.company.__acall__(run_context) if self.company is not None else list(self.base)
        rules = await self.rules.aread(run_context) if self.rules is not None else None
        if rules:
            base = [*base, rules]
        proactive = self.proactive() if self.proactive is not None else None
        if proactive:
            base = [*base, proactive]
        authority = _caller_authorization(run_context)
        if self.company is not None:
            from agno.company.findings import _arequire_reporting

            try:
                await _arequire_reporting(authority)
                base.append(FINDING_ROUTINE_INSTRUCTIONS)
            except PermissionError:
                base.append(TASK_ROUTINE_INSTRUCTIONS)
        rows: List[Dict[str, Any]] = []
        more = False
        try:
            for kind in ("agent", "team", "workflow"):
                if len(rows) > _CATALOG_LIMIT:
                    break
                found, full_page = await asyncio.to_thread(self._kind_rows, kind, run_context)
                more = more or full_page
                for row in found:
                    if authority is None or await authority.provider.acheck(self._read_check(authority, row)):
                        rows.append(row)
                    if len(rows) > _CATALOG_LIMIT:
                        break
        except Exception as exc:
            from agno.utils.log import log_warning

            log_warning(f"Component catalog unavailable for this run: {exc}")
            return self._said(base, run_context)
        return self._said([*base, *self._catalog(rows, more)], run_context)


def _resolve_model(agent_os: "AgentOS", config: OSManager) -> Any:
    if config.model is not None:
        return config.model
    registry = agent_os.registry
    if registry is not None and registry.models:
        return registry.models[0]
    raise ValueError(
        "The manager needs a model: pass OSManager(model=...) or declare one on the registry (Registry(models=[...]))"
    )


def _resolve_workspace(config: OSManager) -> Optional[Any]:
    if config.root is None:
        return None
    from agno.context.mode import ContextMode
    from agno.context.workspace import WorkspaceContextProvider

    if isinstance(config.root, (str, Path)):
        # Default exclusions block environment and credential files.
        return WorkspaceContextProvider(
            id="platform-source",
            name="Platform Source",
            root=config.root,
            mode=ContextMode.tools,
        )
    if not isinstance(config.root, WorkspaceContextProvider):
        raise TypeError("OSManager.root must be a path or WorkspaceContextProvider")
    from agno.tools.workspace import DEFAULT_EXCLUDE_PATTERNS

    provider = config.root
    if provider.allow_paths or any(
        pattern.startswith("!") and pattern not in DEFAULT_EXCLUDE_PATTERNS for pattern in provider.exclude_patterns
    ):
        raise ValueError("OSManager.root cannot override exclusions with allow_paths or custom exemptions")
    # Copy the provider's settings without changing the original or accepting
    # custom tools that could bypass file exclusions.
    return WorkspaceContextProvider(
        id=provider.id,
        name=provider.name,
        root=provider.root,
        mode=ContextMode.tools,
        exclude_patterns=list(dict.fromkeys([*DEFAULT_EXCLUDE_PATTERNS, *provider.exclude_patterns])),
        max_file_lines=provider.max_file_lines,
        max_file_length=provider.max_file_length,
    )


def _raise_if_reserved_ids(components: List[Any], owned: Sequence[Any] = ()) -> None:
    reserved = RESERVED_MANAGER_IDS
    collisions = sorted(
        {
            component_id
            for component in components
            if (component_id := getattr(component, "id", None)) in reserved and all(component is not c for c in owned)
        }
    )
    if collisions:
        raise ValueError(f"Duplicate IDs reserved for the manager: {', '.join(collisions)}")


_SOURCE_TOOL_NAMES = frozenset({"list_files", "read_file", "search_content"})


def _tool_names(tools: Sequence[Any]) -> set:
    names: set = set()
    for tool in tools:
        if isinstance(tool, dict):
            function = tool.get("function", tool)
            if isinstance(function, dict):
                names.add(function.get("name"))
            continue
        names.update(getattr(tool, "functions", ()) or ())
        names.update(getattr(tool, "async_functions", ()) or ())
        names.add(getattr(tool, "name", None) or getattr(tool, "__name__", None))
    return names


def _raise_if_source_tool_names_taken(tools: Sequence[Any]) -> None:
    """Refuse application tools that would replace the source file tools on Super Agent."""
    clash = sorted(str(name) for name in _tool_names(tools) & _SOURCE_TOOL_NAMES)
    if clash:
        raise ValueError(
            f"OSManager.tools defines {', '.join(clash)}, which OSManager.root also adds to Super Agent. "
            "Rename the tool or remove root."
        )


def _reads_github(tools: List[Any]) -> bool:
    """Whether Super Agent was given a GithubTools that can read a pull request or a file."""
    import sys

    # A GithubTools among the tools means its module is loaded. Not imported here: it needs PyGithub.
    module = sys.modules.get("agno.tools.github")
    if module is None:
        return False
    return any(
        isinstance(tool, module.GithubTools) and {"get_pull_request", "get_file_content"} & set(tool.functions)
        for tool in tools
    )


# Tools of the Agno docs server that Super Agent is not given. submit_docs_feedback sends text to the
# docs team: no instruction asks for it, and its definition is sent to the model on every request.
_DOCS_TOOLS_LEFT_OUT = ("submit_docs_feedback",)


def _docs_tools(mcp_tools: Any) -> Any:
    """The Agno docs server's tools that read. mcp_tools is the MCPTools class, imported by the caller."""

    class DocsTools(mcp_tools):  # type: ignore[misc, valid-type]
        def _check_tools_filters(self, available_tools, include_tools=None, exclude_tools=None):
            # The server's tool list is its own: a tool it no longer offers is already left out, and
            # must not stop the documentation tools from connecting.
            offered = [name for name in exclude_tools or [] if name in available_tools]
            super()._check_tools_filters(available_tools, include_tools, offered or None)

    return DocsTools(url="https://docs.agno.com/mcp", exclude_tools=list(_DOCS_TOOLS_LEFT_OUT))


def _platform_reports(agentos_tools: Any, db: Any) -> Any:
    """Super Agent's platform reports. agentos_tools is the AgentOSTools class, imported by the caller.

    Each report reads the whole platform and asks for administrator authority, so a run whose caller does
    not have it is not offered them. The tools are gathered again when a paused run continues, so this
    holds there too.
    """

    class PlatformReports(agentos_tools):  # type: ignore[misc, valid-type]
        def get_functions(self):
            return super().get_functions() if _caller_administers() else {}

        def get_async_functions(self):
            return super().get_async_functions() if _caller_administers() else {}

    return PlatformReports(db=db, include_tools=["get_run_activity", "list_schedules"], add_instructions=False)


def _caller_administers() -> bool:
    """Whether the caller of this run holds administrator authority. With no caller authority nothing is checked.

    Asked synchronously, whatever the authority's enforce_tools says, as a call of either report would ask:
    Super Agent checks every caller of its own tools, and an async report runs its sync variant on Super
    Agent's synchronous database.
    """
    authority = _caller_authorization()
    if authority is None:
        return True
    try:
        authority.require("agent_os", "admin")
    except PermissionError:
        return False
    except Exception as exc:
        from agno.utils.log import log_warning

        log_warning(f"Platform reports unavailable for this run: {exc}")
        return False
    return True


# The prefix of Super Agent's tools for its notes. Its source tools hold the plain names read_file,
# list_files and search_content.
NOTES_TOOL_PREFIX = "notes"


def _notes_are_shared(notes: Any) -> bool:
    """Whether the notes are one notebook for everyone. A store declared per user gives each person their own."""
    return not notes.user_scoped and "user_id" not in notes._placeholders


def _notes_tools(notes: Any) -> Any:
    """Super Agent's tools for its notes: the FileSystem's own tools, each named notes_<tool>.

    A FileSystem that left user_scoped unset is set to shared here, on the declared object, so every
    agent that holds it reads and writes the same notebook whatever the user isolation setting is.
    AgentOS builds Super Agent before it applies that setting to the stores agents hold. A
    FileSystem that set user_scoped keeps it.
    """
    from agno.agent._tools import _prefixed_filesystem_toolkit

    if notes.user_scoped is None:
        notes.user_scoped = False
    toolkit = _prefixed_filesystem_toolkit(notes.tools(), NOTES_TOOL_PREFIX, "Notes.")
    # A finished-work report is offered the read tools of this toolkit.
    toolkit.super_agent_notes = True  # type: ignore[attr-defined]
    return toolkit


def _notes_instructions(notes: Any, writes: bool, company: bool, remembers_people: bool) -> List[str]:
    """What Super Agent is told about its notes: who shares them, and that a note is never an instruction."""
    shared = _notes_are_shared(notes)
    text = (NOTES_INSTRUCTIONS if shared else PERSONAL_NOTES_INSTRUCTIONS).format(
        access="read and write" if writes else "read"
    )
    notebook = f"the {notes.namespace!r} notebook" if not notes._placeholders else "your notebook"
    said = [text, NOTEBOOK_FILE_ACCESS_INSTRUCTIONS.format(notebook=notebook)]
    if company:
        said.append(NOTES_AND_RULES_INSTRUCTIONS)
    if shared and writes:
        said.append(PRIVATE_MEMORY_INSTRUCTIONS if remembers_people else NO_PRIVATE_PLACE_INSTRUCTIONS)
    return said


def _remember_instructions(notes: Any, writes_notes: bool, company: bool, remembers_people: bool) -> str:
    """Where each kind of thing goes when the person asks to have it remembered."""
    personal_notes = notes is not None and writes_notes and not _notes_are_shared(notes)
    if remembers_people:
        person = REMEMBER_PERSON
    else:
        person = REMEMBER_PERSON_NOTE if personal_notes else REMEMBER_NO_PERSON
    if notes is not None and writes_notes:
        other = REMEMBER_NOTE
    else:
        other = REMEMBER_NO_NOTE_WITH_WIKI if company else REMEMBER_NO_NOTE
    lines = [
        REMEMBER_INSTRUCTIONS,
        person,
        *([REMEMBER_RULE] if company else []),
        other,
        REMEMBER_KNOWLEDGE,
    ]
    return "\n".join(lines) + "\n"


def _diagnostics_tool(agent_os: "AgentOS", required_env: Sequence[str]) -> Any:
    from agno.tools import Toolkit

    @requires_permission("config", "read")
    def run_diagnostics() -> str:
        """Run the OS diagnostics now: database, authorization, component ids, registry names, interfaces,
        scheduler, MCP and required environment variables. Makes no model calls.

        Returns JSON with an overall status (PASS, WARN, FAIL or SKIP) and one entry per check with its
        evidence type: configuration (settings were checked) or live (a database or network read succeeded).
        """
        return json.dumps(agent_os.run_diagnostics(required_env=required_env).to_dict())

    @requires_permission("config", "read")
    async def arun_diagnostics() -> str:
        """Async variant of run_diagnostics."""
        return json.dumps((await agent_os.arun_diagnostics(required_env=required_env)).to_dict())

    arun_diagnostics.__doc__ = run_diagnostics.__doc__
    return Toolkit(
        name="manager_diagnostics",
        tools=[run_diagnostics],
        async_tools=[(arun_diagnostics, "run_diagnostics")],
    )


def _earlier_turns_window(turns: int) -> str:
    """How many earlier turns Super Agent is sent, as the start of a sentence."""
    if turns == 0:
        return "no earlier turn of this conversation is"
    if turns == 1:
        return "only the last turn of this conversation is"
    return f"only the last {turns} turns of this conversation are"


def _build_manager(agent_os: "AgentOS", config: OSManager) -> _Manager:
    """Create the manager using the OS registry and database.

    Called internally by AgentOS after its registry and database are set.
    """
    from agno.company.routines import _RoutineBoundary
    from agno.company.sandbox import _is_sandboxed
    from agno.db.base import BaseDb
    from agno.os.manager.background_runs import BackgroundRunTools
    from agno.os.manager.finished_work import FinishedWorkBoundary
    from agno.os.manager.schedule_control import ScheduleControlTools
    from agno.registry._reserved import _check_manager_catalog
    from agno.tools.agentos import AgentOSTools
    from agno.tools.studio import StudioTools
    from agno.utils.live_sequence import LiveSequence

    db = agent_os.db
    assert isinstance(db, BaseDb)  # Validated before AgentOS resolves Goals.

    _check_manager_catalog(agent_os, db)
    registry = agent_os.registry
    if registry is None:
        raise ValueError("The manager needs the OS registry to be set before it is built")
    _raise_if_reserved_ids(
        [
            *(agent_os.agents or []),
            *(agent_os.teams or []),
            *(agent_os.workflows or []),
            *registry.agents,
            *registry.teams,
            *registry.workflows,
        ],
    )
    model = _resolve_model(agent_os, config)
    registry.add_model(model)
    workspace = _resolve_workspace(config)
    if workspace is not None:
        _raise_if_source_tool_names_taken(config.tools)

    # The served app may acquire a JWT middleware after the builder is constructed.
    os_ref = ref(agent_os)
    configured_isolation = agent_os._user_isolation_enabled()

    def schedule_user_isolation() -> bool:
        from agno.os.utils import resolve_ws_deployment_scope_config

        os = os_ref()
        app = (os._manager_app or os._schedule_app or os.base_app) if os is not None else None
        return configured_isolation or (app is not None and resolve_ws_deployment_scope_config(app)[1])

    builder = Agent(
        id=BUILDER_ID,
        metadata={"_agno": {"internal": True, "id": BUILDER_ID}},
        name="Platform Builder",
        model=model,
        db=db,
        offload_tool_results=config.offload_tool_results,
        tools=[
            StudioTools(
                registry=registry,
                db=db,
                create_agents=True,
                create_teams=True,
                create_workflows=True,
                versions=True,
                schedules=True,
                user_isolation=schedule_user_isolation,
                default_num_history_runs=5,
                # Create, edit and publish keep version history. Archive and delete
                # operations remove access or data, so they require confirmation.
                requires_confirmation_tools=["archive_component", "delete_version", "delete_schedule"],
            ),
        ],
        instructions=[BUILDER_INSTRUCTIONS, FOCUSED_EXECUTION_INSTRUCTIONS],
        tool_call_limit=config.member_tool_call_limit,
        add_datetime_to_context=True,
        add_history_to_context=True,
        num_history_runs=5,
    )

    def manifest_description(component_id: str) -> Optional[str]:
        # Read live configuration: manager defaults are merged after this team is built,
        # and run copies must see the same descriptions as the served OS.
        manifest = agent_os.config.manifest if agent_os.config is not None else None
        entry = manifest.get(component_id) if manifest else None
        return entry.description if entry is not None else None

    # A sandbox on a served agent, or one the registry holds for stored agents: only then is there a
    # sandbox checkout for Super Agent to read.
    has_sandbox = bool(registry.sandboxes) or any(_is_sandboxed(agent) for agent in agent_os.agents or [])
    # The manager can run served components, including itself once, and start one in the background.
    runner = BackgroundRunTools(
        agent_os,
        sandbox_changes=has_sandbox,
        registry=registry,
        db=db,
        include_agents=LiveSequence(
            lambda: [a for a in _listed(agent_os.agents) if isinstance(a, (Agent, BaseExternalAgent))]
        ),
        include_teams=LiveSequence(lambda: agent_os._teams),
        include_workflows=LiveSequence(lambda: agent_os._workflows),
        include_all_components=True,
        self_dispatch="once",
        description_fallback=manifest_description,
    )
    tools: List[Any] = [
        *config.tools,
        runner,
        _platform_reports(AgentOSTools, db),
        ScheduleControlTools(agent_os),
        _diagnostics_tool(agent_os, config.required_env),
    ]
    # The instructions are said in this order: who Super Agent is and how it works, what AgentOS tells
    # it before each message, the company, what it remembers, then what it reads.
    before_each_message: List[str] = [PERSON_INSTRUCTIONS]
    company_instructions: List[str] = []
    reading_instructions: List[str] = []
    if config.access_docs:
        try:
            from agno.tools.mcp import MCPTools
        except ImportError:
            from agno.utils.log import log_warning

            log_warning("Agno docs access is unavailable: install agno[mcp] to enable it.")
        else:
            # MCPTools.connect logs connection failures and cleans up partial sessions.
            # Unavailable MCP tools are skipped during runs, leaving the other tools usable.
            tools.append(_docs_tools(MCPTools))
            reading_instructions.append(DOCS_INSTRUCTIONS)
    if workspace is not None:
        tools.extend(workspace.get_tools())
        reading_instructions.append(SOURCE_INSTRUCTIONS)
    # Every run is recorded as going, and a finished-work report is given only the tools that read.
    finished_work_boundary = FinishedWorkBoundary()
    company_db = agent_os._company_db
    company_queue: Any = None
    company_tools: Any = None
    user_isolation = False
    if company_db is not None:
        from agno.os.manager.company_tasks import CompanyTaskTools, _user_isolation
        from agno.os.manager.linked_work import alink_proposal, link_proposal
        from agno.tools.company import CompanyTools

        # The file tree tools below read and write the wiki and every Goal's pages.
        company_tools = CompanyTools(
            company_db,
            summary_tools=False,
            refresh_tools=False,
            wiki_tools=False,
            decision_tools=False,
            agent_id=config.id,
        )
        # A Task proposed from a conversation joins the work that conversation is shown.
        for name in ("propose_company_task", "intake_goal_source"):
            company_tools.functions[name].post_hook = link_proposal
            company_tools.async_functions[name].post_hook = alink_proposal
        tools.append(company_tools)
        tools.append(CompanyTaskTools(agent_os))
        before_each_message.extend([ATTENTION_INSTRUCTIONS, LINKED_WORK_INSTRUCTIONS])
        company_instructions.extend([COMPANY_INSTRUCTIONS, RULES_INSTRUCTIONS, COMPANY_FILES_INSTRUCTIONS])
        user_isolation = _user_isolation(agent_os)

        # The queue worker is installed when the Company app starts.
        def company_queue():
            app = getattr(agent_os, "_company_app", None)
            return getattr(app.state, "queue_worker", None) if app is not None else None

    if company_db is not None:
        from agno.tools.company_files import CompanyFileTools

        tools.append(CompanyFileTools(company_db, config=agent_os.company, user_isolation=user_isolation))
    # What Super Agent is told about its background runs depends on whether its model is sent the block.
    before_each_message.append(BACKGROUND_RUNS_SHOWN_INSTRUCTIONS)
    # A report reads the linked-work block, so a model that is not sent the block gets no report.
    if config.report_finished_work:
        before_each_message.append(FINISHED_WORK_REPORTS_INSTRUCTIONS)
    instructions: List[str] = [
        MANAGER_INSTRUCTIONS,
        *before_each_message,
        BACKGROUND_RUNS_NOT_SHOWN_INSTRUCTIONS,
        FINISHED_WORK_ON_ASKING_INSTRUCTIONS,
        *company_instructions,
    ]
    remembers_people = _remembers_people(config.learning)
    writes_notes = False
    memory_instructions: List[str] = [MEMORY_INSTRUCTIONS]
    if config.notes is not None:
        notes_tools = _notes_tools(config.notes)
        # Asked of the FileSystem's own toolkit, which knows its tools by their plain names.
        writes_notes = config.notes.tools().can_write
        tools.append(notes_tools)
        memory_instructions.extend(
            _notes_instructions(config.notes, writes_notes, company_db is not None, remembers_people)
        )
    memory_instructions.append(
        _remember_instructions(config.notes, writes_notes, company_db is not None, remembers_people)
    )
    memory_instructions.append(EARLIER_TURNS_INSTRUCTIONS.format(window=_earlier_turns_window(config.num_history_runs)))
    instructions.append("".join(memory_instructions))
    if _reads_github(config.tools):
        reading_instructions.append(GITHUB_INSTRUCTIONS)
    if has_sandbox:
        reading_instructions.append(SANDBOX_CHANGES_INSTRUCTIONS)
    if reading_instructions:
        instructions.append("".join([READING_INSTRUCTIONS, *reading_instructions]))
    if config.instructions:
        instructions.append(config.instructions)

    manager_instructions = _ManagerInstructions(instructions, runner, config, company_db)
    team = Team(
        id=config.id,
        # Saves the conversation state after each tool batch, so a cut turn's started work is on record.
        checkpoint="tool-batch",
        metadata={"_agno": {"internal": True, "id": config.id}},
        name=config.name,
        model=model,
        db=db,
        offload_tool_results=config.offload_tool_results,
        learning=config.learning,
        tools=tools,
        members=[builder],
        instructions=manager_instructions,
        # Nothing in the system message or the person's message is a template. The one template,
        # OSManager(instructions=...), is filled in where the instructions are built.
        resolve_in_context=False,
        # Super Agent can edit the platform, so a Company Routine never runs on it.
        pre_hooks=[_RoutineBoundary(routine=False), finished_work_boundary],
        tool_call_limit=config.tool_call_limit,
        search_past_sessions=True,
        read_chat_history=True,
        search_chat_history=True,
        add_history_to_context=True,
        num_history_runs=config.num_history_runs,
        compaction=config.compaction,
    )
    finished_work_boundary.served = ref(team)
    from agno.os.manager import linked_work

    # Decided from the model Super Agent holds when a run is built, so it follows a changed model.
    def block_is_sent() -> bool:
        return linked_work._delivers(team.model)

    # The work a conversation started: its Tasks when Company is on, and its background runs.
    work = linked_work.LinkedWork(
        company_db,
        user_isolation,
        company_queue or runner._queue_worker,
        block_is_sent,
        run_db=runner._run_stores,
        receipt_db=db,
    )
    from agno.os.manager.attention import Attention
    from agno.os.manager.interrupted_turn import InterruptedTurns
    from agno.os.manager.person import Person, TurnContext

    # Who the person is, what needs attention, a message of theirs that
    # a restart cut, then that work, in one message right before theirs. The role store is the
    # Authorization object when it manages roles; agent_os.authorization itself is only a switch.
    team.context = TurnContext(
        Person(
            lambda: getattr(agent_os, "user_directory", None),
            lambda: getattr(agent_os, "_authz_role_store", None),
        ),
        work,
        block_is_sent,
        clock=lambda: (team.timezone_identifier, team.datetime_format),
        interrupted=InterruptedTurns(lambda: team),
        attention=Attention(company_tools, user_isolation) if company_tools is not None else None,
    )
    # That message is where Super Agent reads the time, so the time is left out of its system message:
    # a timestamp there differs on every request, which stops the provider caching the prompt, and it
    # goes stale in a conversation the provider continues without being sent the system message again.
    # A model that is not sent the message has no other clock, so it alone gets the time in its system
    # message.
    if not block_is_sent():
        team.add_datetime_to_context = True
    manager_instructions.linked_work = block_is_sent
    if config.proactive is not None:
        from agno.os.manager.proactive import _instructions

        # Said at each run: Slack is attached, and the channel is looked up, after Super Agent is built.
        manager_instructions.proactive = lambda: _instructions(agent_os)
    registry.reserve_component_ids(RESERVED_MEMBER_IDS | {config.id})
    registry.exclude_components([team, builder])
    return _Manager(config=config, team=team, builder=builder, instructions=manager_instructions)
