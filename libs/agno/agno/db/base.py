import asyncio
import threading
import time
from abc import ABC, abstractmethod
from datetime import date, datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Literal, Optional, Sequence, Set, Tuple, Union, cast
from uuid import uuid4

if TYPE_CHECKING:
    from agno.tracing.schemas import Span, Trace

from agno.db.schemas import UserMemory
from agno.db.schemas.evals import EvalFilterType, EvalRunRecord, EvalType
from agno.db.schemas.goals import _UNSET_OBJECTIVE
from agno.db.schemas.knowledge import KnowledgeRow
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.session import Session
from agno.utils.log import log_debug

# Distinguish an omitted comparison from an observed SQL NULL timestamp.
_UNSET_UPDATED_AT = cast(Optional[int], object())


class SessionType(str, Enum):
    AGENT = "agent"
    TEAM = "team"
    WORKFLOW = "workflow"


class ComponentType(str, Enum):
    AGENT = "agent"
    TEAM = "team"
    WORKFLOW = "workflow"


# Stage marking a config version as deleted without freeing its number.
# Tombstoned versions are invisible to every read unless include_deleted is
# passed; the high-water version allocation counts them so numbers never
# recycle into a history another component version may still cite.
DELETED_CONFIG_STAGE = "_deleted"

# Link kinds that pin a child component version for rebuild: team members and
# the three step-executor kinds Step.get_links emits. Guards that enforce
# "published parents pin published children" and "restore refuses orphaned
# pins" filter on THIS tuple - a bare "step" kind does not exist, and a guard
# written against it silently skips every workflow.
PIN_LINK_KINDS = ("member", "step_agent", "step_team", "step_workflow")


def project_config_identity(config: Dict[str, Any]) -> Dict[str, Any]:
    """The catalog-row fields a config version owns, for projecting onto the
    component row whenever that version is (or becomes) the live one.

    This is the single statement of the projection rule; the adapters' publish
    transaction, the REST pointer-move path and the StudioTools row sync all
    apply it. A key in the result must be written to the row; a key it omits
    must be left alone. ``description`` and ``metadata`` are also first-class
    columns set through the component routes and never written into a config,
    so writing an empty value for a key the config does not carry would
    destroy row-only data no version can restore.

    * ``name``: owned when it is not None.
    * ``description``: owned on key PRESENCE. Writers that go through
      ``upsert_component`` read None as "leave the column alone", so a
      present-but-empty description is returned as ``""`` to actually clear.
    * ``metadata``: owned when it is a mapping, UNLESS its only content is the
      platform's provenance stamp (the ``"studio"`` key) and the version does
      not carry the ``metadata_authored`` marker. The stamp is written into
      every config a scoped actor saves, so stamp-only metadata says nothing
      about whether this version authored the metadata field; treating it as
      owned would overwrite row-only metadata on every scoped publish. An
      explicit empty dict is a deliberate clear and IS owned. A metadata value
      that is not a mapping is SKIPPED, neither raising nor claiming the
      column: such a value cannot be a row's metadata, so the projection does
      not own it and the column is left alone exactly as it is for every other
      key this projection omits. Probing an arbitrary value for keys must
      never turn a write into an error, and a value that cannot be stored must
      never reach the column - it would make the component, and every listing
      that includes it, unreadable. The config keeps whatever the caller sent.
      Owned metadata keeps a stored external agent's ``sdk``, which catalog
      readers use to tell it from an Agent.
    """
    projection: Dict[str, Any] = {}
    if config.get("name") is not None:
        projection["name"] = config["name"]
    if "description" in config:
        projection["description"] = config.get("description") or ""
    metadata = config.get("metadata")
    if isinstance(metadata, dict):
        stamp_only = bool(metadata) and all(key == "studio" for key in metadata)
        if config.get("metadata_authored") or not stamp_only:
            sdk = config.get("sdk")
            projection["metadata"] = {**metadata, "sdk": sdk} if isinstance(sdk, str) else metadata
    return projection


class ComponentVersionConflictError(ValueError):
    """A compare-and-set guard did not match the stored version state.

    Raised when expected_latest_version / expected_current_version disagrees
    with the row, and when two concurrent appends race for one version
    number. Retry after re-reading the component."""


# A component that has never been published has no live version: its
# current_version is NULL, and no integer compares equal to NULL, so an
# expected_current_version guard on a first publish could never be satisfied.
# Version numbers start at 1, which leaves 0 free to spell "I expect no live
# version" - an ordinary compare-and-set request that a first publish can
# satisfy and that a publish landing in the gap makes fail, like any other.
NO_LIVE_VERSION = 0


def expects_no_live_version(expected: Any) -> bool:
    """Whether an expected_current_version value is the "nothing is live"
    spelling. Only the integer 0 qualifies: False compares equal to 0 in
    Python and JSON guards can arrive as booleans through lax coercion, and a
    boolean is not a version number, so it never names the sentinel."""
    return not isinstance(expected, bool) and expected == NO_LIVE_VERSION


def current_version_matches(current: Optional[int], expected: int) -> bool:
    """The Python half of the expected_current_version guard: does the stored
    live pointer satisfy the expectation? 0 expects no live version at all."""
    if expects_no_live_version(expected):
        return current is None
    return current == expected


def current_version_guard_clause(current_version_column: Any, expected: int) -> Any:
    """The SQL half of the same guard: the predicate that rides the write, so
    that two writers expecting the same pointer cannot both win. Takes a
    SQLAlchemy column and returns the clause to put on the UPDATE/DELETE."""
    if expects_no_live_version(expected):
        return current_version_column.is_(None)
    return current_version_column == expected


class ComponentArchivedError(ValueError):
    """The component is archived; its id is reserved and its rows immutable.

    Restore it explicitly (restore_component) before writing to it."""


class ComponentDependencyError(ValueError):
    """The operation would break another component's exact-version pin."""


class ComponentCycleError(ValueError):
    """The links being written would close a reference cycle."""


class ComponentDraftRequiredError(ValueError):
    """The operation applies only to draft versions; this one is published."""


class ComponentLastConfigError(ValueError):
    """A component must keep at least one visible config version."""


class _ReentrantAsyncLock:
    """asyncio.Lock with RLock semantics: the owning task may re-acquire.

    Table resolution recurses (FK parents, version stamping after a create),
    so the same task legitimately re-enters the resolution lock.

    The inner lock is created lazily on the running loop and recreated when
    the instance moves to a new loop, so repeated ``asyncio.run`` calls and
    per-test loops work. Adapters are single-loop-at-a-time objects:
    concurrent use from two loops is not supported (true of every asyncio
    primitive the adapters hold).
    """

    def __init__(self) -> None:
        # No asyncio primitives here: constructing them outside a running
        # loop is not portable across supported Python versions.
        self._loop: Optional[Any] = None
        self._lock: Optional[asyncio.Lock] = None
        self._owner: Optional[Any] = None
        self._depth = 0

    async def __aenter__(self) -> "_ReentrantAsyncLock":
        loop = asyncio.get_running_loop()
        if self._lock is None or self._loop is not loop:
            # New (or first) loop: the previous loop's lock and ownership are defunct
            self._loop = loop
            self._lock = asyncio.Lock()
            self._owner = None
            self._depth = 0
        task = asyncio.current_task()
        if self._owner is task:
            self._depth += 1
            return self
        await self._lock.acquire()
        self._owner = task
        self._depth = 1
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._depth -= 1
        if self._depth == 0:
            self._owner = None
            self._lock.release()  # type: ignore[union-attr]


class TableResolutionCache:
    """Resolved Table objects for one adapter instance, keyed by (table_type, table_name).

    Held by composition on ``BaseDb`` / ``AsyncBaseDb``. Only successful
    resolutions are stored: a missing table is re-checked on the next call, so
    a table created later (including by another process) is still picked up.
    Keying by type keeps two logical types configured to the same physical
    name from aliasing. Per-process scope: other replicas hold their own
    cache, so restart them after cross-process schema changes.
    """

    def __init__(self) -> None:
        # Adapters where table existence is not a process-wide fact
        # (e.g. in-memory SQLite) set this to False to disable caching.
        self.enabled: bool = True
        self._tables: Dict[Tuple[str, str], Any] = {}

    def __contains__(self, key: Tuple[str, str]) -> bool:
        return key in self._tables

    def __len__(self) -> int:
        return len(self._tables)

    def get(self, table_type: str, table_name: str) -> Optional[Any]:
        if not self.enabled:
            return None
        return self._tables.get((table_type, table_name))

    def store(self, table_type: str, table_name: str, table: Any, metadata: Any) -> None:
        """Cache a resolved table.

        Only the object currently registered on the metadata is stored (an
        identity check, not a name check), so a resolver suspended across an
        invalidation cannot re-pin its stale table under the fresh one.
        """
        if not self.enabled or table is None:
            return
        if metadata is not None and not any(t is table for t in metadata.tables.values()):
            log_debug(
                f"Table cache: refused stale store for '{table_name}' ({table_type}); object is no longer registered"
            )
            return
        self._tables[(table_type, table_name)] = table

    def invalidate(self, table_name: str, metadata: Any) -> None:
        """Forget a resolved table after a schema change (ALTER/DROP).

        The metadata entry is removed FIRST: a resolver racing this call then
        at worst gets a cache hit on the soon-to-be-popped entry (stale for one
        read), instead of re-resolving through the still-registered metadata
        key and permanently re-pinning the old object.
        """
        if metadata is not None:
            for table in list(metadata.tables.values()):
                if table.name == table_name:
                    metadata.remove(table)
        evicted = 0
        for key in [k for k in self._tables if k[1] == table_name]:
            self._tables.pop(key, None)
            evicted += 1
        log_debug(f"Table cache: invalidated '{table_name}' ({evicted} cached resolution(s) evicted)", log_level=2)

    def clear(self) -> None:
        self._tables.clear()


_FK_EDGES = {
    "runs": [("sessions", "session_table_name")],
    "sandbox_bindings": [("sessions", "session_table_name"), ("runs", "runs_table_name")],
    "spans": [("traces", "trace_table_name")],
    "schedule_runs": [("schedules", "schedules_table_name")],
    "component_configs": [("components", "components_table_name")],
    "component_links": [
        ("components", "components_table_name"),
        ("component_configs", "component_configs_table_name"),
    ],
}


def _fk_dependencies_for(db: Any, table_type: str) -> List[Tuple[str, str]]:
    """(table_type, table_name) pairs the given table type MAY declare foreign keys to.

    The map is a superset across dialects; callers must consult their own
    schema definition and only register parents when the dependent table
    actually declares a foreign key in that dialect.
    """
    dependencies = []
    for ref_type, attr in _FK_EDGES.get(table_type, []):
        ref_name = getattr(db, attr, None)
        if ref_name:
            dependencies.append((ref_type, ref_name))
    return dependencies


class BaseDb(ABC):
    """Base abstract class for all our Database implementations."""

    # We assume the database to be up to date with the 2.0.0 release
    default_schema_version = "2.0.0"

    def __init__(
        self,
        session_table: Optional[str] = None,
        runs_table: Optional[str] = None,
        memory_table: Optional[str] = None,
        metrics_table: Optional[str] = None,
        component_metrics_table: Optional[str] = None,
        aggregate_metrics_table: Optional[str] = None,
        metrics_refreshes_table: Optional[str] = None,
        eval_table: Optional[str] = None,
        knowledge_table: Optional[str] = None,
        traces_table: Optional[str] = None,
        spans_table: Optional[str] = None,
        versions_table: Optional[str] = None,
        components_table: Optional[str] = None,
        component_configs_table: Optional[str] = None,
        component_links_table: Optional[str] = None,
        learnings_table: Optional[str] = None,
        schedules_table: Optional[str] = None,
        goals_table: Optional[str] = None,
        sources_table: Optional[str] = None,
        projects_table: Optional[str] = None,
        tasks_table: Optional[str] = None,
        schedule_runs_table: Optional[str] = None,
        job_table: Optional[str] = None,
        approvals_table: Optional[str] = None,
        auth_tokens_table: Optional[str] = None,
        service_accounts_table: Optional[str] = None,
        mcp_oauth_clients_table: Optional[str] = None,
        mcp_oauth_transactions_table: Optional[str] = None,
        mcp_oauth_codes_table: Optional[str] = None,
        mcp_oauth_refresh_tokens_table: Optional[str] = None,
        mcp_oauth_keys_table: Optional[str] = None,
        id: Optional[str] = None,
    ):
        self.id = id or str(uuid4())
        self.session_table_name = session_table or "agno_sessions"
        # The runs table foreign-keys to THIS db's session table. If the caller
        # customized session_table but not runs_table, defaulting to the shared
        # "agno_runs" would FK-lock it to whichever db created the table first,
        # silently dropping every other db's runs (the run insert violates the
        # FK and is swallowed). Derive a session-table-scoped runs name so each
        # session table owns a correctly foreign-keyed runs table by default.
        if runs_table:
            self.runs_table_name = runs_table
        elif session_table and session_table != "agno_sessions":
            self.runs_table_name = f"{session_table}_runs"
        else:
            self.runs_table_name = "agno_runs"
        self.memory_table_name = memory_table or "agno_memories"
        self.metrics_table_name = metrics_table or "agno_metrics"
        # Named after a custom session table, so two databases sharing one schema never rebuild each other's metrics.
        # On PostgreSQL a name over 63 bytes keeps its suffix and is shortened with a digest, so no two tables share it
        from agno.db.utils import bound_index_name

        if component_metrics_table:
            self.component_metrics_table_name = component_metrics_table
        elif session_table and session_table != "agno_sessions":
            self.component_metrics_table_name = bound_index_name(
                type(self).__name__, session_table, "_component_metrics"
            )
        else:
            self.component_metrics_table_name = "agno_component_metrics"
        if aggregate_metrics_table:
            self.aggregate_metrics_table_name = aggregate_metrics_table
        elif session_table and session_table != "agno_sessions":
            self.aggregate_metrics_table_name = bound_index_name(
                type(self).__name__, session_table, "_aggregate_metrics"
            )
        else:
            self.aggregate_metrics_table_name = "agno_aggregate_metrics"
        if metrics_refreshes_table:
            self.metrics_refreshes_table_name = metrics_refreshes_table
        elif session_table and session_table != "agno_sessions":
            self.metrics_refreshes_table_name = bound_index_name(
                type(self).__name__, session_table, "_metrics_refreshes"
            )
        else:
            self.metrics_refreshes_table_name = "agno_metrics_refreshes"
        self.eval_table_name = eval_table or "agno_eval_runs"
        self.eval_suites_table_name = (
            bound_index_name(type(self).__name__, self.eval_table_name, "_suites")
            if self.eval_table_name != "agno_eval_runs"
            else "agno_eval_suites"
        )
        self.knowledge_table_name = knowledge_table or "agno_knowledge"
        self.trace_table_name = traces_table or "agno_traces"
        self.span_table_name = spans_table or "agno_spans"
        self.versions_table_name = versions_table or "agno_schema_versions"
        self.components_table_name = components_table or "agno_components"
        self.component_configs_table_name = component_configs_table or "agno_component_configs"
        self.component_links_table_name = component_links_table or "agno_component_links"
        self.learnings_table_name = learnings_table or "agno_learnings"
        self.schedules_table_name = schedules_table or "agno_schedules"
        self.goals_table_name = goals_table or "agno_company_goals"
        self.company_table_name = self.goals_table_name + "_details"
        self.goal_declarations_table_name = bound_index_name(
            type(self).__name__, self.goals_table_name, "_declarations"
        )
        self.findings_table_name = bound_index_name(type(self).__name__, self.goals_table_name, "_findings")
        self.sources_table_name = sources_table or "agno_company_sources"
        self.projects_table_name = projects_table or "agno_company_projects"
        self.tasks_table_name = tasks_table or "agno_company_tasks"
        self.schedule_runs_table_name = schedule_runs_table or "agno_schedule_runs"
        self.job_table_name = job_table or "agno_jobs"
        self.tool_results_table_name = "agno_tool_results"
        self.compactions_table_name = "agno_compactions"
        self.transcripts_table_name = "agno_transcripts"
        self.approvals_table_name = approvals_table or "agno_approvals"
        self.auth_tokens_table_name = auth_tokens_table or "agno_auth_tokens"
        self.service_accounts_table_name = service_accounts_table or "agno_service_accounts"
        # Built-in MCP OAuth authorization server store (see agno.os.mcp_auth_builtin).
        self.mcp_oauth_clients_table_name = mcp_oauth_clients_table or "agno_mcp_oauth_clients"
        self.mcp_oauth_transactions_table_name = mcp_oauth_transactions_table or "agno_mcp_oauth_transactions"
        self.mcp_oauth_codes_table_name = mcp_oauth_codes_table or "agno_mcp_oauth_codes"
        self.mcp_oauth_refresh_tokens_table_name = mcp_oauth_refresh_tokens_table or "agno_mcp_oauth_refresh_tokens"
        self.mcp_oauth_keys_table_name = mcp_oauth_keys_table or "agno_mcp_oauth_keys"
        # Authorization tables. Renameable like any other agno table; only the sync
        # SQLAlchemy backends implement the methods that use them.
        self.authz_policy_table_name = "agno_authz_policy"
        self.authz_grouping_table_name = "agno_authz_grouping"
        self.authz_roles_table_name = "agno_authz_roles"
        self.authz_users_table_name = "agno_authz_users"
        self.authz_audit_table_name = "agno_authz_audit"
        self.authz_decisions_table_name = "agno_authz_decisions"

        # Avoids re-running the existence check and schema validation on
        # every query; see TableResolutionCache.
        self._table_cache = TableResolutionCache()
        # Serializes table resolution: concurrent reflection into the shared
        # metadata can expose a half-built Table to other threads. Reentrant
        # because resolving a table may resolve its FK parents.
        self._resolve_lock = threading.RLock()

    def _table_if_created(self, table_type: str, recheck_after: float = 60.0) -> Optional[Any]:
        """A table that may not exist yet, checked at most once per ``recheck_after`` seconds while missing.

        A table this process creates is cached, so it shows at once; one another process creates shows
        within ``recheck_after``.
        """
        cached = self._table_cache.get(table_type, getattr(self, table_type + "_table_name"))
        if cached is not None:
            return cached
        missing = self.__dict__.setdefault("_missing_table_rechecks", {})
        if time.monotonic() < missing.get(table_type, 0.0):
            return None
        table = self._get_table(table_type=table_type)  # type: ignore[attr-defined]
        if table is None:
            missing[table_type] = time.monotonic() + recheck_after
        return table

    def _get_or_create_table(
        self, table_name: str, table_type: str, create_table_if_not_found: Optional[bool] = False
    ) -> Optional[Any]:
        """Resolve a table through the cache; delegate cold resolution to ``_resolve_table``.

        Cache hits are lock-free. Read-only probes of an absent table return
        None without the lock, so a permanently missing table does not
        serialize resolution of everything else. Cold resolution is serialized:
        concurrent reflection into the shared metadata can expose a half-built
        Table to other threads.
        """
        cached = self._table_cache.get(table_type, table_name)
        if cached is not None:
            return cached
        from agno.db.utils import company_migration_required_error, legacy_company_table

        legacy_table = legacy_company_table(self, table_type)
        creates_company_table = False
        if legacy_table is not None and self.table_exists(legacy_table):
            from agno.db.migrations.versions.v3_3_0 import company_table_pending

            # An agno 3.2 process that starts after the migration creates its table again.
            if company_table_pending(self, table_type):
                raise company_migration_required_error(legacy_table, table_name)
        elif legacy_table is not None and create_table_if_not_found:
            creates_company_table = not self.table_exists(table_name)
        if not create_table_if_not_found and not self.table_exists(table_name):
            log_debug(f"Table '{table_name}' does not exist", log_level=2)
            return None
        with self._resolve_lock:
            cached = self._table_cache.get(table_type, table_name)
            if cached is not None:
                return cached
            table = self._resolve_table(
                table_name=table_name, table_type=table_type, create_table_if_not_found=create_table_if_not_found
            )
        if creates_company_table:
            from agno.db.migrations.versions.v3_3_0 import record_company_table

            record_company_table(self, table_type)
        return table

    def _resolve_table(
        self, table_name: str, table_type: str, create_table_if_not_found: Optional[bool] = False
    ) -> Optional[Any]:
        """Adapter-specific resolution (existence check, validation, reflect or create)."""
        raise NotImplementedError

    def _get_cached_table(self, table_type: str, table_name: str) -> Optional[Any]:
        return self._table_cache.get(table_type, table_name)

    def _store_resolved_table(self, table_type: str, table_name: str, table: Any) -> None:
        self._table_cache.store(table_type, table_name, table, getattr(self, "metadata", None))

    def _invalidate_table_cache(self, table_name: str) -> None:
        self._table_cache.invalidate(table_name, getattr(self, "metadata", None))

    def _fk_dependencies(self, table_type: str) -> List[Tuple[str, str]]:
        return _fk_dependencies_for(self, table_type)

    def to_dict(self) -> Dict[str, Any]:
        """
        Serialize common DB fields (table names + id). Subclasses may extend this.
        """
        config = {
            "id": self.id,
            "session_table": self.session_table_name,
            "job_table": self.job_table_name,
            "runs_table": self.runs_table_name,
            "memory_table": self.memory_table_name,
            "component_metrics_table": self.component_metrics_table_name,
            "aggregate_metrics_table": self.aggregate_metrics_table_name,
            "metrics_refreshes_table": self.metrics_refreshes_table_name,
            "eval_table": self.eval_table_name,
            "knowledge_table": self.knowledge_table_name,
            "traces_table": self.trace_table_name,
            "spans_table": self.span_table_name,
            "versions_table": self.versions_table_name,
            "components_table": self.components_table_name,
            "component_configs_table": self.component_configs_table_name,
            "component_links_table": self.component_links_table_name,
            "learnings_table": self.learnings_table_name,
            "schedules_table": self.schedules_table_name,
            "goals_table": self.goals_table_name,
            "sources_table": self.sources_table_name,
            "projects_table": self.projects_table_name,
            "tasks_table": self.tasks_table_name,
            "schedule_runs_table": self.schedule_runs_table_name,
            "approvals_table": self.approvals_table_name,
            "auth_tokens_table": self.auth_tokens_table_name,
            "service_accounts_table": self.service_accounts_table_name,
            "mcp_oauth_clients_table": self.mcp_oauth_clients_table_name,
            "mcp_oauth_transactions_table": self.mcp_oauth_transactions_table_name,
            "mcp_oauth_codes_table": self.mcp_oauth_codes_table_name,
            "mcp_oauth_refresh_tokens_table": self.mcp_oauth_refresh_tokens_table_name,
            "mcp_oauth_keys_table": self.mcp_oauth_keys_table_name,
        }
        # The deprecated metrics_table is kept only when it was renamed, so loading a database that never set it does
        # not warn
        if self.metrics_table_name != "agno_metrics":
            config["metrics_table"] = self.metrics_table_name
        return config

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BaseDb":
        """
        Reconstruct using only fields defined in BaseDb. Subclasses should override this.
        """
        from agno.db.utils import goals_table_from_dict

        return cls(
            session_table=data.get("session_table"),
            runs_table=data.get("runs_table"),
            memory_table=data.get("memory_table"),
            metrics_table=data.get("metrics_table"),
            component_metrics_table=data.get("component_metrics_table"),
            aggregate_metrics_table=data.get("aggregate_metrics_table"),
            metrics_refreshes_table=data.get("metrics_refreshes_table"),
            eval_table=data.get("eval_table"),
            knowledge_table=data.get("knowledge_table"),
            traces_table=data.get("traces_table"),
            spans_table=data.get("spans_table"),
            versions_table=data.get("versions_table"),
            components_table=data.get("components_table"),
            component_configs_table=data.get("component_configs_table"),
            component_links_table=data.get("component_links_table"),
            learnings_table=data.get("learnings_table"),
            schedules_table=data.get("schedules_table"),
            goals_table=goals_table_from_dict(data),
            sources_table=data.get("sources_table"),
            projects_table=data.get("projects_table"),
            tasks_table=data.get("tasks_table"),
            schedule_runs_table=data.get("schedule_runs_table"),
            approvals_table=data.get("approvals_table"),
            auth_tokens_table=data.get("auth_tokens_table"),
            service_accounts_table=data.get("service_accounts_table"),
            mcp_oauth_clients_table=data.get("mcp_oauth_clients_table"),
            mcp_oauth_transactions_table=data.get("mcp_oauth_transactions_table"),
            mcp_oauth_codes_table=data.get("mcp_oauth_codes_table"),
            mcp_oauth_refresh_tokens_table=data.get("mcp_oauth_refresh_tokens_table"),
            mcp_oauth_keys_table=data.get("mcp_oauth_keys_table"),
            id=data.get("id"),
        )

    @abstractmethod
    def table_exists(self, table_name: str) -> bool:
        raise NotImplementedError

    def _create_all_tables(self) -> None:
        """Create all tables for this database."""
        pass

    def close(self) -> None:
        """Close database connections and release resources.

        Override in subclasses to properly dispose of connection pools.
        Should be called during application shutdown.
        """
        pass

    # --- Schema Version ---
    @abstractmethod
    def get_latest_schema_version(self, table_name: str):
        raise NotImplementedError

    @abstractmethod
    def upsert_schema_version(self, table_name: str, version: str):
        """Upsert the schema version into the database."""
        raise NotImplementedError

    # --- Sessions ---
    #
    # Referential-integrity contract for ``session_id`` → runs:
    #
    # SQL adapters (Postgres, MySQL, SQLite) enforce this at the DB layer
    # via ``ON DELETE CASCADE`` on ``agno_runs.session_id`` — deleting a
    # session automatically deletes its runs, atomically and race-free.
    # SQLite additionally requires ``PRAGMA foreign_keys = ON`` which the
    # adapter sets on every connection.
    #
    # SingleStore parses FK syntax but does NOT enforce it at runtime — the
    # constraint is emitted for schema documentation only; ``delete_session``
    # performs an application-level cascade.
    #
    # NoSQL adapters (Mongo, Firestore, Redis, DynamoDB, GCS-JSON, SurrealDB)
    # have no FK primitive; each ``delete_session`` implementation deletes
    # the session's runs explicitly before/after removing the session doc.
    # Best-effort — a crash between the two writes can leave orphan runs;
    # partial-migration cleanup and admin tooling should tolerate this.
    def reassign_session_owner(self, session_id: str, *, previous_user_id: str, user_id: Optional[str]) -> bool:
        """Transfer an idle session only when its stored owner still matches."""
        raise NotImplementedError

    @abstractmethod
    def delete_session(self, session_id: str, user_id: Optional[str] = None) -> bool:
        raise NotImplementedError

    @abstractmethod
    def delete_sessions(self, session_ids: List[str], user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_session(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        deserialize: Optional[bool] = True,
        runs_limit: Optional[int] = None,
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        # runs_limit: attach only the most recent N context-relevant runs. Adapters
        # that don't optimize this MUST still accept it and load the full history
        # (a safe, unbounded superset); adapters that can push it to the DB do so.
        raise NotImplementedError

    @abstractmethod
    def get_sessions(
        self,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        component_id: Optional[str] = None,
        session_name: Optional[str] = None,
        start_timestamp: Optional[int] = None,
        end_timestamp: Optional[int] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        deserialize: Optional[bool] = True,
        include_runs: bool = True,
    ) -> Union[List[Session], Tuple[List[Dict[str, Any]], int]]:
        raise NotImplementedError

    def search_sessions(
        self,
        filter_expr: Optional[Dict[str, Any]] = None,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Search session fields before pagination, retaining only the requested page.

        Adapters whose ``get_sessions`` accepts ``filter_expr`` filter natively. Others use a
        portable fallback that reads every visible session once, without run histories where
        supported, so its cost scales with the number of sessions visible to the caller.
        """
        from inspect import signature

        from agno.db.session_filters import matches_session_filter, normalize_session_filter

        if page < 1 or limit < 1:
            raise ValueError("Page and limit must be positive")
        if sort_by not in ("created_at", "updated_at") or sort_order not in ("asc", "desc"):
            raise ValueError("Invalid session sort")
        expression = normalize_session_filter(filter_expr)
        parameters = signature(self.get_sessions).parameters
        query: Dict[str, Any] = dict(
            session_type=session_type, user_id=user_id, sort_by=sort_by, sort_order=sort_order, deserialize=False
        )
        if expression is None or "filter_expr" in parameters:
            native: Dict[str, Any] = {"filter_expr": expression} if expression is not None else {}
            result = self.get_sessions(**query, **native, limit=limit, page=page)
            return cast(Tuple[List[Dict[str, Any]], int], result)
        # One unpaginated read gives a consistent snapshot and avoids rescanning adapters that page in memory.
        skip_runs = "include_runs" in parameters
        run_options: Dict[str, Any] = {"include_runs": False} if skip_runs else {}
        result = self.get_sessions(**query, **run_options)
        sessions, _ = cast(Tuple[List[Dict[str, Any]], int], result)
        matches = [session for session in sessions if matches_session_filter(session, expression)]
        results = matches[(page - 1) * limit : page * limit]
        if skip_runs:
            # Runs were skipped while scanning; load them for unnamed sessions so display names can be inferred.
            from agno.db.utils import merge_runs_table_with_legacy_blob

            unnamed = [
                index
                for index, session in enumerate(results)
                if session.get("session_name") is None
                and (session.get("session_data") or {}).get("session_name") is None
            ]
            runs_by_session = self._get_sessions_runs([results[i]["session_id"] for i in unnamed]) if unnamed else {}
            for index in unnamed:
                session = results[index]
                if runs_by_session is not None:
                    table_runs = runs_by_session.get(session["session_id"], [])
                    session["runs"] = merge_runs_table_with_legacy_blob(table_runs, session.get("runs"))
                    continue
                full_session = self.get_session(session_id=session["session_id"], user_id=user_id, deserialize=False)
                if isinstance(full_session, dict):
                    results[index] = full_session
        return results, len(matches)

    def _get_sessions_runs(self, session_ids: List[str]) -> Optional[Dict[str, List[Dict[str, Any]]]]:
        """Run dicts for several sessions in one read, or None when the adapter can only load them per session."""
        return None

    @abstractmethod
    def rename_session(
        self,
        session_id: str,
        session_type: Optional[SessionType],
        session_name: str,
        user_id: Optional[str] = None,
        deserialize: Optional[bool] = True,
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    def upsert_session(
        self, session: Session, deserialize: Optional[bool] = True
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    def upsert_sessions(
        self,
        sessions: List[Session],
        deserialize: Optional[bool] = True,
        preserve_updated_at: bool = False,
    ) -> List[Union[Session, Dict[str, Any]]]:
        """Bulk upsert multiple sessions for improved performance on large datasets."""
        raise NotImplementedError

    # --- Runs ---
    def get_run(
        self, run_id: str, deserialize: Optional[bool] = True
    ) -> Optional[Union[RunOutput, TeamRunOutput, WorkflowRunOutput, Dict[str, Any]]]:
        """Read a single run from the runs storage.

        Adapters that store runs in a dedicated table/collection override this.
        Adapters that have not been ported to v3 storage return ``None``.
        """
        return None

    def cancel_pending_run(
        self,
        run_id: str,
        *,
        session_id: str,
        reason: str,
        user_id: Optional[str] = None,
        expected_status: str = "PENDING",
    ) -> bool:
        """Atomically cancel an observed Pending or Running run, preserving other statuses and data.

        Return whether the row changed. Unsupported adapters must fail rather
        than fall back to a read followed by an unconditional write.
        """
        raise NotImplementedError

    def get_runs(
        self,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        status: Optional[RunStatus] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        deserialize: Optional[bool] = True,
    ) -> Union[List[Union[RunOutput, TeamRunOutput, WorkflowRunOutput]], Tuple[List[Dict[str, Any]], int]]:
        """Get runs matching the given filters.

        Adapters that store runs in a dedicated table/collection override this.
        Adapters that have not been ported return an empty list (or empty tuple).
        """
        if deserialize:
            return []
        return [], 0

    def upsert_run(
        self,
        run: Union[RunOutput, TeamRunOutput, WorkflowRunOutput, Dict[str, Any]],
        session_id: str,
        user_id: Optional[str] = None,
        run_index: Optional[int] = None,
    ) -> None:
        """Upsert a single run to the runs storage.

        Adapters that store runs in a dedicated table/collection override this.
        Adapters that have not been ported raise ``NotImplementedError`` — callers
        should check ``hasattr(db, "upsert_run")`` is insufficient now that the
        method is on the base class; check ``type(db).upsert_run is not BaseDb.upsert_run``
        instead, or simply let the NotImplementedError bubble up.
        """
        raise NotImplementedError(
            f"{type(self).__name__} does not implement upsert_run yet. Use upsert_session() to persist runs inline."
        )

    def delete_run(self, run_id: str) -> bool:
        """Delete a single run from the runs storage.

        Adapters that store runs in a dedicated table/collection override this.
        Adapters that have not been ported return ``False``.
        """
        return False

    def delete_runs(self, run_ids: List[str]) -> None:
        """Bulk-delete runs from the runs storage.

        Adapters that store runs in a dedicated table/collection override this.
        No-op on adapters that have not been ported.
        """
        return None

    # --- Memory ---
    @abstractmethod
    def clear_memories(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete_user_memory(self, memory_id: str, user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete_user_memories(self, memory_ids: List[str], user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_all_memory_topics(self, user_id: Optional[str] = None) -> List[str]:
        raise NotImplementedError

    @abstractmethod
    def get_user_memory(
        self,
        memory_id: str,
        deserialize: Optional[bool] = True,
        user_id: Optional[str] = None,
    ) -> Optional[Union[UserMemory, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    def get_user_memories(
        self,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        topics: Optional[List[str]] = None,
        search_content: Optional[str] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        deserialize: Optional[bool] = True,
    ) -> Union[List[UserMemory], Tuple[List[Dict[str, Any]], int]]:
        raise NotImplementedError

    @abstractmethod
    def get_user_memory_stats(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        raise NotImplementedError

    @abstractmethod
    def upsert_user_memory(
        self, memory: UserMemory, deserialize: Optional[bool] = True
    ) -> Optional[Union[UserMemory, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    def upsert_memories(
        self,
        memories: List[UserMemory],
        deserialize: Optional[bool] = True,
        preserve_updated_at: bool = False,
    ) -> List[Union[UserMemory, Dict[str, Any]]]:
        """Bulk upsert multiple memories for improved performance on large datasets."""
        raise NotImplementedError

    # --- Metrics ---
    # ``user_id`` picks the metrics bucket: ``None`` returns every bucket, a name returns that
    # user's, and ``""`` returns the unowned bucket (sessions written without a user_id).
    @abstractmethod
    def get_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        raise NotImplementedError

    @abstractmethod
    def calculate_metrics(self, rebuild_from: Optional[date] = None) -> Optional[Any]:
        raise NotImplementedError

    def calculate_metrics_dates(
        self, should_stop: Optional[Callable[[], bool]] = None, rebuild_from: Optional[date] = None
    ) -> Optional[List[date]]:
        """Calculate metrics as calculate_metrics does, returning only the days calculated, and stop between days or
        a day's batches once should_stop returns True."""
        raise NotImplementedError

    def stop_metrics_refresh_on_read(self) -> None:
        """Stop calculating metrics before a read, for a database whose metrics are calculated in the background."""
        return None

    def get_metrics_by_date(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        """The metrics of every user, one row per day, and when they were last updated."""
        from agno.db.utils import aggregate_metrics_by_date

        metrics, latest_updated_at = self.get_metrics(starting_date=starting_date, ending_date=ending_date)
        return aggregate_metrics_by_date(metrics), latest_updated_at

    # --- Component Metrics (Optional) ---
    # ``user_id`` works as in get_metrics: ``None`` totals every owner, a name that user's rows, ``""`` unowned rows.

    def get_component_metrics(
        self,
        starting_date: date,
        ending_date: date,
        user_id: Optional[str] = None,
        fields: Optional[List[str]] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        """The component metrics totals of each day in the date range, and when they were last updated."""
        raise NotImplementedError

    def get_metrics_totals(
        self,
        starting_date: date,
        ending_date: date,
        user_id: Optional[str] = None,
        fields: Optional[List[str]] = None,
    ) -> Tuple[Dict[str, Any], Optional[int]]:
        """The component metrics totals of the whole date range, and when they were last updated."""
        raise NotImplementedError

    def get_metrics_versions(self, starting_date: date, ending_date: date) -> Optional[Dict[str, int]]:
        """The version of each everyone aggregate metrics row in the date range, ``None`` until a first calculation."""
        raise NotImplementedError

    def get_metrics_refresh_status(self) -> Optional[Dict[str, Any]]:
        """The status of the most recent calculate_metrics, shared by every process: 'running', 'completed' or
        'failed', when it started and finished, and its error. ``None`` before the first one."""
        raise NotImplementedError

    # --- Knowledge ---
    # ``user_id`` scopes reads to that user's rows plus shared (``user_id IS NULL``) rows;
    # ``None`` applies no scoping. Deletes are stricter — see ``delete_knowledge_content``.
    @abstractmethod
    def delete_knowledge_content(self, id: str, user_id: Optional[str] = None):
        """Delete a knowledge row from the database.

        Args:
            id (str): The ID of the knowledge row to delete.
            user_id (Optional[str]): When set, only delete rows owned by this user. Shared rows
                are readable by every scoped caller but deletable only by the unscoped path.
        """
        raise NotImplementedError

    @abstractmethod
    def get_knowledge_content(self, id: str, user_id: Optional[str] = None) -> Optional[KnowledgeRow]:
        """Get a knowledge row from the database.

        Args:
            id (str): The ID of the knowledge row to get.
            user_id (Optional[str]): Restrict to this user's rows plus shared rows.

        Returns:
            Optional[KnowledgeRow]: The knowledge row, or None if it doesn't exist.
        """
        raise NotImplementedError

    @abstractmethod
    def get_knowledge_contents(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        linked_to: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[List[KnowledgeRow], int]:
        """Get all knowledge contents from the database.

        Args:
            limit (Optional[int]): The maximum number of knowledge contents to return.
            page (Optional[int]): The page number.
            sort_by (Optional[str]): The column to sort by.
            sort_order (Optional[str]): The order to sort by.
            linked_to (Optional[str]): Filter by linked_to value (knowledge instance name).
            user_id (Optional[str]): Restrict to this user's rows plus shared rows.

        Returns:
            Tuple[List[KnowledgeRow], int]: The knowledge contents and total count.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        raise NotImplementedError

    @abstractmethod
    def upsert_knowledge_content(self, knowledge_row: KnowledgeRow):
        """Upsert knowledge content in the database.

        Args:
            knowledge_row (KnowledgeRow): The knowledge row to upsert. Its ``user_id`` carries
                the owner, ``None`` for shared uploads.

        Returns:
            Optional[KnowledgeRow]: The upserted knowledge row, or None if the operation fails.
        """
        raise NotImplementedError

    # --- Saved eval suites ---
    def create_eval_suite(self, definition: Dict[str, Any], user_id: Optional[str] = None) -> Dict[str, Any]:
        """Save a new target-independent definition with a server-generated id."""
        raise NotImplementedError

    def get_eval_suite(self, suite_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Read the current definition visible to this user."""
        raise NotImplementedError

    def get_eval_suites(
        self, *, user_id: Optional[str] = None, limit: int = 20, page: int = 1
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List suite summaries without loading case inputs."""
        raise NotImplementedError

    def update_eval_suite(
        self, suite_id: str, definition: Dict[str, Any], *, expected_revision: int, user_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Replace the requested revision or raise EvalSuiteConflict."""
        raise NotImplementedError

    def delete_eval_suite(self, suite_id: str, *, expected_revision: int, user_id: Optional[str] = None) -> bool:
        """Delete a saved definition without removing its historical runs."""
        raise NotImplementedError

    # --- Evals ---
    @abstractmethod
    def create_eval_run(self, eval_run: EvalRunRecord) -> Optional[EvalRunRecord]:
        raise NotImplementedError

    @abstractmethod
    def delete_eval_runs(self, eval_run_ids: List[str], user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_eval_run(
        self, eval_run_id: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[EvalRunRecord, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    def get_eval_runs(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        model_id: Optional[str] = None,
        filter_type: Optional[EvalFilterType] = None,
        eval_type: Optional[List[EvalType]] = None,
        deserialize: Optional[bool] = True,
        user_id: Optional[str] = None,
        status: Optional[str] = None,
        suite_id: Optional[str] = None,
    ) -> Union[List[EvalRunRecord], Tuple[List[Dict[str, Any]], int]]:
        raise NotImplementedError

    @abstractmethod
    def rename_eval_run(
        self, eval_run_id: str, name: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[EvalRunRecord, Dict[str, Any]]]:
        raise NotImplementedError

    def update_eval_run_user_id(self, eval_run_id: str, user_id: str) -> None:
        raise NotImplementedError

    def update_eval_run_data(self, eval_run_id: str, eval_data: Dict[str, Any]) -> None:
        raise NotImplementedError

    # --- Traces ---
    @abstractmethod
    def upsert_trace(self, trace: "Trace") -> None:
        """Create or update a single trace record in the database.

        Args:
            trace: The Trace object to store (one per trace_id).
        """
        raise NotImplementedError

    @abstractmethod
    def get_trace(
        self,
        trace_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ):
        """Get a single trace by trace_id (or run_id).

        A trace_id deterministically identifies one trace, which already
        belongs to one agent / team / workflow / session / user. Adding any of
        those as filters would just narrow a unique lookup redundantly — they
        don't belong here. Ownership / authorization checks live at the route
        layer (compare ``trace.user_id`` to the caller after fetching).

        Args:
            trace_id: The unique trace identifier.
            run_id: Fallback lookup when the caller has run_id but not trace_id
                (one trace per run, so this is also a unique alternative key).

        Returns:
            Optional[Trace]: The trace if found, None otherwise.
        """
        raise NotImplementedError

    @abstractmethod
    def get_traces(
        self,
        run_id: Optional[str] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        status: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: Optional[int] = 20,
        page: Optional[int] = 1,
        filter_expr: Optional[Dict[str, Any]] = None,
    ) -> tuple[List, int]:
        """Get traces matching the provided filters with pagination.

        Args:
            run_id: Filter by run ID.
            session_id: Filter by session ID.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            workflow_id: Filter by workflow ID.
            status: Filter by status (OK, ERROR).
            start_time: Filter traces starting after this datetime.
            end_time: Filter traces ending before this datetime.
            limit: Maximum number of traces to return per page.
            page: Page number (1-indexed).
            filter_expr: Advanced filter expression dict (from FilterExpr.to_dict()).
                Supports composable queries with AND/OR/NOT logic and operators
                like EQ, NEQ, GT, GTE, LT, LTE, IN, CONTAINS, STARTSWITH.

        Returns:
            tuple[List[Trace], int]: Tuple of (list of matching traces with datetime fields, total count).
        """
        raise NotImplementedError

    @abstractmethod
    def get_trace_stats(
        self,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: Optional[int] = 20,
        page: Optional[int] = 1,
        filter_expr: Optional[Dict[str, Any]] = None,
        group_by: Literal["session", "agent", "team", "workflow", "endpoint"] = "session",
    ) -> tuple[List[Dict[str, Any]], int]:
        """Get trace statistics grouped by session or by component.

        Args:
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            workflow_id: Filter by workflow ID.
            start_time: Filter sessions with traces created after this datetime.
            end_time: Filter sessions with traces created before this datetime.
            limit: Maximum number of groups to return per page.
            page: Page number (1-indexed).
            filter_expr: Advanced filter expression dict (from FilterExpr.to_dict()).
            group_by: Grouping key. "session" (default) groups by session_id and keeps
                the original output shape. "agent", "team" and "workflow" group by the
                corresponding component id and add duration and error aggregates.
                "endpoint" groups traces that carry no component id at all (HTTP/MCP
                entrypoint wrappers) by trace name, with the same aggregates.
                Backends may support only the default "session" grouping.

        Returns:
            tuple[List[Dict], int]: Tuple of (list of stats dicts, total count).
                With group_by="session", each dict contains: session_id, user_id,
                agent_id, team_id, workflow_id, total_traces, first_trace_at (datetime),
                last_trace_at (datetime).
                With a component grouping, each dict contains: <group>_id, total_traces,
                total_sessions, avg_duration_ms, p95_duration_ms, max_duration_ms,
                error_traces (traces with status ERROR), first_trace_at (datetime),
                last_trace_at (datetime). Traces without the grouping id are excluded.
                With group_by="endpoint", the grouping key is name instead of <group>_id.

        Raises:
            NotImplementedError: If the backend does not support the requested grouping.
        """
        raise NotImplementedError

    # --- Spans ---
    @abstractmethod
    def create_span(self, span: "Span") -> None:
        """Create a single span in the database.

        Args:
            span: The Span object to store.
        """
        raise NotImplementedError

    @abstractmethod
    def create_spans(self, spans: List) -> None:
        """Create multiple spans in the database as a batch.

        Args:
            spans: List of Span objects to store.
        """
        raise NotImplementedError

    @abstractmethod
    def get_span(self, span_id: str):
        """Get a single span by its span_id.

        Args:
            span_id: The unique span identifier.

        Returns:
            Optional[Span]: The span if found, None otherwise.
        """
        raise NotImplementedError

    @abstractmethod
    def get_spans(
        self,
        trace_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        limit: Optional[int] = 1000,
    ) -> List:
        """Get spans matching the provided filters.

        Args:
            trace_id: Filter by trace ID.
            parent_span_id: Filter by parent span ID.
            limit: Maximum number of spans to return.

        Returns:
            List[Span]: List of matching spans.
        """
        raise NotImplementedError

    # This method is optional. Override in subclasses that support SQL-side span aggregation.
    def get_span_stats(
        self,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        name: Optional[str] = None,
        span_type: Optional[str] = None,
        limit: Optional[int] = 20,
        page: Optional[int] = 1,
        sort_by: str = "total_calls",
        sort_order: str = "desc",
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Get span statistics aggregated by span name.

        Aggregates over span names, durations and status only. Never reads span
        attributes payloads, which can hold full conversation content.

        Args:
            agent_id: Only include spans belonging to traces of this agent.
            team_id: Only include spans belonging to traces of this team.
            workflow_id: Only include spans belonging to traces of this workflow.
            start_time: Only include spans starting after this datetime.
            end_time: Only include spans starting before this datetime.
            name: Filter by exact span name.
            span_type: Filter by span type (e.g. AGENT, LLM, TOOL, CHAIN).
            limit: Maximum number of groups to return per page.
            page: Page number (1-indexed).
            sort_by: Aggregate to sort by: total_calls, avg_duration_ms,
                p95_duration_ms, max_duration_ms, error_count or last_called_at.
            sort_order: "asc" or "desc".

        Returns:
            Tuple[List[Dict], int]: Tuple of (list of stats dicts, total count of groups).
                Each dict contains: name, span_type, total_calls, avg_duration_ms,
                p95_duration_ms, max_duration_ms, error_count, last_called_at (datetime).
        """
        raise NotImplementedError

    # --- Components (Optional) ---
    # These methods are optional. Override in subclasses to enable component persistence.
    def get_component(
        self,
        component_id: str,
        component_type: Optional[ComponentType] = None,
        user_id: Optional[str] = None,
        include_deleted: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Get a component by ID.

        Args:
            component_id: The component ID.
            component_type: Optional filter by type (agent|team|workflow).
            user_id: If set, only return the component if owned by this user, unowned (shared), or published.
            include_deleted: Also return an archived (soft-deleted) row. Archived
                ids are reserved, so an existence check must pass True.

        Returns:
            Component dictionary or None if not found.
        """
        raise NotImplementedError

    def upsert_component(
        self,
        component_id: str,
        component_type: Optional[ComponentType] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        current_version: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create or update a component.

        Args:
            component_id: Unique identifier.
            component_type: Type (agent|team|workflow). Required for create, optional for update.
            name: Display name.
            description: Optional description.
            current_version: Optional current version.
            metadata: Optional metadata dict.
            user_id: Owner to set when creating; scopes the update to this user when set.

        Returns:
            Created/updated component dictionary.

        Raises:
            ValueError: If creating and component_type is not provided.
            ComponentArchivedError: If the row is archived. Archived components
                are immutable and their ids reserved; restore explicitly first.
        """
        raise NotImplementedError

    def delete_component(
        self,
        component_id: str,
        hard_delete: bool = False,
        user_id: Optional[str] = None,
        expected_current_version: Optional[int] = None,
        require_no_dependents: bool = True,
        cascade_stats: Optional[Dict[str, int]] = None,
    ) -> bool:
        """Delete a component. Soft delete archives it; the id stays reserved.

        Args:
            component_id: The component ID.
            hard_delete: If True, permanently delete rows and links. Otherwise
                archive: stamp deleted_at, keep every version, reserve the id.
            user_id: If set, only delete the component if owned by this user.
            expected_current_version: Optional compare-and-set guard on the
                current published version; None skips the check, 0 expects
                the component to have no published version.
            require_no_dependents: Refuse when other components pin this one.
                An archive checks active (non-archived) parents; a hard delete
                checks every parent, because it would break even an archived
                parent's history.
            cascade_stats: Optional dict the delete fills in with what its
                cascade touched, currently "schedules_disabled". The count is
                only knowable inside the cascade - it counts the rows this
                delete flipped from enabled, and restore does not re-enable
                them - so a caller that reports it cannot recompute it from a
                later read.

        Returns:
            True if deleted, False if not found or already deleted.

        Raises:
            ComponentDependencyError: If dependents exist and
                require_no_dependents is True.
            ComponentVersionConflictError: If the guard does not match.
        """
        raise NotImplementedError

    def restore_component(
        self,
        component_id: str,
        user_id: Optional[str] = None,
    ) -> bool:
        """Restore an archived component: clear deleted_at, keep every version.

        The current_version pointer is untouched, so a published component
        comes back published. Schedules that were disabled when the component
        was archived stay disabled; re-enabling them is a separate decision.

        Args:
            component_id: The component ID.
            user_id: If set, only restore the component if owned by this user.

        Returns:
            True if restored, False if not found or not archived.
        """
        raise NotImplementedError

    def list_components(
        self,
        component_type: Optional[ComponentType] = None,
        include_deleted: bool = False,
        limit: int = 20,
        offset: int = 0,
        exclude_component_ids: Optional[Set[str]] = None,
        user_id: Optional[str] = None,
        name: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List components with pagination.

        Args:
            component_type: Filter by type (agent|team|workflow).
            include_deleted: Include soft-deleted components.
            limit: Maximum number of items to return.
            offset: Number of items to skip.
            exclude_component_ids: Component IDs to exclude from results.
            user_id: If set, only list components owned by this user, unowned (shared), or published.
            name: Exact-match filter on the component name; the returned total
                counts the filtered set.

        Returns:
            Tuple of (list of component dicts, total count).
        """
        raise NotImplementedError

    def create_component_with_config(
        self,
        component_id: str,
        component_type: ComponentType,
        name: Optional[str],
        config: Dict[str, Any],
        description: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        label: Optional[str] = None,
        stage: str = "draft",
        notes: Optional[str] = None,
        links: Optional[List[Dict[str, Any]]] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """Create a component with its initial config atomically.

        Args:
            component_id: Unique identifier.
            component_type: Type (agent|team|workflow).
            name: Display name.
            config: The config data.
            description: Optional description.
            metadata: Optional metadata dict.
            label: Optional config label.
            stage: "draft" or "published".
            notes: Optional notes.
            links: Optional list of links. Each must have child_version set.
            user_id: Owner to attribute the component to.

        Returns:
            Tuple of (component dict, config dict).

        Raises:
            ValueError: If component ID is already taken, invalid stage, or link missing child_version.
        """
        raise NotImplementedError

    # --- Component Configs (Optional) ---
    def get_config(
        self,
        component_id: str,
        version: Optional[int] = None,
        label: Optional[str] = None,
        include_deleted: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Get a config by component ID and version or label.

        Tombstoned versions (stage "_deleted") are invisible unless
        include_deleted is passed; the current/latest fallbacks skip them.

        Args:
            component_id: The component ID.
            version: Specific version number. If None, uses current, else the
                latest visible version.
            label: Config label to lookup. Ignored if version is provided.
            include_deleted: Also return a tombstoned version.

        Returns:
            Config dictionary or None if not found.
        """
        raise NotImplementedError

    def get_current_config(self, component_id: str) -> Optional[Dict[str, Any]]:
        """The current published config, or None when nothing is published.

        Unlike get_config(version=None) this never falls back to a draft, so
        it is the read dispatch surfaces build on.
        """
        raise NotImplementedError

    def get_latest_config(self, component_id: str) -> Optional[Dict[str, Any]]:
        """The latest visible (non-tombstoned) config version, draft or published."""
        raise NotImplementedError

    def get_latest_configs(self, component_ids: Set[str]) -> Dict[str, Optional[Dict[str, Any]]]:
        """Bulk get_latest_config: one result per requested id (None when absent).

        Default implementation loops; adapters may override with one query.
        """
        return {component_id: self.get_latest_config(component_id) for component_id in component_ids}

    def upsert_config(
        self,
        component_id: str,
        config: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None,
        label: Optional[str] = None,
        stage: Optional[str] = None,
        notes: Optional[str] = None,
        links: Optional[List[Dict[str, Any]]] = None,
        expected_latest_version: Optional[int] = None,
        expected_current_version: Optional[int] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create or update a config version for a component.

        Rules:
            - version=None appends a new version. Numbering is high-water over
              every row including tombstones, so numbers never recycle. Two
              concurrent appends race for one number; the loser gets
              ComponentVersionConflictError.
            - Draft configs can still be edited in place by explicit version
              (the AgentOS UI's contract); control planes that want immutable
              history append instead.
            - Published configs are immutable.
            - Publishing sets current_version and re-projects the config's
              name/description/metadata onto the component row atomically.
            - expected_latest_version is an optional compare-and-set guard
              against the latest visible version; a mismatch means someone
              else wrote since the caller read.

        Args:
            component_id: The component ID.
            config: The config data. Required for create, optional for update.
            version: If None, appends a new version. If provided, updates that version.
            label: Optional human-readable label.
            stage: "draft" or "published". Defaults to "draft" for new configs.
            notes: Optional notes.
            links: Optional list of links. Each link must have child_version set.
            expected_latest_version: Optional CAS guard; None skips the check.
            expected_current_version: Optional CAS guard on the live pointer a
                publish replaces; None skips the check, 0 expects no live
                version (a first publish has nothing to compare against).
            user_id: When set, the write applies only if this user owns the
                component. A foreign or shared (unowned) row answers the same
                ValueError a missing component answers, inside the write
                transaction, so the refusal cannot be split from the write.

        Returns:
            Created/updated config dictionary.

        Raises:
            ValueError: If component doesn't exist, version not found, label conflict,
                        or attempting to update a published config.
            ComponentVersionConflictError: If the guard does not match or a
                concurrent append won the version number.
            ComponentArchivedError: If the component is archived.
            ComponentCycleError: If the links would close a reference cycle.
        """
        raise NotImplementedError

    def delete_config(
        self,
        component_id: str,
        version: int,
        user_id: Optional[str] = None,
    ) -> bool:
        """Tombstone a specific config version. Its number is never reused.

        Only draft versions can be deleted, never the current version, never
        the last visible version, and never a version another component pins.

        Args:
            component_id: The component ID.
            version: The version to delete.
            user_id: When set, the delete applies only if this user owns the
                component. A foreign or shared (unowned) row answers the same
                False a missing version answers, inside the write transaction.

        Returns:
            True if deleted, False if not found (or already tombstoned).

        Raises:
            ComponentDraftRequiredError: If the version is published.
            ComponentArchivedError: If the component is archived; its history is
                frozen so restore brings every version back.
            ComponentLastConfigError: If it is the last visible version.
            ComponentDependencyError: If an active parent pins this version.
            ValueError: If it is the current version.
        """
        raise NotImplementedError

    def list_configs(
        self,
        component_id: str,
        include_config: bool = False,
        include_deleted: bool = False,
    ) -> List[Dict[str, Any]]:
        """List all config versions for a component.

        Args:
            component_id: The component ID.
            include_config: If True, include full config blob. Otherwise just metadata.
            include_deleted: Include tombstoned versions.

        Returns:
            List of config dictionaries, newest first.
            Returns empty list if component not found or deleted.
        """
        raise NotImplementedError

    def set_current_version(
        self,
        component_id: str,
        version: int,
        expected_current_version: Optional[int] = None,
        user_id: Optional[str] = None,
    ) -> bool:
        """Set a specific published version as current.

        Only published configs can be set as current. This is used for
        rollback scenarios where you want to switch to a previous
        published version.

        Args:
            component_id: The component ID.
            version: The version to set as current (must be published).
            expected_current_version: Optional compare-and-set guard on the
                pointer being replaced; None skips the check, 0 expects no
                live version (a first publish has nothing to compare against).
            user_id: When set, the pointer moves only if this user owns the
                component; the predicate rides the UPDATE itself. A foreign or
                shared (unowned) row answers the same False a missing
                component answers.

        Returns:
            True if successful, False if component or version not found.

        Raises:
            ValueError: If attempting to set a draft config as current.
            ComponentVersionConflictError: If the guard does not match.
        """
        raise NotImplementedError

    # --- Component Links (Optional) ---
    def get_links(
        self,
        component_id: str,
        version: int,
        link_kind: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get links for a config version.

        Args:
            component_id: The component ID.
            version: The config version.
            link_kind: Optional filter by link kind (member|step).

        Returns:
            List of link dictionaries, ordered by position.
        """
        raise NotImplementedError

    def get_dependents(
        self,
        component_id: str,
        version: Optional[int] = None,
        active_parents_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Find all components that reference this component.

        Args:
            component_id: The component ID to find dependents of.
            version: Optional specific version. If None, finds links to any version.
            active_parents_only: Only count links whose parent component is not
                archived and whose parent version is not tombstoned.

        Returns:
            List of link dictionaries showing what depends on this component.
        """
        raise NotImplementedError

    def load_component_graph(
        self,
        component_id: str,
        version: Optional[int] = None,
        label: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Load a component with its full resolved graph.

        Handles cycles by returning a stub with cycle_detected=True.

        Args:
            component_id: The component ID.
            version: Specific version or None for current.
            label: Optional label of the component.

        Returns:
            Dictionary with component, config, children, and resolved_versions.
            Returns None if component not found.
        """
        raise NotImplementedError

    # --- Learnings ---
    @abstractmethod
    def get_learning(
        self,
        learning_type: str,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Retrieve a learning record.

        Args:
            learning_type: Type of learning ('user_profile', 'session_context', etc.)
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID (for entity-specific learnings).
            entity_type: Filter by entity type ('person', 'company', etc.).

        Returns:
            Dict with 'content' key containing the learning data, or None.
        """
        raise NotImplementedError

    @abstractmethod
    def upsert_learning(
        self,
        id: str,
        learning_type: str,
        content: Dict[str, Any],
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Insert or update a learning record.

        Args:
            id: Unique identifier for the learning.
            learning_type: Type of learning ('user_profile', 'session_context', etc.)
            content: The learning content as a dict.
            user_id: Associated user ID.
            agent_id: Associated agent ID.
            team_id: Associated team ID.
            session_id: Associated session ID.
            namespace: Namespace for scoping ('user', 'global', or custom).
            entity_id: Associated entity ID (for entity-specific learnings).
            entity_type: Entity type ('person', 'company', etc.).
            metadata: Optional metadata.
        """
        raise NotImplementedError

    @abstractmethod
    def delete_learning(self, id: str) -> bool:
        """Delete a learning record.

        Args:
            id: The learning ID to delete.

        Returns:
            True if deleted, False otherwise.
        """
        raise NotImplementedError

    def update_learning(self, id: str, content: Dict[str, Any], metadata: Optional[Dict[str, Any]] = None) -> bool:
        """Update an existing learning record in place. Does NOT insert.

        Unlike ``upsert_learning`` this only touches an existing row (sets content/metadata/
        updated_at; never inserts and never changes created_at or identity fields). It exists
        so PATCH can be a true update: a row deleted out from under the caller simply isn't
        matched, instead of being silently re-created (which would also let a concurrent agent
        write get clobbered/destroyed).

        Args:
            id: The learning ID to update.
            content: Replacement content.
            metadata: Replacement metadata.

        Returns:
            True if a row was updated, False if no row with that id exists.
        """
        raise NotImplementedError

    def delete_user_learnings(self, user_id: str, learning_type: Optional[str] = None) -> int:
        """Delete every learning record owned by a user.

        Removes all rows where ``user_id`` matches. Records with no owner
        (``user_id IS NULL``) are not affected.

        Args:
            user_id: The user whose learnings should be deleted.
            learning_type: When provided, restrict deletion to this single learning type;
                otherwise all of the user's learnings are removed.

        Returns:
            The number of records deleted.
        """
        raise NotImplementedError

    @abstractmethod
    def get_learnings(
        self,
        learning_type: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Get multiple learning records.

        Args:
            learning_type: Filter by learning type.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID (for entity-specific learnings).
            entity_type: Filter by entity type ('person', 'company', etc.).
            limit: Maximum number of records to return.

        Returns:
            List of learning records.
        """
        raise NotImplementedError

    def search_learnings(
        self,
        query: str,
        learning_type: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Search learning records by text query, filtered server-side.

        The query is matched case-insensitively against the stored content, in
        both its space and underscore forms ("sarah chen" finds "sarah_chen").
        Results are ordered by updated_at descending.

        Backends without a server-side search implementation keep this default,
        which raises NotImplementedError - callers fall back to their
        client-side scan then. Implementations RAISE on database errors rather
        than returning an empty list: a dialect-wrong query must never present
        as an empty store.

        Args:
            query: Text to search for in the stored content.
            learning_type: Filter by learning type.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            workflow_id: Filter by workflow ID. Note: upsert_learning does not
                currently populate the workflow_id column, so this filter only
                matches rows written by an external writer that sets it.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID.
            entity_type: Filter by entity type.
            limit: Maximum number of records to return.

        Returns:
            List of matching learning records, most recently updated first.
        """
        raise NotImplementedError

    def get_learning_by_id(self, id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a single learning record by its primary key.

        Args:
            id: The learning ID.

        Returns:
            The learning record dict, or None if not found.
        """
        raise NotImplementedError

    def list_learnings(
        self,
        learning_type: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        include_global: bool = False,
        limit: int = 100,
        page: int = 1,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List learning records with pagination, returning the page and total count.

        Args:
            learning_type: Filter by learning type.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace.
            entity_id: Filter by entity ID.
            entity_type: Filter by entity type.
            include_global: When True and ``user_id`` is set, also include records where
                ``user_id IS NULL`` (global / non-user-scoped). Has no effect when
                ``user_id`` is None.
            limit: Page size.
            page: 1-indexed page number.
            sort_by: Field to sort by (defaults to ``updated_at``).
            sort_order: Sort order, ``'asc'`` or ``'desc'`` (defaults to ``desc``).

        Returns:
            Tuple of (records, total_count) where records is the requested page.
        """
        raise NotImplementedError

    def get_learnings_user_stats(
        self,
        learning_type: Optional[str] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        user_id: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List the users that own learning records, with per-user counts.

        Groups the learnings table by ``user_id`` (excluding records with no owner) so a
        client can present a list of users before drilling into a single user's profile
        and memories. Mirrors ``get_user_memory_stats``.

        Args:
            learning_type: Restrict the grouping to a single learning type (e.g.
                ``'user_profile'`` or ``'user_memory'``).
            limit: Page size.
            page: 1-indexed page number.
            user_id: Restrict the result to a single user.
            sort_by: Field to sort by -- ``user_id`` or ``last_learning_updated_at`` (the default).
            sort_order: Sort order, ``'asc'`` or ``'desc'`` (defaults to ``desc``).

        Returns:
            Tuple of (user_stats, total_count) where each entry has the shape
            ``{"user_id": str, "last_learning_updated_at": int}``.
        """
        raise NotImplementedError

    # --- Sources (Optional) ---

    def add_goal_routine(self, goal_id: str, schedule_id: str) -> Dict[str, Any]:
        """Atomically append a Routine id without overwriting Goal metadata."""
        raise NotImplementedError("Company goals not supported by the configured database")

    def create_finding(self, data: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], bool]:
        """Return the saved Finding and whether it is new, or (None, False) at the run limit."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    def get_findings(
        self,
        *,
        goal_id: Optional[str] = None,
        company_only: bool = False,
        routine_id: Optional[str] = None,
        acknowledged: Optional[bool] = None,
        pending_only: bool = False,
        limit: Optional[int] = 20,
        page: int = 1,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List visible Findings, newest first. Use company_only for Findings without a Goal."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    def get_finding(self, finding_id: str) -> Optional[Dict[str, Any]]:
        """Read a company-wide Finding or one on an active Goal."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    def acknowledge_finding(self, finding_id: str, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
        """Record the first acknowledgement and return the current Finding."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    def acknowledge_goal_findings(
        self, goal_id: Optional[str], user_id: Optional[str], *, finding_id: Optional[str] = None
    ) -> int:
        """Acknowledge one or all Findings in one scope. None selects only Findings without a Goal."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    def record_finding_delivery(self, finding_id: str, delivery: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Keep the first confirmed delivery independently of acknowledgement."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    def create_source(self, source_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        """Create a Source; reuse atomically returns an identical reference or refuses conflicting settings."""
        raise NotImplementedError("Company sources not supported by the configured database")

    def get_source(
        self, source_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Source. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company sources not supported by the configured database")

    def get_sources(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Sources and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company sources not supported by the configured database")

    def record_source_read(self, source: Dict[str, Any], read_at: int) -> None:
        """Optionally record a successful Source read without changing its edit time."""
        return None

    def edit_source(
        self, original: Dict[str, Any], reference: str, config: Optional[Dict[str, Any]], *, binding: bool = False
    ) -> Dict[str, Any]:
        """Edit a Source only while its original configuration still holds."""
        raise NotImplementedError("Company Sources are not supported by the configured database")

    def update_source(self, source_id: str, user_id: Optional[str] = None, **fields: Any) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Source within the owner scope."""
        raise NotImplementedError("Company sources not supported by the configured database")

    def delete_source(self, source_id: str, user_id: Optional[str] = None) -> bool:
        """Soft-delete an active Source within the owner scope."""
        raise NotImplementedError("Company sources not supported by the configured database")

    def restore_source(self, source_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a deleted Source within the owner scope; otherwise return None."""
        raise NotImplementedError("Company sources not supported by the configured database")

    # --- Goals (Optional) ---

    def get_company(self) -> Optional[Dict[str, Any]]:
        """Read the singleton company in this database scope."""
        raise NotImplementedError("Company details not supported by the configured database")

    def initialize_company(
        self, name: str = "Company", description: Optional[str] = None, *, update_existing: bool = True
    ) -> Dict[str, Any]:
        """Seed company details. Only refresh unedited rows when update_existing is set."""
        raise NotImplementedError("Company details not supported by the configured database")

    def update_company(self, expected_updated_at: int, **fields: Any) -> Optional[Dict[str, Any]]:
        """Compare-and-swap name/description; None means the record changed or is absent."""
        raise NotImplementedError("Company details not supported by the configured database")

    def sync_goal_declaration(
        self,
        seed: Dict[str, Any],
        declared_fields: set[str],
        sources: Optional[Dict[str, Any]] = None,
        *,
        routine_names: Optional[List[str]] = None,
    ) -> Tuple[Dict[str, Any], List[str], List[str]]:
        """Seed or reconcile a trusted Goal declaration atomically. Return the Goal, conflicting fields and Routine names eligible for initial adoption."""
        raise NotImplementedError("Goal deployment sync not supported by the configured database")

    def sync_routine_declarations(self, goal_id: str, routines: Dict[str, Any]) -> List[str]:
        """Reconcile the work and cadence of matched Routines in their schedule database."""
        if not routines:
            return []  # This adapter has no Routine baselines to release.
        raise NotImplementedError("Routine deployment sync not supported by the configured database")

    def create_goal(self, goal_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a Goal; goal_data carries its owner and timestamps."""
        raise NotImplementedError("Company goals not supported by the configured database")

    def get_goal(
        self, goal_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Goal. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company goals not supported by the configured database")

    def get_goals(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Goals and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company goals not supported by the configured database")

    def update_goal(
        self,
        goal_id: str,
        user_id: Optional[str] = None,
        expected_objective: Optional[str] = _UNSET_OBJECTIVE,
        **fields: Any,
    ) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Goal within the owner scope.

        expected_objective is the objective the caller read. With it the Goal is written only while it
        still holds that text, spacing aside, and the comparison and the write are one transaction.
        Returns None when the Goal is missing or archived. Raises ObjectiveChanged, which carries the
        objective the Goal holds now, when it holds another text.
        """
        raise NotImplementedError("Company goals not supported by the configured database")

    def get_goal_counts(self, goal_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Count visible children for a page in one grouped query, including zero statuses."""
        raise NotImplementedError("Company goal counts not supported by the configured database")

    def delete_goal(self, goal_id: str, user_id: Optional[str] = None, *, schedule_db: Any = None) -> bool:
        """Archive the Goal, Projects and Tasks, and its Routines in the configured schedule database."""
        raise NotImplementedError("Company goals not supported by the configured database")

    def restore_goal(self, goal_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a Goal and exactly the children archived by it within the owner scope."""
        raise NotImplementedError("Company goals not supported by the configured database")

    # --- Projects (Optional) ---

    def create_project(self, project_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        """Create a Project; project_data carries its owner and timestamps."""
        raise NotImplementedError("Company projects not supported by the configured database")

    def get_project(
        self, project_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Project. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company projects not supported by the configured database")

    def get_attention_candidates(
        self, *, projects: bool, tasks: bool, goal_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Read pending Company records and their parent status without initializing Company tables."""
        raise NotImplementedError("Company Attention is not supported by the configured database")

    def get_projects(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
        status: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        has_goal: Optional[bool] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Projects and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company projects not supported by the configured database")

    def update_project(
        self, project_id: str, user_id: Optional[str] = None, expected_status: Optional[str] = None, **fields: Any
    ) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Project within the owner scope."""
        raise NotImplementedError("Company projects not supported by the configured database")

    def get_project_counts(self, project_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Count visible children for a page in one grouped query, including zero statuses."""
        raise NotImplementedError("Company project counts not supported by the configured database")

    def delete_project(
        self, project_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None
    ) -> bool:
        """Archive a Project and its Tasks atomically; refuse active Tasks. Cutoff requires old terminal work."""
        raise NotImplementedError("Company projects not supported by the configured database")

    def restore_project(self, project_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a Project and exactly the Tasks archived by it within the owner scope."""
        raise NotImplementedError("Company projects not supported by the configured database")

    def transition_project(
        self,
        project_id: str,
        target: str,
        reason: str,
        user_id: Optional[str] = None,
        accepted_by: Optional[str] = None,
        expected_updated_at: Optional[int] = _UNSET_UPDATED_AT,
        auto_accept: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Transition a visible Project and record the caller and reason.

        Automatic completion requires expected_updated_at. Explicit None matches
        SQL NULL; omission leaves manual transitions without a timestamp guard.
        Timestamps are epoch seconds; the current non-terminal-Task gate still
        applies even when two writes share a timestamp.
        """
        raise NotImplementedError("Company projects not supported by the configured database")

    # --- Tasks (Optional) ---

    def create_task(
        self, task_data: Dict[str, Any], *, proposal_source: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Create a Task; task_data carries its owner and timestamps."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    def get_task(
        self, task_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Task. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    def get_tasks(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
        status: Optional[str] = None,
        project_id: Optional[str] = None,
        failed: Optional[bool] = None,
        session_id: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        has_goal: Optional[bool] = None,
        needs_input: Optional[bool] = None,
        routine_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Tasks and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    def update_task(
        self,
        task_id: str,
        user_id: Optional[str] = None,
        expected_status: Optional[str] = None,
        moved_by: Optional[str] = None,
        goal_id: Optional[str] = None,
        **fields: Any,
    ) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Task within the owner scope.

        moved_by is recorded on the Task's history when the update changes its Project. goal_id,
        given with a project_id, files a Task that has no Goal under that Goal in the Default Project.
        """
        raise NotImplementedError("Company tasks not supported by the configured database")

    def delete_task(self, task_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None) -> bool:
        """Soft-delete an active Task within the owner scope."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    def restore_task(self, task_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a deleted Task within the owner scope; otherwise return None."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    def change_task_context(
        self,
        task_id: str,
        add: Optional[List[Dict[str, Any]]] = None,
        remove: Optional[List[str]] = None,
        expected_status: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Remove context entries by id and add others, on a Task that is not Done or Cancelled.

        Returns None when the Task is missing or archived, or is not in expected_status when one is given.
        """
        raise NotImplementedError("Company tasks not supported by the configured database")

    def start_task_run(
        self,
        task_id: str,
        attempt: int,
        expected_transitions: List[Dict[str, Any]],
        user_id: Optional[str] = None,
        run_db_id: Optional[str] = None,
        session_user_id: Optional[str] = None,
        requested_from: Optional[Dict[str, Any]] = None,
        context_sent: Optional[List[Dict[str, Any]]] = None,
        automatic_dispatch: Optional[bool] = None,
    ) -> Optional[Dict[str, Any]]:
        """Reserve a Task attempt conditionally; user_id records the starting caller."""
        raise NotImplementedError("Company execution not supported by this database")

    def complete_task_run(
        self,
        task_id: str,
        job_id: str,
        result: Dict[str, Any],
        expected_transitions: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Save a completed run's result and move its still-current Task to review."""
        raise NotImplementedError("Company execution not supported by this database")

    def count_company_acceptances(
        self, routine_id: str, policy: str, exclude_task_id: str, user_id: Optional[str] = None
    ) -> int:
        """Count accepted Tasks and completed Projects, including archived records."""
        raise NotImplementedError("Company automatic acceptance not supported by this database")

    def transition_task(
        self,
        task_id: str,
        target: str,
        reason: str,
        user_id: Optional[str] = None,
        accepted_by: Optional[str] = None,
        executor_type: Optional[str] = None,
        executor_id: Optional[str] = None,
        expected_updated_at: Optional[int] = _UNSET_UPDATED_AT,
        auto_accept: Optional[Dict[str, Any]] = None,
        expected_status: Optional[str] = None,
        expected_job_id: Optional[str] = None,
        start_on_request: bool = False,
        expected_transitions: Optional[List[Dict[str, Any]]] = None,
        expected_revision: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Transition a visible Task and record the caller and reason.

        Automatic acceptance requires expected_updated_at. Explicit None matches
        SQL NULL; omission leaves manual transitions without a timestamp guard.
        Timestamps are epoch seconds, so same-second writes are indistinguishable.
        expected_status and expected_job_id name the stage and run the caller observed:
        the transition applies only while the Task still holds them. expected_transitions also guards its history.
        expected_revision guards the approved Task content even for edits within one second.
        start_on_request holds a Task accepted from Backlog until someone starts it.
        """
        raise NotImplementedError("Company tasks not supported by the configured database")

    # --- Schedules (Optional) ---
    # These methods are optional. Override in subclasses to enable scheduler persistence.
    # ``user_id`` scopes the user-facing reads, updates and deletes; ``claim_due_schedule`` and
    # ``release_schedule`` take none, since the poller has to fire schedules across all users.

    def get_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get a schedule by ID."""
        raise NotImplementedError

    def get_schedule_by_name(self, name: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get a schedule by name within one owner bucket.

        Names are unique per owner: ``user_id=None`` matches only unowned
        schedules, never another owner's schedule of the same name.
        """
        raise NotImplementedError

    def get_schedules(
        self,
        enabled: Optional[bool] = None,
        limit: int = 100,
        page: int = 1,
        user_id: Optional[str] = None,
        raise_on_error: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List schedules with optional filtering.

        Args:
            enabled: Optional filter on the enabled flag.
            limit: Page size.
            page: 1-indexed page number.
            raise_on_error: When True, re-raise DB failures and raise when the
                schedules table is unavailable (database error or table never
                created), instead of returning ([], 0).

        Returns:
            Tuple of (schedules, total_count)
        """
        raise NotImplementedError

    def create_schedule(self, schedule_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new schedule. ``schedule_data["user_id"]`` carries the owner."""
        raise NotImplementedError

    def update_schedule(
        self,
        schedule_id: str,
        user_id: Optional[str] = None,
        *,
        preserve_updated_at: bool = False,
        expected_routine: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> Optional[Dict[str, Any]]:
        """Update a schedule by ID.

        ``preserve_updated_at`` leaves ``updated_at`` as stored; the executor sets it when it disables a
        Company routine, so only a user edit moves that timestamp. An adapter that does not name the
        parameter still disables the row, and the executor logs that the timestamp will advance.
        When supplied, ``expected_routine`` compares the inspected Routine fields in the same
        write. A concurrent change returns None without updating the row.
        """
        raise NotImplementedError

    def delete_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> bool:
        """Delete a schedule and its associated runs."""
        raise NotImplementedError

    def disable_schedules_for_target(
        self,
        target_type: str,
        target_id: str,
        reason: Optional[str] = None,
    ) -> int:
        """Disable every enabled schedule aimed at one component.

        Matches provenance-tagged rows and generic rows whose endpoint is the
        component's run endpoint, across owners (archiving the target is a
        system action). ``reason`` lands in disabled_reason; enable clears it.
        Company-managed schedules keep their ``updated_at``: an archive is not a user edit.

        Returns:
            The number of schedules disabled.
        """
        raise NotImplementedError

    def stamp_schedule_provenance(self, schedule_id: str, **provenance: Any) -> bool:
        """Write control-plane provenance columns (managed_by, target_*,
        created_by_*/updated_by_*) that the generic update_schedule refuses.

        Returns:
            True when the schedule row was updated.
        """
        raise NotImplementedError

    def claim_due_schedule(
        self,
        worker_id: str,
        lock_grace_seconds: int = 300,
        *,
        exclude_managed_by: Optional[str] = None,
        exclude_schedule_id: Optional[str] = None,
        allowed_endpoints_by_owner: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Atomically claim due work, respecting excluded owners, IDs and endpoint allowlists for specified owners."""
        raise NotImplementedError

    def release_schedule(
        self,
        schedule_id: str,
        next_run_at: Optional[int] = None,
        *,
        worker_id: Optional[str] = None,
        locked_at: Optional[int] = None,
        preserve_updated_at: bool = False,
    ) -> bool:
        """Release a schedule, optionally matching its worker and individual claim timestamp.

        ``preserve_updated_at`` leaves ``updated_at`` as stored, so releasing a routine the user edited
        mid-run does not read as a newer edit.
        """
        raise NotImplementedError

    # --- Schedule Runs (Optional) ---

    def delete_schedule_runs(self, schedule_id: str, *, before: int) -> int:
        """Delete completed history older than the cutoff for one schedule."""
        raise NotImplementedError

    def create_schedule_run(self, run_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a schedule run record. ``run_data["user_id"]`` is denormalised from the parent schedule."""
        raise NotImplementedError

    def update_schedule_run(self, schedule_run_id: str, **kwargs: Any) -> Optional[Dict[str, Any]]:
        """Update a schedule run record."""
        raise NotImplementedError

    def get_schedule_run(self, run_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get a schedule run by ID."""
        raise NotImplementedError

    def get_latest_schedule_runs(self, schedule_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Return the latest run for each requested schedule in one query."""
        raise NotImplementedError

    def get_schedule_runs(
        self,
        schedule_id: str,
        limit: int = 20,
        page: int = 1,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List runs for a schedule.

        Returns:
            Tuple of (runs, total_count)
        """
        raise NotImplementedError

    # --- Tool Results (Optional) ---
    # Optional: the index table for result offloading (agno_tool_results).
    # Implemented by PostgreSQL and SQLite; on any other backend the agent
    # runs with offloading off.

    def upsert_tool_result(self, row: Dict[str, Any]) -> None:
        """Insert or replace one tool-result index row."""
        raise NotImplementedError

    def get_tool_result(self, result_id: str) -> Optional[Dict[str, Any]]:
        """Get one tool-result index row by id."""
        raise NotImplementedError

    def get_tool_results_for_session(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """The session's tool-result rows, newest first."""
        raise NotImplementedError

    def delete_tool_results(self, result_ids: List[str]) -> int:
        """Delete index rows by id. Returns the number deleted."""
        raise NotImplementedError

    def get_expired_tool_results(self, now: int) -> List[Dict[str, Any]]:
        """Rows whose expires_at has passed."""
        raise NotImplementedError

    # --- Compactions (Optional) ---
    # Optional: the record table for conversation compaction (agno_compactions).
    # A record is an immutable fact - one fold, produced by one run - so rows are
    # written once and never updated. The fold in force for a run is a query over
    # them, not a stored value, which is what keeps concurrent writers from
    # clobbering one another.
    #
    # ``archived_messages`` carries the folded transcript verbatim. A backend that
    # cannot store a large text column may leave it null: the summary still stands,
    # and only recoverability is lost.

    def upsert_compaction(self, row: Dict[str, Any]) -> None:
        """Insert one compaction record."""
        raise NotImplementedError

    def get_compaction(self, compaction_id: str) -> Optional[Dict[str, Any]]:
        """Get one compaction record by id."""
        raise NotImplementedError

    def get_compactions_for_session(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """The session's compaction records, newest first."""
        raise NotImplementedError

    def delete_compactions_for_session(self, session_id: str) -> int:
        """Delete a session's records. Returns the number deleted."""
        raise NotImplementedError

    def search_compactions(
        self, session_id: str, query: Union[str, Sequence[str]], limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Records in this session whose archived transcript contains ``query`` - or, given several
        terms, any one of them - newest first."""
        raise NotImplementedError

    # --- Approvals (Optional) ---
    # These methods are optional. Override in subclasses to enable approval persistence.

    def create_approval(self, approval_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Create an approval record."""
        raise NotImplementedError

    def get_approval(self, approval_id: str) -> Optional[Dict[str, Any]]:
        """Get an approval by ID."""
        raise NotImplementedError

    def get_approvals(
        self,
        status: Optional[str] = None,
        source_type: Optional[str] = None,
        approval_type: Optional[str] = None,
        pause_type: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        user_id: Optional[str] = None,
        schedule_id: Optional[str] = None,
        run_id: Optional[str] = None,
        limit: int = 100,
        page: int = 1,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List approvals with optional filtering. Returns (items, total_count)."""
        raise NotImplementedError

    def update_approval(
        self, approval_id: str, expected_status: Optional[str] = None, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        """Update an approval. If expected_status is set, only updates if current status matches (atomic guard)."""
        raise NotImplementedError

    def delete_approval(self, approval_id: str) -> bool:
        """Delete an approval by ID."""
        raise NotImplementedError

    def get_pending_approval_count(self, user_id: Optional[str] = None) -> int:
        """Get count of pending approvals."""
        raise NotImplementedError

    def update_approval_run_status(self, run_id: str, run_status: RunStatus) -> int:
        """Update run_status on all approvals for a given run_id.

        Args:
            run_id: The run ID to match.
            run_status: The new run status.

        Returns:
            Number of approvals updated.
        """
        raise NotImplementedError

    # --- Auth Tokens (Optional) ---

    def get_auth_token(self, provider: str, user_id: Optional[str], service: str) -> Optional[Dict[str, Any]]:
        """Get stored OAuth token for a provider/user/service combination."""
        raise NotImplementedError

    def upsert_auth_token(self, token: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Store or update OAuth token. Token dict must include provider, user_id, service, token_data."""
        raise NotImplementedError

    def delete_auth_token(self, provider: str, user_id: Optional[str], service: str) -> bool:
        """Delete stored OAuth token for a provider/user/service combination. Returns True if deleted."""
        raise NotImplementedError

    # --- Built-in MCP OAuth server store (Optional) ---
    # Backs AgentOSBuiltinAuth (agno.os.mcp_auth_builtin): the OAuth 2.1 authorization
    # server the AgentOS MCP endpoint runs when a deployer opts in. Implemented by the sync
    # SQLAlchemy backends (PostgresDb / SqliteDb); every other backend inherits these
    # NotImplementedError stubs, and AgentOSBuiltinAuth rejects a db that lacks them at
    # construction. The provider SHA-256-hashes codes/refresh tokens and JSON-serializes
    # payloads before calling these, so only opaque strings reach the store.

    def get_mcp_oauth_client(self, client_id: str) -> Optional[str]:
        """The stored client_metadata JSON for a DCR client, or None."""
        raise NotImplementedError

    def create_mcp_oauth_client(
        self, *, client_id: str, client_metadata: str, now: int, unconsumed_ttl: int, max_clients: int
    ) -> bool:
        """Register a public client. Returns False when the unconsumed-registration cap is
        reached (nothing inserted), True after insert."""
        raise NotImplementedError

    def mark_mcp_oauth_client_consumed(self, client_id: str, now: int) -> None:
        """Stamp consumed_at so the client is exempt from the unconsumed-registration cap."""
        raise NotImplementedError

    def store_mcp_oauth_transaction(
        self, *, txn_id: str, client_id: str, params: str, expires_at: int, now: int, max_pending: int
    ) -> None:
        """Insert a pending authorization, sweeping expired rows and evicting the oldest to keep the table bounded."""
        raise NotImplementedError

    def get_mcp_oauth_transaction(self, txn_id: str) -> Optional[tuple]:
        """The (params, expires_at) for a pending authorization, or None."""
        raise NotImplementedError

    def consume_mcp_oauth_transaction(self, txn_id: str, now: int) -> Optional[tuple]:
        """Atomically claim a live transaction: returns (params, expires_at) on exactly one replica, else None."""
        raise NotImplementedError

    def store_mcp_oauth_code(self, *, code_hash: str, payload: str, expires_at: int, now: int) -> None:
        """Insert a hashed authorization code, sweeping expired rows first."""
        raise NotImplementedError

    def get_mcp_oauth_code(self, code_hash: str) -> Optional[tuple]:
        """The (payload, expires_at) for a hashed authorization code, or None."""
        raise NotImplementedError

    def delete_mcp_oauth_code(self, code_hash: str) -> bool:
        """Delete a hashed code atomically. Returns True iff exactly one row was removed (single-use guarantee)."""
        raise NotImplementedError

    def store_mcp_oauth_refresh(
        self, *, token_hash: str, client_id: str, scopes: str, expires_at: int, now: int, family_id: str
    ) -> None:
        """Insert a hashed refresh token (tagged with its rotation family), sweeping expired rows first."""
        raise NotImplementedError

    def get_mcp_oauth_refresh(self, token_hash: str) -> Optional[tuple]:
        """The (client_id, scopes, expires_at) for a hashed refresh token, or None."""
        raise NotImplementedError

    def delete_mcp_oauth_refresh(self, token_hash: str) -> bool:
        """Delete a hashed refresh token atomically. Returns True iff exactly one row was removed (rotation-on-use)."""
        raise NotImplementedError

    def delete_mcp_oauth_refresh_family(self, family_id: str) -> int:
        """Delete every refresh token in a rotation family (reuse-detection revocation). Returns the count removed."""
        raise NotImplementedError

    def get_mcp_oauth_keys(self) -> List[tuple]:
        """All (kid, secret) signing keys, newest first."""
        raise NotImplementedError

    def insert_mcp_oauth_key(self, *, kid: str, secret: str, created_at: int) -> bool:
        """Insert a signing key. Returns False on a uniqueness conflict (lost the cold-start race), True on success."""
        raise NotImplementedError

    # --- Authorization (Optional) ---
    # Backs the pluggable authorization tier (agno.os.authz): the policy and assignment
    # tables the native engine decides from, role metadata, the credential-less user
    # directory carrying the disabled-user kill switch, and the two audit trails.
    # Implemented by the sync SQLAlchemy backends (PostgresDb / SqliteDb); every other
    # backend inherits these NotImplementedError stubs, so a db that cannot persist
    # authorization says so at construction instead of being duck-typed for an engine.
    #
    # Decisions are read fresh -- there is no cache below this line -- because a
    # revocation on one replica must be enforced everywhere on the next request.

    # policy: what a role may do
    def get_authz_policies(self, roles: List[str]) -> List[Tuple[str, str, str, str]]:
        """All (role, resource, action, effect) rows whose role is in ``roles``."""
        raise NotImplementedError

    def get_authz_policies_for_resources(self, resources: List[str]) -> List[Tuple[str, str, str, str]]:
        """All (role, resource, action, effect) rows on ``resources``, whichever role holds them."""
        raise NotImplementedError("Authorization is not supported by the configured database")

    def get_authz_role_policies(self, role: str) -> List[Tuple[str, str, str]]:
        """One role's (resource, action, effect) rows."""
        raise NotImplementedError

    def set_authz_role_policies(self, role: str, rows: List[Tuple[str, str, str]]) -> None:
        """Replace a role's policy rows with ``rows`` ((resource, action, effect)), atomically."""
        raise NotImplementedError

    def upsert_authz_policy(self, *, role: str, resource: str, action: str, effect: str) -> None:
        """Add or flip the effect of one (role, resource, action) grant."""
        raise NotImplementedError

    def delete_authz_policy(self, *, role: str, resource: Optional[str] = None, action: Optional[str] = None) -> None:
        """Delete policy rows for a role, optionally narrowed to a resource and action."""
        raise NotImplementedError

    # grouping: who holds which role (and role-to-role inheritance)
    def get_authz_direct_roles(self, subject: str) -> List[str]:
        """Roles directly assigned to ``subject``."""
        raise NotImplementedError

    def get_authz_direct_roles_many(self, subjects: List[str]) -> Dict[str, List[str]]:
        """Roles directly assigned to each of ``subjects`` (empty list when none), as
        one bulk read instead of one query per subject."""
        raise NotImplementedError

    def list_authz_role_subjects(self, role: str) -> List[str]:
        """Names directly assigned ``role`` (subjects, plus roles when nesting)."""
        raise NotImplementedError

    def authz_name_is_role(self, name: str) -> bool:
        """True if ``name`` is used as a ROLE: it carries policy, or something is assigned
        to it. Used by the collision guard, so it runs on every subject decision."""
        raise NotImplementedError

    def assign_authz_role(self, subject: str, role: str) -> None:
        """Add an assignment (idempotent)."""
        raise NotImplementedError

    def unassign_authz_role(self, subject: str, role: str) -> None:
        """Remove an assignment (idempotent)."""
        raise NotImplementedError

    def replace_authz_subject_roles(self, subject: str, role: str) -> None:
        """Atomically make ``role`` the subject's only role.

        One transaction, so there is no instant where the subject holds nothing and no
        interleaving in which two concurrent assigns each clear only what they saw and
        leave the subject holding both.
        """
        raise NotImplementedError

    def list_authz_roles(self) -> List[str]:
        """Every role name known to policy or assignments."""
        raise NotImplementedError

    def delete_authz_role(self, role: str) -> None:
        """Drop a role's policy, its assignments, and its metadata."""
        raise NotImplementedError

    # role metadata: what an admin UI renders
    def get_authz_role_meta(self, slug: str) -> Optional[Dict[str, Any]]:
        """A role's metadata row, or None."""
        raise NotImplementedError

    def list_authz_role_meta(self) -> List[Dict[str, Any]]:
        """Every role metadata row."""
        raise NotImplementedError

    def upsert_authz_role_meta(self, slug: str, values: Dict[str, Any]) -> None:
        """Create or update a role's metadata."""
        raise NotImplementedError

    def delete_authz_role_meta(self, slug: str) -> None:
        """Delete a role's metadata row."""
        raise NotImplementedError

    # user directory: identity is asserted by the JWT; no credentials are stored here
    def get_authz_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        """A directory row, or None."""
        raise NotImplementedError

    def list_authz_users(
        self,
        limit: int = 1000,
        offset: int = 0,
        include_disabled: bool = True,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        order: str = "desc",
    ) -> List[Dict[str, Any]]:
        """A page of directory rows. ``search`` matches id/email/name case-insensitively;
        NULLs in the sort column sort last in either direction."""
        raise NotImplementedError

    def count_authz_users(self, include_disabled: bool = True, search: Optional[str] = None) -> int:
        """How many directory rows match, for pagination alongside list_authz_users."""
        raise NotImplementedError

    def count_authz_users_by_status(self) -> Dict[str, int]:
        """``{"total": n, "disabled": n}`` read in one statement."""
        raise NotImplementedError

    def list_authz_user_ids(self, include_disabled: bool = True) -> List[str]:
        """Every directory id, for bulk lookups keyed on the id."""
        raise NotImplementedError

    def count_authz_users_by_day(
        self, starting_at: Optional[int] = None, ending_before: Optional[int] = None
    ) -> List[Dict[str, int]]:
        """Users created per UTC day as ``{"date": <day start epoch>, "count": n}`` rows,
        oldest first, bounded by ``created_at`` in ``[starting_at, ending_before)``."""
        raise NotImplementedError

    def upsert_authz_user(self, user_id: str, values: Dict[str, Any]) -> None:
        """Create or update a directory row's profile fields. Never overwrites
        ``disabled`` on an existing row -- that is the revocation tombstone, changed only
        via :meth:`set_authz_user_disabled` (so a profile edit cannot revert a revocation)."""
        raise NotImplementedError

    def set_authz_user_disabled(self, user_id: str, disabled: bool) -> None:
        """Atomically set/clear the revocation tombstone (single-column write, no
        read-modify-write, so it can't be lost to a concurrent profile edit/provision)."""
        raise NotImplementedError

    def delete_authz_user(self, user_id: str) -> None:
        """Remove a directory row."""
        raise NotImplementedError

    def is_authz_user_disabled(self, user_id: str) -> bool:
        """The kill switch, read on every request for a known subject."""
        raise NotImplementedError

    # audit: the change trail and the access trail
    def record_authz_audit_event(self, values: Dict[str, Any]) -> None:
        """Append a change-trail event (who changed what)."""
        raise NotImplementedError

    def record_authz_decision(self, values: Dict[str, Any]) -> None:
        """Append an access-trail event (one allow/deny decision)."""
        raise NotImplementedError

    def read_authz_audit_events(
        self,
        limit: int = 100,
        offset: int = 0,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        order: str = "desc",
        decisions: bool = False,
    ) -> List[Dict[str, Any]]:
        """A page of audit events; ``decisions`` selects the access trail over the change trail."""
        raise NotImplementedError

    def count_authz_audit_events(self, search: Optional[str] = None, decisions: bool = False) -> int:
        """How many audit events match, for pagination."""
        raise NotImplementedError

    # --- Service Accounts (Optional) ---
    # These methods are optional. Override in subclasses to enable service account persistence.

    def create_service_account(self, account_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a service account. Raises on failure (including duplicate active name)."""
        raise NotImplementedError

    def get_service_account(self, service_account_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get a service account by ID. When ``user_id`` is set, only returns the account if it is
        owned by that user or is workspace-level (no owner)."""
        raise NotImplementedError

    def get_service_account_by_token_hash(self, token_hash: str) -> Optional[Dict[str, Any]]:
        """Get a service account by its token hash."""
        raise NotImplementedError

    def get_service_account_by_name(self, name: str, include_revoked: bool = False) -> Optional[Dict[str, Any]]:
        """Get a service account by name. By default only considers active (non-revoked) accounts."""
        raise NotImplementedError

    def get_service_accounts(
        self,
        include_revoked: bool = True,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List service accounts.

        Returns:
            Tuple of (service_accounts, total_count)
        """
        raise NotImplementedError

    def update_service_account(
        self, service_account_id: str, return_record: bool = True, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        """Update a service account by ID (e.g. set revoked_at or last_used_at).

        Only SERVICE_ACCOUNT_MUTABLE_COLUMNS may be updated; any other column, an
        empty update, or resetting revoked_at to None raises ValueError.

        With return_record=False the post-update re-fetch is skipped and None is
        returned on success too — for callers that discard the row (last_used touches).
        """
        raise NotImplementedError

    def delete_service_account(self, service_account_id: str) -> bool:
        """Hard-delete a service account by ID. Returns True if deleted."""
        raise NotImplementedError

    # Optional transcript storage for external agents.

    def append_transcript_entries(
        self,
        framework: str,
        project_key: str,
        session_id: str,
        entries: List[Dict[str, Any]],
        agno_session_id: str,
        subpath: Optional[str] = None,
    ) -> None:
        """Append opaque transcript entries in order, ignoring entry UUIDs already in the transcript."""
        raise NotImplementedError

    def get_transcript_entries(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Read transcript entries in append order."""
        raise NotImplementedError

    def list_transcript_sessions(self, framework: str, project_key: str) -> List[Dict[str, Any]]:
        """List main transcripts with session_id and mtime in epoch milliseconds."""
        raise NotImplementedError

    def list_transcript_subpaths(self, framework: str, project_key: str, session_id: str) -> List[str]:
        """List subagent transcript paths for a session."""
        raise NotImplementedError

    def delete_transcript(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> None:
        """Delete one subpath, or the main transcript and all subpaths."""
        raise NotImplementedError


class AsyncBaseDb(ABC):
    """Base abstract class for all our async database implementations."""

    def __init__(
        self,
        id: Optional[str] = None,
        session_table: Optional[str] = None,
        runs_table: Optional[str] = None,
        memory_table: Optional[str] = None,
        metrics_table: Optional[str] = None,
        component_metrics_table: Optional[str] = None,
        aggregate_metrics_table: Optional[str] = None,
        metrics_refreshes_table: Optional[str] = None,
        eval_table: Optional[str] = None,
        knowledge_table: Optional[str] = None,
        traces_table: Optional[str] = None,
        spans_table: Optional[str] = None,
        versions_table: Optional[str] = None,
        components_table: Optional[str] = None,
        learnings_table: Optional[str] = None,
        schedules_table: Optional[str] = None,
        goals_table: Optional[str] = None,
        sources_table: Optional[str] = None,
        projects_table: Optional[str] = None,
        tasks_table: Optional[str] = None,
        schedule_runs_table: Optional[str] = None,
        job_table: Optional[str] = None,
        approvals_table: Optional[str] = None,
        auth_tokens_table: Optional[str] = None,
        service_accounts_table: Optional[str] = None,
    ):
        self.id = id or str(uuid4())
        self.session_table_name = session_table or "agno_sessions"
        # The runs table foreign-keys to THIS db's session table. If the caller
        # customized session_table but not runs_table, defaulting to the shared
        # "agno_runs" would FK-lock it to whichever db created the table first,
        # silently dropping every other db's runs (the run insert violates the
        # FK and is swallowed). Derive a session-table-scoped runs name so each
        # session table owns a correctly foreign-keyed runs table by default.
        if runs_table:
            self.runs_table_name = runs_table
        elif session_table and session_table != "agno_sessions":
            self.runs_table_name = f"{session_table}_runs"
        else:
            self.runs_table_name = "agno_runs"
        self.memory_table_name = memory_table or "agno_memories"
        self.metrics_table_name = metrics_table or "agno_metrics"
        # Named after a custom session table, so two databases sharing one schema never rebuild each other's metrics.
        # On PostgreSQL a name over 63 bytes keeps its suffix and is shortened with a digest, so no two tables share it
        from agno.db.utils import bound_index_name

        if component_metrics_table:
            self.component_metrics_table_name = component_metrics_table
        elif session_table and session_table != "agno_sessions":
            self.component_metrics_table_name = bound_index_name(
                type(self).__name__, session_table, "_component_metrics"
            )
        else:
            self.component_metrics_table_name = "agno_component_metrics"
        if aggregate_metrics_table:
            self.aggregate_metrics_table_name = aggregate_metrics_table
        elif session_table and session_table != "agno_sessions":
            self.aggregate_metrics_table_name = bound_index_name(
                type(self).__name__, session_table, "_aggregate_metrics"
            )
        else:
            self.aggregate_metrics_table_name = "agno_aggregate_metrics"
        if metrics_refreshes_table:
            self.metrics_refreshes_table_name = metrics_refreshes_table
        elif session_table and session_table != "agno_sessions":
            self.metrics_refreshes_table_name = bound_index_name(
                type(self).__name__, session_table, "_metrics_refreshes"
            )
        else:
            self.metrics_refreshes_table_name = "agno_metrics_refreshes"
        self.eval_table_name = eval_table or "agno_eval_runs"
        self.eval_suites_table_name = (
            bound_index_name(type(self).__name__, self.eval_table_name, "_suites")
            if self.eval_table_name != "agno_eval_runs"
            else "agno_eval_suites"
        )
        self.knowledge_table_name = knowledge_table or "agno_knowledge"
        self.trace_table_name = traces_table or "agno_traces"
        self.span_table_name = spans_table or "agno_spans"
        self.versions_table_name = versions_table or "agno_schema_versions"
        # Async adapters cannot read or write components yet, but may still migrate a table a sync adapter created.
        self.components_table_name = components_table or "agno_components"
        self.learnings_table_name = learnings_table or "agno_learnings"
        self.schedules_table_name = schedules_table or "agno_schedules"
        self.goals_table_name = goals_table or "agno_company_goals"
        self.company_table_name = self.goals_table_name + "_details"
        self.goal_declarations_table_name = bound_index_name(
            type(self).__name__, self.goals_table_name, "_declarations"
        )
        self.findings_table_name = bound_index_name(type(self).__name__, self.goals_table_name, "_findings")
        self.sources_table_name = sources_table or "agno_company_sources"
        self.projects_table_name = projects_table or "agno_company_projects"
        self.tasks_table_name = tasks_table or "agno_company_tasks"
        self.schedule_runs_table_name = schedule_runs_table or "agno_schedule_runs"
        self.job_table_name = job_table or "agno_jobs"
        self.tool_results_table_name = "agno_tool_results"
        self.compactions_table_name = "agno_compactions"
        self.transcripts_table_name = "agno_transcripts"
        self.approvals_table_name = approvals_table or "agno_approvals"
        self.auth_tokens_table_name = auth_tokens_table or "agno_auth_tokens"
        self.service_accounts_table_name = service_accounts_table or "agno_service_accounts"
        # Authorization tables. Renameable like any other agno table; implemented by the
        # async SQLAlchemy backends (AsyncPostgresDb, AsyncSqliteDb) the same way the sync
        # backends implement them, so authz works under an async db too.
        self.authz_policy_table_name = "agno_authz_policy"
        self.authz_grouping_table_name = "agno_authz_grouping"
        self.authz_roles_table_name = "agno_authz_roles"
        self.authz_users_table_name = "agno_authz_users"
        self.authz_audit_table_name = "agno_authz_audit"
        self.authz_decisions_table_name = "agno_authz_decisions"

        # Async adapters cannot create component config/link tables yet, but
        # the FK dependency map needs their configured names.
        self.component_configs_table_name = "agno_component_configs"
        self.component_links_table_name = "agno_component_links"

        # See BaseDb._table_cache: same contract for async adapters.
        self._table_cache = TableResolutionCache()
        # See BaseDb._resolve_lock: task-reentrant, because resolving a table
        # may resolve FK parents and stamp the versions table.
        self._resolve_lock_async = _ReentrantAsyncLock()

    def to_dict(self) -> Dict[str, Any]:
        """Serialize common async database configuration and table overrides."""
        config = {
            "id": self.id,
            "session_table": self.session_table_name,
            "runs_table": self.runs_table_name,
            "memory_table": self.memory_table_name,
            "component_metrics_table": self.component_metrics_table_name,
            "aggregate_metrics_table": self.aggregate_metrics_table_name,
            "metrics_refreshes_table": self.metrics_refreshes_table_name,
            "eval_table": self.eval_table_name,
            "knowledge_table": self.knowledge_table_name,
            "traces_table": self.trace_table_name,
            "spans_table": self.span_table_name,
            "versions_table": self.versions_table_name,
            "components_table": self.components_table_name,
            "learnings_table": self.learnings_table_name,
            "schedules_table": self.schedules_table_name,
            "goals_table": self.goals_table_name,
            "sources_table": self.sources_table_name,
            "projects_table": self.projects_table_name,
            "tasks_table": self.tasks_table_name,
            "schedule_runs_table": self.schedule_runs_table_name,
            "job_table": self.job_table_name,
            "approvals_table": self.approvals_table_name,
            "auth_tokens_table": self.auth_tokens_table_name,
            "service_accounts_table": self.service_accounts_table_name,
        }
        # The deprecated metrics_table is kept only when it was renamed, so loading a database that never set it does
        # not warn
        if self.metrics_table_name != "agno_metrics":
            config["metrics_table"] = self.metrics_table_name
        return config

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AsyncBaseDb":
        """Reconstruct common fields; adapters extend connection configuration."""
        from agno.db.utils import goals_table_from_dict

        return cls(
            id=data.get("id"),
            session_table=data.get("session_table"),
            runs_table=data.get("runs_table"),
            memory_table=data.get("memory_table"),
            metrics_table=data.get("metrics_table"),
            component_metrics_table=data.get("component_metrics_table"),
            aggregate_metrics_table=data.get("aggregate_metrics_table"),
            metrics_refreshes_table=data.get("metrics_refreshes_table"),
            eval_table=data.get("eval_table"),
            knowledge_table=data.get("knowledge_table"),
            traces_table=data.get("traces_table"),
            spans_table=data.get("spans_table"),
            versions_table=data.get("versions_table"),
            components_table=data.get("components_table"),
            learnings_table=data.get("learnings_table"),
            schedules_table=data.get("schedules_table"),
            goals_table=goals_table_from_dict(data),
            sources_table=data.get("sources_table"),
            projects_table=data.get("projects_table"),
            tasks_table=data.get("tasks_table"),
            schedule_runs_table=data.get("schedule_runs_table"),
            job_table=data.get("job_table"),
            approvals_table=data.get("approvals_table"),
            auth_tokens_table=data.get("auth_tokens_table"),
            service_accounts_table=data.get("service_accounts_table"),
        )

    async def _table_if_created(self, table_type: str, recheck_after: float = 60.0) -> Optional[Any]:
        """Async twin of ``BaseDb._table_if_created``; same contract."""
        cached = self._table_cache.get(table_type, getattr(self, table_type + "_table_name"))
        if cached is not None:
            return cached
        missing = self.__dict__.setdefault("_missing_table_rechecks", {})
        if time.monotonic() < missing.get(table_type, 0.0):
            return None
        table = await self._get_table(table_type=table_type)  # type: ignore[attr-defined]
        if table is None:
            missing[table_type] = time.monotonic() + recheck_after
        return table

    async def _get_or_create_table(
        self, table_name: str, table_type: str, create_table_if_not_found: Optional[bool] = False
    ) -> Optional[Any]:
        """Async twin of ``BaseDb._get_or_create_table``; same contract.

        The resolution lock is task-reentrant; code already holding it may
        call ``_resolve_table`` directly.
        """
        cached = self._table_cache.get(table_type, table_name)
        if cached is not None:
            return cached
        from agno.db.utils import company_migration_required_error, legacy_company_table

        legacy_table = legacy_company_table(self, table_type)
        creates_company_table = False
        if legacy_table is not None and await self.table_exists(legacy_table):
            from agno.db.migrations.versions.v3_3_0 import acompany_table_pending

            if await acompany_table_pending(self, table_type):
                raise company_migration_required_error(legacy_table, table_name)
        elif legacy_table is not None and create_table_if_not_found:
            creates_company_table = not await self.table_exists(table_name)
        if not create_table_if_not_found and not await self.table_exists(table_name):
            log_debug(f"Table '{table_name}' does not exist", log_level=2)
            return None
        async with self._resolve_lock_async:
            cached = self._table_cache.get(table_type, table_name)
            if cached is not None:
                return cached
            table = await self._resolve_table(
                table_name=table_name, table_type=table_type, create_table_if_not_found=create_table_if_not_found
            )
        if creates_company_table:
            from agno.db.migrations.versions.v3_3_0 import arecord_company_table

            await arecord_company_table(self, table_type)
        return table

    async def _resolve_table(
        self, table_name: str, table_type: str, create_table_if_not_found: Optional[bool] = False
    ) -> Optional[Any]:
        """Adapter-specific resolution (existence check, validation, reflect or create)."""
        raise NotImplementedError

    def _get_cached_table(self, table_type: str, table_name: str) -> Optional[Any]:
        return self._table_cache.get(table_type, table_name)

    def _store_resolved_table(self, table_type: str, table_name: str, table: Any) -> None:
        self._table_cache.store(table_type, table_name, table, getattr(self, "metadata", None))

    def _invalidate_table_cache(self, table_name: str) -> None:
        self._table_cache.invalidate(table_name, getattr(self, "metadata", None))

    def _fk_dependencies(self, table_type: str) -> List[Tuple[str, str]]:
        return _fk_dependencies_for(self, table_type)

    async def _create_all_tables(self) -> None:
        """Create all tables for this database. Override in subclasses."""
        pass

    async def close(self) -> None:
        """Close database connections and release resources.

        Override in subclasses to properly dispose of connection pools.
        Should be called during application shutdown.
        """
        pass

    @abstractmethod
    async def table_exists(self, table_name: str) -> bool:
        """Check if a table with the given name exists in this database.

        Default implementation returns True if the table name is configured.
        Subclasses should override this to perform actual existence checks.

        Args:
            table_name: Name of the table to check

        Returns:
            bool: True if the table exists, False otherwise
        """
        raise NotImplementedError

    @abstractmethod
    async def get_latest_schema_version(self, table_name: str) -> str:
        raise NotImplementedError

    @abstractmethod
    async def upsert_schema_version(self, table_name: str, version: str):
        """Upsert the schema version into the database."""
        raise NotImplementedError

    # --- Sessions ---
    async def reassign_session_owner(self, session_id: str, *, previous_user_id: str, user_id: Optional[str]) -> bool:
        """Transfer an idle session only when its stored owner still matches."""
        raise NotImplementedError

    @abstractmethod
    async def delete_session(self, session_id: str, user_id: Optional[str] = None) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def delete_sessions(self, session_ids: List[str], user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    async def get_session(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        deserialize: Optional[bool] = True,
        runs_limit: Optional[int] = None,
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        # See BaseDb.get_session for the runs_limit contract.
        raise NotImplementedError

    @abstractmethod
    async def get_sessions(
        self,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        component_id: Optional[str] = None,
        session_name: Optional[str] = None,
        start_timestamp: Optional[int] = None,
        end_timestamp: Optional[int] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        deserialize: Optional[bool] = True,
        include_runs: bool = True,
    ) -> Union[List[Session], Tuple[List[Dict[str, Any]], int]]:
        raise NotImplementedError

    async def search_sessions(
        self,
        filter_expr: Optional[Dict[str, Any]] = None,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Search session fields before pagination, retaining only the requested page.

        Adapters whose ``get_sessions`` accepts ``filter_expr`` filter natively. Others use a
        portable fallback that reads every visible session once, without run histories where
        supported, so its cost scales with the number of sessions visible to the caller.
        """
        from inspect import signature

        from agno.db.session_filters import matches_session_filter, normalize_session_filter

        if page < 1 or limit < 1:
            raise ValueError("Page and limit must be positive")
        if sort_by not in ("created_at", "updated_at") or sort_order not in ("asc", "desc"):
            raise ValueError("Invalid session sort")
        expression = normalize_session_filter(filter_expr)
        parameters = signature(self.get_sessions).parameters
        query: Dict[str, Any] = dict(
            session_type=session_type, user_id=user_id, sort_by=sort_by, sort_order=sort_order, deserialize=False
        )
        if expression is None or "filter_expr" in parameters:
            native: Dict[str, Any] = {"filter_expr": expression} if expression is not None else {}
            result = await self.get_sessions(**query, **native, limit=limit, page=page)
            return cast(Tuple[List[Dict[str, Any]], int], result)
        # One unpaginated read gives a consistent snapshot and avoids rescanning adapters that page in memory.
        skip_runs = "include_runs" in parameters
        run_options: Dict[str, Any] = {"include_runs": False} if skip_runs else {}
        result = await self.get_sessions(**query, **run_options)
        sessions, _ = cast(Tuple[List[Dict[str, Any]], int], result)
        matches = [session for session in sessions if matches_session_filter(session, expression)]
        results = matches[(page - 1) * limit : page * limit]
        if skip_runs:
            # Runs were skipped while scanning; load them for unnamed sessions so display names can be inferred.
            for index, session in enumerate(results):
                if (session.get("session_data") or {}).get("session_name") is None:
                    full_session = await self.get_session(
                        session_id=session["session_id"], user_id=user_id, deserialize=False
                    )
                    if isinstance(full_session, dict):
                        results[index] = full_session
        return results, len(matches)

    @abstractmethod
    async def rename_session(
        self,
        session_id: str,
        session_type: Optional[SessionType],
        session_name: str,
        user_id: Optional[str] = None,
        deserialize: Optional[bool] = True,
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    async def upsert_session(
        self, session: Session, deserialize: Optional[bool] = True
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        raise NotImplementedError

    # --- Runs ---
    async def get_run(
        self, run_id: str, deserialize: Optional[bool] = True
    ) -> Optional[Union[RunOutput, TeamRunOutput, WorkflowRunOutput, Dict[str, Any]]]:
        """Async read of a single run. Adapters ported to v3 storage override this."""
        return None

    async def cancel_pending_run(
        self,
        run_id: str,
        *,
        session_id: str,
        reason: str,
        user_id: Optional[str] = None,
        expected_status: str = "PENDING",
    ) -> bool:
        """Atomically cancel an observed Pending or Running run, preserving other statuses and data.

        Return whether the row changed. Unsupported adapters must fail rather
        than fall back to a read followed by an unconditional write.
        """
        raise NotImplementedError

    async def get_runs(
        self,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        status: Optional[RunStatus] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        deserialize: Optional[bool] = True,
    ) -> Union[List[Union[RunOutput, TeamRunOutput, WorkflowRunOutput]], Tuple[List[Dict[str, Any]], int]]:
        """Async list of runs. Adapters ported to v3 storage override this."""
        if deserialize:
            return []
        return [], 0

    async def upsert_run(
        self,
        run: Union[RunOutput, TeamRunOutput, WorkflowRunOutput, Dict[str, Any]],
        session_id: str,
        user_id: Optional[str] = None,
        run_index: Optional[int] = None,
    ) -> None:
        """Async upsert of a single run. Adapters ported to v3 storage override this."""
        raise NotImplementedError(
            f"{type(self).__name__} does not implement upsert_run yet. Use upsert_session() to persist runs inline."
        )

    async def delete_run(self, run_id: str) -> bool:
        """Async delete of a single run. Adapters ported to v3 storage override this."""
        return False

    async def delete_runs(self, run_ids: List[str]) -> None:
        """Async bulk-delete of runs. Adapters ported to v3 storage override this."""
        return None

    # --- Memory ---
    @abstractmethod
    async def clear_memories(self) -> None:
        raise NotImplementedError

    @abstractmethod
    async def delete_user_memory(self, memory_id: str, user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    async def delete_user_memories(self, memory_ids: List[str], user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    async def get_all_memory_topics(self, user_id: Optional[str] = None) -> List[str]:
        raise NotImplementedError

    @abstractmethod
    async def get_user_memory(
        self,
        memory_id: str,
        deserialize: Optional[bool] = True,
        user_id: Optional[str] = None,
    ) -> Optional[Union[UserMemory, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    async def get_user_memories(
        self,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        topics: Optional[List[str]] = None,
        search_content: Optional[str] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        deserialize: Optional[bool] = True,
    ) -> Union[List[UserMemory], Tuple[List[Dict[str, Any]], int]]:
        raise NotImplementedError

    @abstractmethod
    async def get_user_memory_stats(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        raise NotImplementedError

    @abstractmethod
    async def upsert_user_memory(
        self, memory: UserMemory, deserialize: Optional[bool] = True
    ) -> Optional[Union[UserMemory, Dict[str, Any]]]:
        raise NotImplementedError

    # --- Metrics ---
    # See BaseDb.get_metrics for the ``user_id`` semantics.
    @abstractmethod
    async def get_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        raise NotImplementedError

    @abstractmethod
    async def calculate_metrics(self, rebuild_from: Optional[date] = None) -> Optional[Any]:
        raise NotImplementedError

    async def calculate_metrics_dates(
        self, should_stop: Optional[Callable[[], bool]] = None, rebuild_from: Optional[date] = None
    ) -> Optional[List[date]]:
        """Calculate metrics as calculate_metrics does, returning only the days calculated, and stop between days or
        a day's batches once should_stop returns True."""
        raise NotImplementedError

    def stop_metrics_refresh_on_read(self) -> None:
        """Stop calculating metrics before a read, for a database whose metrics are calculated in the background."""
        return None

    async def get_metrics_by_date(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        """The metrics of every user, one row per day, and when they were last updated."""
        from agno.db.utils import aggregate_metrics_by_date

        metrics, latest_updated_at = await self.get_metrics(starting_date=starting_date, ending_date=ending_date)
        return aggregate_metrics_by_date(metrics), latest_updated_at

    # --- Component Metrics (Optional) ---
    # See the BaseDb component metrics methods for the ``user_id`` semantics.

    async def get_component_metrics(
        self,
        starting_date: date,
        ending_date: date,
        user_id: Optional[str] = None,
        fields: Optional[List[str]] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        """The component metrics totals of each day in the date range, and when they were last updated."""
        raise NotImplementedError

    async def get_metrics_totals(
        self,
        starting_date: date,
        ending_date: date,
        user_id: Optional[str] = None,
        fields: Optional[List[str]] = None,
    ) -> Tuple[Dict[str, Any], Optional[int]]:
        """The component metrics totals of the whole date range, and when they were last updated."""
        raise NotImplementedError

    async def get_metrics_versions(self, starting_date: date, ending_date: date) -> Optional[Dict[str, int]]:
        """The version of each everyone aggregate metrics row in the date range, ``None`` until a first calculation."""
        raise NotImplementedError

    async def get_metrics_refresh_status(self) -> Optional[Dict[str, Any]]:
        """The status of the most recent calculate_metrics, shared by every process: 'running', 'completed' or
        'failed', when it started and finished, and its error. ``None`` before the first one."""
        raise NotImplementedError

    # --- Knowledge ---
    # See the BaseDb knowledge methods for the ``user_id`` semantics.
    @abstractmethod
    async def delete_knowledge_content(self, id: str, user_id: Optional[str] = None):
        """Delete a knowledge row from the database."""
        raise NotImplementedError

    @abstractmethod
    async def get_knowledge_content(self, id: str, user_id: Optional[str] = None) -> Optional[KnowledgeRow]:
        """Get a knowledge row from the database."""
        raise NotImplementedError

    @abstractmethod
    async def get_knowledge_contents(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        linked_to: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[List[KnowledgeRow], int]:
        """Get all knowledge contents from the database."""
        raise NotImplementedError

    @abstractmethod
    async def upsert_knowledge_content(self, knowledge_row: KnowledgeRow):
        """Upsert knowledge content in the database."""
        raise NotImplementedError

    # --- Saved eval suites ---
    async def create_eval_suite(self, definition: Dict[str, Any], user_id: Optional[str] = None) -> Dict[str, Any]:
        """Save a new target-independent definition with a server-generated id."""
        raise NotImplementedError

    async def get_eval_suite(self, suite_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Read the current definition visible to this user."""
        raise NotImplementedError

    async def get_eval_suites(
        self, *, user_id: Optional[str] = None, limit: int = 20, page: int = 1
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List suite summaries without loading case inputs."""
        raise NotImplementedError

    async def update_eval_suite(
        self, suite_id: str, definition: Dict[str, Any], *, expected_revision: int, user_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Replace the requested revision or raise EvalSuiteConflict."""
        raise NotImplementedError

    async def delete_eval_suite(self, suite_id: str, *, expected_revision: int, user_id: Optional[str] = None) -> bool:
        """Delete a saved definition without removing its historical runs."""
        raise NotImplementedError

    # --- Evals ---
    @abstractmethod
    async def create_eval_run(self, eval_run: EvalRunRecord) -> Optional[EvalRunRecord]:
        raise NotImplementedError

    @abstractmethod
    async def delete_eval_runs(self, eval_run_ids: List[str], user_id: Optional[str] = None) -> None:
        raise NotImplementedError

    @abstractmethod
    async def get_eval_run(
        self, eval_run_id: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[EvalRunRecord, Dict[str, Any]]]:
        raise NotImplementedError

    @abstractmethod
    async def get_eval_runs(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        model_id: Optional[str] = None,
        filter_type: Optional[EvalFilterType] = None,
        eval_type: Optional[List[EvalType]] = None,
        deserialize: Optional[bool] = True,
        user_id: Optional[str] = None,
        status: Optional[str] = None,
        suite_id: Optional[str] = None,
    ) -> Union[List[EvalRunRecord], Tuple[List[Dict[str, Any]], int]]:
        raise NotImplementedError

    @abstractmethod
    async def rename_eval_run(
        self, eval_run_id: str, name: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[EvalRunRecord, Dict[str, Any]]]:
        raise NotImplementedError

    async def update_eval_run_user_id(self, eval_run_id: str, user_id: str) -> None:
        raise NotImplementedError

    async def update_eval_run_data(self, eval_run_id: str, eval_data: Dict[str, Any]) -> None:
        raise NotImplementedError

    # --- Traces ---
    @abstractmethod
    async def upsert_trace(self, trace) -> None:
        """Create or update a single trace record in the database.

        Args:
            trace: The Trace object to update (one per trace_id).
        """
        raise NotImplementedError

    @abstractmethod
    async def get_trace(
        self,
        trace_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ):
        """Async variant of ``BaseDb.get_trace`` — see that docstring for the
        rationale on why no other filters are accepted here.

        Args:
            trace_id: The unique trace identifier.
            run_id: Fallback unique-alternative-key lookup.

        Returns:
            Optional[Trace]: The trace if found, None otherwise.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_traces(
        self,
        run_id: Optional[str] = None,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        status: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: Optional[int] = 20,
        page: Optional[int] = 1,
        filter_expr: Optional[Dict[str, Any]] = None,
    ) -> tuple[List, int]:
        """Get traces matching the provided filters with pagination.

        Args:
            run_id: Filter by run ID.
            session_id: Filter by session ID.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            workflow_id: Filter by workflow ID.
            status: Filter by status (OK, ERROR).
            start_time: Filter traces starting after this datetime.
            end_time: Filter traces ending before this datetime.
            limit: Maximum number of traces to return per page.
            page: Page number (1-indexed).
            filter_expr: Advanced filter expression dict (from FilterExpr.to_dict()).
                Supports composable queries with AND/OR/NOT logic and operators
                like EQ, NEQ, GT, GTE, LT, LTE, IN, CONTAINS, STARTSWITH.

        Returns:
            tuple[List[Trace], int]: Tuple of (list of matching traces with datetime fields, total count).
        """
        raise NotImplementedError

    @abstractmethod
    async def get_trace_stats(
        self,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: Optional[int] = 20,
        page: Optional[int] = 1,
        filter_expr: Optional[Dict[str, Any]] = None,
        group_by: Literal["session", "agent", "team", "workflow", "endpoint"] = "session",
    ) -> tuple[List[Dict[str, Any]], int]:
        """Get trace statistics grouped by session or by component.

        Args:
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            workflow_id: Filter by workflow ID.
            start_time: Filter sessions with traces created after this datetime.
            end_time: Filter sessions with traces created before this datetime.
            limit: Maximum number of groups to return per page.
            page: Page number (1-indexed).
            filter_expr: Advanced filter expression dict (from FilterExpr.to_dict()).
            group_by: Grouping key. "session" (default) groups by session_id and keeps
                the original output shape. "agent", "team" and "workflow" group by the
                corresponding component id and add duration and error aggregates.
                "endpoint" groups traces that carry no component id at all (HTTP/MCP
                entrypoint wrappers) by trace name, with the same aggregates.
                Backends may support only the default "session" grouping.

        Returns:
            tuple[List[Dict], int]: Tuple of (list of stats dicts, total count).
                With group_by="session", each dict contains: session_id, user_id,
                agent_id, team_id, workflow_id, total_traces, first_trace_at (datetime),
                last_trace_at (datetime).
                With a component grouping, each dict contains: <group>_id, total_traces,
                total_sessions, avg_duration_ms, p95_duration_ms, max_duration_ms,
                error_traces (traces with status ERROR), first_trace_at (datetime),
                last_trace_at (datetime). Traces without the grouping id are excluded.
                With group_by="endpoint", the grouping key is name instead of <group>_id.

        Raises:
            NotImplementedError: If the backend does not support the requested grouping.
        """
        raise NotImplementedError

    # --- Spans ---
    @abstractmethod
    async def create_span(self, span) -> None:
        """Create a single span in the database.

        Args:
            span: The Span object to store.
        """
        raise NotImplementedError

    @abstractmethod
    async def create_spans(self, spans: List) -> None:
        """Create multiple spans in the database as a batch.

        Args:
            spans: List of Span objects to store.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_span(self, span_id: str):
        """Get a single span by its span_id.

        Args:
            span_id: The unique span identifier.

        Returns:
            Optional[Span]: The span if found, None otherwise.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_spans(
        self,
        trace_id: Optional[str] = None,
        parent_span_id: Optional[str] = None,
        limit: Optional[int] = 1000,
    ) -> List:
        """Get spans matching the provided filters.

        Args:
            trace_id: Filter by trace ID.
            parent_span_id: Filter by parent span ID.
            limit: Maximum number of spans to return.

        Returns:
            List[Span]: List of matching spans.
        """
        raise NotImplementedError

    # This method is optional. Override in subclasses that support SQL-side span aggregation.
    async def get_span_stats(
        self,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        name: Optional[str] = None,
        span_type: Optional[str] = None,
        limit: Optional[int] = 20,
        page: Optional[int] = 1,
        sort_by: str = "total_calls",
        sort_order: str = "desc",
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Get span statistics aggregated by span name.

        Aggregates over span names, durations and status only. Never reads span
        attributes payloads, which can hold full conversation content.

        Args:
            agent_id: Only include spans belonging to traces of this agent.
            team_id: Only include spans belonging to traces of this team.
            workflow_id: Only include spans belonging to traces of this workflow.
            start_time: Only include spans starting after this datetime.
            end_time: Only include spans starting before this datetime.
            name: Filter by exact span name.
            span_type: Filter by span type (e.g. AGENT, LLM, TOOL, CHAIN).
            limit: Maximum number of groups to return per page.
            page: Page number (1-indexed).
            sort_by: Aggregate to sort by: total_calls, avg_duration_ms,
                p95_duration_ms, max_duration_ms, error_count or last_called_at.
            sort_order: "asc" or "desc".

        Returns:
            Tuple[List[Dict], int]: Tuple of (list of stats dicts, total count of groups).
                Each dict contains: name, span_type, total_calls, avg_duration_ms,
                p95_duration_ms, max_duration_ms, error_count, last_called_at (datetime).
        """
        raise NotImplementedError

    # --- Components (Not supported for async) ---
    # Plain (non-async) stubs matching the BaseDb signatures, so every async
    # adapter fails the same way until an async catalog lands.
    def get_component(
        self,
        component_id: str,
        component_type: Optional[ComponentType] = None,
        user_id: Optional[str] = None,
        include_deleted: bool = False,
    ) -> Optional[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def upsert_component(
        self,
        component_id: str,
        component_type: Optional[ComponentType] = None,
        name: Optional[str] = None,
        description: Optional[str] = None,
        current_version: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def delete_component(
        self,
        component_id: str,
        hard_delete: bool = False,
        user_id: Optional[str] = None,
        expected_current_version: Optional[int] = None,
        require_no_dependents: bool = True,
    ) -> bool:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def restore_component(
        self,
        component_id: str,
        user_id: Optional[str] = None,
    ) -> bool:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def list_components(
        self,
        component_type: Optional[ComponentType] = None,
        include_deleted: bool = False,
        limit: int = 20,
        offset: int = 0,
        exclude_component_ids: Optional[Set[str]] = None,
        user_id: Optional[str] = None,
        name: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def create_component_with_config(
        self,
        component_id: str,
        component_type: ComponentType,
        name: Optional[str],
        config: Dict[str, Any],
        description: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        label: Optional[str] = None,
        stage: str = "draft",
        notes: Optional[str] = None,
        links: Optional[List[Dict[str, Any]]] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def get_config(
        self,
        component_id: str,
        version: Optional[int] = None,
        label: Optional[str] = None,
        include_deleted: bool = False,
    ) -> Optional[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def get_current_config(self, component_id: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def get_latest_config(self, component_id: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def get_latest_configs(self, component_ids: Set[str]) -> Dict[str, Optional[Dict[str, Any]]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def upsert_config(
        self,
        component_id: str,
        config: Optional[Dict[str, Any]] = None,
        version: Optional[int] = None,
        label: Optional[str] = None,
        stage: Optional[str] = None,
        notes: Optional[str] = None,
        links: Optional[List[Dict[str, Any]]] = None,
        expected_latest_version: Optional[int] = None,
        expected_current_version: Optional[int] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def delete_config(
        self,
        component_id: str,
        version: int,
        user_id: Optional[str] = None,
    ) -> bool:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def list_configs(
        self,
        component_id: str,
        include_config: bool = False,
        include_deleted: bool = False,
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def set_current_version(
        self,
        component_id: str,
        version: int,
        expected_current_version: Optional[int] = None,
        user_id: Optional[str] = None,
    ) -> bool:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def get_links(
        self,
        component_id: str,
        version: int,
        link_kind: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def get_dependents(
        self,
        component_id: str,
        version: Optional[int] = None,
        active_parents_only: bool = False,
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    def load_component_graph(
        self,
        component_id: str,
        version: Optional[int] = None,
        label: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        raise NotImplementedError(
            "Component methods are not supported for async databases yet; use SqliteDb or PostgresDb"
        )

    # --- Learnings ---
    @abstractmethod
    async def get_learning(
        self,
        learning_type: str,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Async retrieve a learning record.

        Args:
            learning_type: Type of learning ('user_profile', 'session_context', etc.)
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID (for entity-specific learnings).
            entity_type: Filter by entity type ('person', 'company', etc.).

        Returns:
            Dict with 'content' key containing the learning data, or None.
        """
        raise NotImplementedError

    @abstractmethod
    async def upsert_learning(
        self,
        id: str,
        learning_type: str,
        content: Dict[str, Any],
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Async insert or update a learning record.

        Args:
            id: Unique identifier for the learning.
            learning_type: Type of learning ('user_profile', 'session_context', etc.)
            content: The learning content as a dict.
            user_id: Associated user ID.
            agent_id: Associated agent ID.
            team_id: Associated team ID.
            session_id: Associated session ID.
            namespace: Namespace for scoping ('user', 'global', or custom).
            entity_id: Associated entity ID (for entity-specific learnings).
            entity_type: Entity type ('person', 'company', etc.).
            metadata: Optional metadata.
        """
        raise NotImplementedError

    @abstractmethod
    async def delete_learning(self, id: str) -> bool:
        """Async delete a learning record.

        Args:
            id: The learning ID to delete.

        Returns:
            True if deleted, False otherwise.
        """
        raise NotImplementedError

    async def update_learning(
        self, id: str, content: Dict[str, Any], metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """Async update an existing learning record in place. Does NOT insert.

        Unlike ``upsert_learning`` this only touches an existing row (sets content/metadata/
        updated_at; never inserts and never changes created_at or identity fields). It exists
        so PATCH can be a true update: a row deleted out from under the caller simply isn't
        matched, instead of being silently re-created (which would also let a concurrent agent
        write get clobbered/destroyed).

        Args:
            id: The learning ID to update.
            content: Replacement content.
            metadata: Replacement metadata.

        Returns:
            True if a row was updated, False if no row with that id exists.
        """
        raise NotImplementedError

    async def delete_user_learnings(self, user_id: str, learning_type: Optional[str] = None) -> int:
        """Async delete every learning record owned by a user.

        Removes all rows where ``user_id`` matches. Records with no owner
        (``user_id IS NULL``) are not affected.

        Args:
            user_id: The user whose learnings should be deleted.
            learning_type: When provided, restrict deletion to this single learning type;
                otherwise all of the user's learnings are removed.

        Returns:
            The number of records deleted.
        """
        raise NotImplementedError

    @abstractmethod
    async def get_learnings(
        self,
        learning_type: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Async get multiple learning records.

        Args:
            learning_type: Filter by learning type.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID (for entity-specific learnings).
            entity_type: Filter by entity type ('person', 'company', etc.).
            limit: Maximum number of records to return.

        Returns:
            List of learning records.
        """
        raise NotImplementedError

    async def search_learnings(
        self,
        query: str,
        learning_type: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Async search learning records by text query, filtered server-side.

        The query is matched case-insensitively against the stored content, in
        both its space and underscore forms ("sarah chen" finds "sarah_chen").
        Results are ordered by updated_at descending.

        Backends without a server-side search implementation keep this default,
        which raises NotImplementedError - callers fall back to their
        client-side scan then. Implementations RAISE on database errors rather
        than returning an empty list: a dialect-wrong query must never present
        as an empty store.

        Args:
            query: Text to search for in the stored content.
            learning_type: Filter by learning type.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            workflow_id: Filter by workflow ID. Note: upsert_learning does not
                currently populate the workflow_id column, so this filter only
                matches rows written by an external writer that sets it.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID.
            entity_type: Filter by entity type.
            limit: Maximum number of records to return.

        Returns:
            List of matching learning records, most recently updated first.
        """
        raise NotImplementedError

    async def get_learning_by_id(self, id: str) -> Optional[Dict[str, Any]]:
        """Async retrieve a single learning record by its primary key.

        Args:
            id: The learning ID.

        Returns:
            The learning record dict, or None if not found.
        """
        raise NotImplementedError

    async def list_learnings(
        self,
        learning_type: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        session_id: Optional[str] = None,
        namespace: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        include_global: bool = False,
        limit: int = 100,
        page: int = 1,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Async list learning records with pagination, returning the page and total count.

        Args:
            learning_type: Filter by learning type.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace.
            entity_id: Filter by entity ID.
            entity_type: Filter by entity type.
            include_global: When True and ``user_id`` is set, also include records where
                ``user_id IS NULL`` (global / non-user-scoped). Has no effect when
                ``user_id`` is None.
            limit: Page size.
            page: 1-indexed page number.
            sort_by: Field to sort by (defaults to ``updated_at``).
            sort_order: Sort order, ``'asc'`` or ``'desc'`` (defaults to ``desc``).

        Returns:
            Tuple of (records, total_count) where records is the requested page.
        """
        raise NotImplementedError

    async def get_learnings_user_stats(
        self,
        learning_type: Optional[str] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        user_id: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Async list the users that own learning records, with per-user counts.

        Groups the learnings table by ``user_id`` (excluding records with no owner) so a
        client can present a list of users before drilling into a single user's profile
        and memories. Mirrors ``get_user_memory_stats``.

        Args:
            learning_type: Restrict the grouping to a single learning type (e.g.
                ``'user_profile'`` or ``'user_memory'``).
            limit: Page size.
            page: 1-indexed page number.
            user_id: Restrict the result to a single user.
            sort_by: Field to sort by -- ``user_id`` or ``last_learning_updated_at`` (the default).
            sort_order: Sort order, ``'asc'`` or ``'desc'`` (defaults to ``desc``).

        Returns:
            Tuple of (user_stats, total_count) where each entry has the shape
            ``{"user_id": str, "last_learning_updated_at": int}``.
        """
        raise NotImplementedError

    # --- Sources (Optional) ---

    async def add_goal_routine(self, goal_id: str, schedule_id: str) -> Dict[str, Any]:
        """Atomically append a Routine id without overwriting Goal metadata."""
        raise NotImplementedError("Company goals not supported by the configured database")

    async def create_finding(self, data: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], bool]:
        """Return the saved Finding and whether it is new, or (None, False) at the run limit."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    async def get_findings(
        self,
        *,
        goal_id: Optional[str] = None,
        company_only: bool = False,
        routine_id: Optional[str] = None,
        acknowledged: Optional[bool] = None,
        pending_only: bool = False,
        limit: Optional[int] = 20,
        page: int = 1,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List visible Findings, newest first. Use company_only for Findings without a Goal."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    async def get_finding(self, finding_id: str) -> Optional[Dict[str, Any]]:
        """Read a company-wide Finding or one on an active Goal."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    async def acknowledge_finding(self, finding_id: str, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
        """Record the first acknowledgement and return the current Finding."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    async def acknowledge_goal_findings(
        self, goal_id: Optional[str], user_id: Optional[str], *, finding_id: Optional[str] = None
    ) -> int:
        """Acknowledge one or all Findings in one scope. None selects only Findings without a Goal."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    async def record_finding_delivery(self, finding_id: str, delivery: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Keep the first confirmed delivery independently of acknowledgement."""
        raise NotImplementedError("Company Findings are not supported by the configured database")

    async def create_source(self, source_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        """Create a Source; reuse atomically returns an identical reference or refuses conflicting settings."""
        raise NotImplementedError("Company sources not supported by the configured database")

    async def get_source(
        self, source_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Source. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company sources not supported by the configured database")

    async def get_sources(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Sources and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company sources not supported by the configured database")

    async def record_source_read(self, source: Dict[str, Any], read_at: int) -> None:
        """Optionally record a successful Source read without changing its edit time."""
        return None

    async def edit_source(
        self, original: Dict[str, Any], reference: str, config: Optional[Dict[str, Any]], *, binding: bool = False
    ) -> Dict[str, Any]:
        """Edit a Source only while its original configuration still holds."""
        raise NotImplementedError("Company Sources are not supported by the configured database")

    async def update_source(
        self, source_id: str, user_id: Optional[str] = None, **fields: Any
    ) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Source within the owner scope."""
        raise NotImplementedError("Company sources not supported by the configured database")

    async def delete_source(self, source_id: str, user_id: Optional[str] = None) -> bool:
        """Soft-delete an active Source within the owner scope."""
        raise NotImplementedError("Company sources not supported by the configured database")

    async def restore_source(self, source_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a deleted Source within the owner scope; otherwise return None."""
        raise NotImplementedError("Company sources not supported by the configured database")

    # --- Goals (Optional) ---

    async def get_company(self) -> Optional[Dict[str, Any]]:
        """Read the singleton company in this database scope."""
        raise NotImplementedError("Company details not supported by the configured database")

    async def initialize_company(
        self, name: str = "Company", description: Optional[str] = None, *, update_existing: bool = True
    ) -> Dict[str, Any]:
        """Seed company details. Only refresh unedited rows when update_existing is set."""
        raise NotImplementedError("Company details not supported by the configured database")

    async def update_company(self, expected_updated_at: int, **fields: Any) -> Optional[Dict[str, Any]]:
        """Compare-and-swap name/description; None means the record changed or is absent."""
        raise NotImplementedError("Company details not supported by the configured database")

    async def sync_goal_declaration(
        self,
        seed: Dict[str, Any],
        declared_fields: set[str],
        sources: Optional[Dict[str, Any]] = None,
        *,
        routine_names: Optional[List[str]] = None,
    ) -> Tuple[Dict[str, Any], List[str], List[str]]:
        """Seed or reconcile a trusted Goal declaration atomically. Return the Goal, conflicting fields and Routine names eligible for initial adoption."""
        raise NotImplementedError("Goal deployment sync not supported by the configured database")

    async def sync_routine_declarations(self, goal_id: str, routines: Dict[str, Any]) -> List[str]:
        """Reconcile the work and cadence of matched Routines in their schedule database."""
        if not routines:
            return []  # This adapter has no Routine baselines to release.
        raise NotImplementedError("Routine deployment sync not supported by the configured database")

    async def create_goal(self, goal_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a Goal; goal_data carries its owner and timestamps."""
        raise NotImplementedError("Company goals not supported by the configured database")

    async def get_goal(
        self, goal_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Goal. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company goals not supported by the configured database")

    async def get_goals(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Goals and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company goals not supported by the configured database")

    async def update_goal(
        self,
        goal_id: str,
        user_id: Optional[str] = None,
        expected_objective: Optional[str] = _UNSET_OBJECTIVE,
        **fields: Any,
    ) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Goal within the owner scope.

        expected_objective is the objective the caller read. With it the Goal is written only while it
        still holds that text, spacing aside, and the comparison and the write are one transaction.
        Returns None when the Goal is missing or archived. Raises ObjectiveChanged, which carries the
        objective the Goal holds now, when it holds another text.
        """
        raise NotImplementedError("Company goals not supported by the configured database")

    async def get_goal_counts(self, goal_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Count visible children for a page in one grouped query, including zero statuses."""
        raise NotImplementedError("Company goal counts not supported by the configured database")

    async def delete_goal(self, goal_id: str, user_id: Optional[str] = None, *, schedule_db: Any = None) -> bool:
        """Archive the Goal, Projects and Tasks, and its Routines in the configured schedule database."""
        raise NotImplementedError("Company goals not supported by the configured database")

    async def restore_goal(self, goal_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a Goal and exactly the children archived by it within the owner scope."""
        raise NotImplementedError("Company goals not supported by the configured database")

    # --- Projects (Optional) ---

    async def create_project(self, project_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        """Create a Project; project_data carries its owner and timestamps."""
        raise NotImplementedError("Company projects not supported by the configured database")

    async def get_project(
        self, project_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Project. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company projects not supported by the configured database")

    async def get_attention_candidates(
        self, *, projects: bool, tasks: bool, goal_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Read pending Company records and their parent status without initializing Company tables."""
        raise NotImplementedError("Company Attention is not supported by the configured database")

    async def get_projects(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
        status: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        has_goal: Optional[bool] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Projects and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company projects not supported by the configured database")

    async def update_project(
        self, project_id: str, user_id: Optional[str] = None, expected_status: Optional[str] = None, **fields: Any
    ) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Project within the owner scope."""
        raise NotImplementedError("Company projects not supported by the configured database")

    async def get_project_counts(self, project_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Count visible children for a page in one grouped query, including zero statuses."""
        raise NotImplementedError("Company project counts not supported by the configured database")

    async def delete_project(
        self, project_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None
    ) -> bool:
        """Archive a Project and its Tasks atomically; refuse active Tasks. Cutoff requires old terminal work."""
        raise NotImplementedError("Company projects not supported by the configured database")

    async def restore_project(self, project_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a Project and exactly the Tasks archived by it within the owner scope."""
        raise NotImplementedError("Company projects not supported by the configured database")

    async def transition_project(
        self,
        project_id: str,
        target: str,
        reason: str,
        user_id: Optional[str] = None,
        accepted_by: Optional[str] = None,
        expected_updated_at: Optional[int] = _UNSET_UPDATED_AT,
        auto_accept: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Transition a visible Project and record the caller and reason.

        Automatic completion requires expected_updated_at. Explicit None matches
        SQL NULL; omission leaves manual transitions without a timestamp guard.
        Timestamps are epoch seconds; the current non-terminal-Task gate still
        applies even when two writes share a timestamp.
        """
        raise NotImplementedError("Company projects not supported by the configured database")

    # --- Tasks (Optional) ---

    async def create_task(
        self, task_data: Dict[str, Any], *, proposal_source: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Create a Task; task_data carries its owner and timestamps."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    async def get_task(
        self, task_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        """Read a Task. None user_id is unscoped; a string filters by owner."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    async def get_tasks(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
        status: Optional[str] = None,
        project_id: Optional[str] = None,
        failed: Optional[bool] = None,
        session_id: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        has_goal: Optional[bool] = None,
        needs_input: Optional[bool] = None,
        routine_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List Tasks and their total, filtering by owner before pagination."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    async def update_task(
        self,
        task_id: str,
        user_id: Optional[str] = None,
        expected_status: Optional[str] = None,
        moved_by: Optional[str] = None,
        goal_id: Optional[str] = None,
        **fields: Any,
    ) -> Optional[Dict[str, Any]]:
        """Update descriptive fields on an active Task within the owner scope.

        moved_by is recorded on the Task's history when the update changes its Project. goal_id,
        given with a project_id, files a Task that has no Goal under that Goal in the Default Project.
        """
        raise NotImplementedError("Company tasks not supported by the configured database")

    async def delete_task(
        self, task_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None
    ) -> bool:
        """Soft-delete an active Task within the owner scope."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    async def restore_task(self, task_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Restore a deleted Task within the owner scope; otherwise return None."""
        raise NotImplementedError("Company tasks not supported by the configured database")

    async def change_task_context(
        self,
        task_id: str,
        add: Optional[List[Dict[str, Any]]] = None,
        remove: Optional[List[str]] = None,
        expected_status: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Remove context entries by id and add others, on a Task that is not Done or Cancelled.

        Returns None when the Task is missing or archived, or is not in expected_status when one is given.
        """
        raise NotImplementedError("Company tasks not supported by the configured database")

    async def start_task_run(
        self,
        task_id: str,
        attempt: int,
        expected_transitions: List[Dict[str, Any]],
        user_id: Optional[str] = None,
        run_db_id: Optional[str] = None,
        session_user_id: Optional[str] = None,
        requested_from: Optional[Dict[str, Any]] = None,
        context_sent: Optional[List[Dict[str, Any]]] = None,
        automatic_dispatch: Optional[bool] = None,
    ) -> Optional[Dict[str, Any]]:
        """Reserve a Task attempt conditionally; user_id records the starting caller."""
        raise NotImplementedError("Company execution not supported by this database")

    async def complete_task_run(
        self,
        task_id: str,
        job_id: str,
        result: Dict[str, Any],
        expected_transitions: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Save a completed run's result and move its still-current Task to review."""
        raise NotImplementedError("Company execution not supported by this database")

    async def count_company_acceptances(
        self, routine_id: str, policy: str, exclude_task_id: str, user_id: Optional[str] = None
    ) -> int:
        """Count accepted Tasks and completed Projects, including archived records."""
        raise NotImplementedError("Company automatic acceptance not supported by this database")

    async def transition_task(
        self,
        task_id: str,
        target: str,
        reason: str,
        user_id: Optional[str] = None,
        accepted_by: Optional[str] = None,
        executor_type: Optional[str] = None,
        executor_id: Optional[str] = None,
        expected_updated_at: Optional[int] = _UNSET_UPDATED_AT,
        auto_accept: Optional[Dict[str, Any]] = None,
        expected_status: Optional[str] = None,
        expected_job_id: Optional[str] = None,
        start_on_request: bool = False,
        expected_transitions: Optional[List[Dict[str, Any]]] = None,
        expected_revision: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Transition a visible Task and record the caller and reason.

        Automatic acceptance requires expected_updated_at. Explicit None matches
        SQL NULL; omission leaves manual transitions without a timestamp guard.
        Timestamps are epoch seconds, so same-second writes are indistinguishable.
        expected_status and expected_job_id name the stage and run the caller observed:
        the transition applies only while the Task still holds them. expected_transitions also guards its history.
        expected_revision guards the approved Task content even for edits within one second.
        start_on_request holds a Task accepted from Backlog until someone starts it.
        """
        raise NotImplementedError("Company tasks not supported by the configured database")

    # --- Schedules (Optional) ---
    # These methods are optional. Override in subclasses to enable scheduler persistence.
    # See BaseDb for the ``user_id`` semantics.

    async def get_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get a schedule by ID."""
        raise NotImplementedError

    async def get_schedule_by_name(self, name: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get a schedule by name within one owner bucket.

        Names are unique per owner: ``user_id=None`` matches only unowned
        schedules, never another owner's schedule of the same name.
        """
        raise NotImplementedError

    async def get_schedules(
        self,
        enabled: Optional[bool] = None,
        limit: int = 100,
        page: int = 1,
        user_id: Optional[str] = None,
        raise_on_error: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List schedules with optional filtering.

        Args:
            enabled: Optional filter on the enabled flag.
            limit: Page size.
            page: 1-indexed page number.
            raise_on_error: When True, re-raise DB failures and raise when the
                schedules table is unavailable (database error or table never
                created), instead of returning ([], 0).

        Returns:
            Tuple of (schedules, total_count)
        """
        raise NotImplementedError

    async def create_schedule(self, schedule_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new schedule. ``schedule_data["user_id"]`` carries the owner."""
        raise NotImplementedError

    async def update_schedule(
        self,
        schedule_id: str,
        user_id: Optional[str] = None,
        *,
        preserve_updated_at: bool = False,
        expected_routine: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> Optional[Dict[str, Any]]:
        """Update a schedule by ID.

        ``preserve_updated_at`` leaves ``updated_at`` as stored; the executor sets it when it disables a
        Company routine, so only a user edit moves that timestamp. An adapter that does not name the
        parameter still disables the row, and the executor logs that the timestamp will advance.
        When supplied, ``expected_routine`` compares the inspected Routine fields in the same
        write. A concurrent change returns None without updating the row.
        """
        raise NotImplementedError

    async def delete_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> bool:
        """Delete a schedule and its associated runs."""
        raise NotImplementedError

    async def disable_schedules_for_target(
        self,
        target_type: str,
        target_id: str,
        reason: Optional[str] = None,
    ) -> int:
        """Async variant of BaseDb.disable_schedules_for_target."""
        raise NotImplementedError

    async def stamp_schedule_provenance(self, schedule_id: str, **provenance: Any) -> bool:
        """Async variant of BaseDb.stamp_schedule_provenance."""
        raise NotImplementedError

    async def claim_due_schedule(
        self,
        worker_id: str,
        lock_grace_seconds: int = 300,
        *,
        exclude_managed_by: Optional[str] = None,
        exclude_schedule_id: Optional[str] = None,
        allowed_endpoints_by_owner: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Atomically claim due work, respecting excluded owners, IDs and endpoint allowlists for specified owners."""
        raise NotImplementedError

    async def release_schedule(
        self,
        schedule_id: str,
        next_run_at: Optional[int] = None,
        *,
        worker_id: Optional[str] = None,
        locked_at: Optional[int] = None,
        preserve_updated_at: bool = False,
    ) -> bool:
        """Release a schedule, optionally matching its worker and individual claim timestamp.

        ``preserve_updated_at`` leaves ``updated_at`` as stored, so releasing a routine the user edited
        mid-run does not read as a newer edit.
        """
        raise NotImplementedError

    # --- Schedule Runs (Optional) ---

    async def delete_schedule_runs(self, schedule_id: str, *, before: int) -> int:
        """Delete completed history older than the cutoff for one schedule."""
        raise NotImplementedError

    async def create_schedule_run(self, run_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a schedule run record."""
        raise NotImplementedError

    async def update_schedule_run(self, schedule_run_id: str, **kwargs: Any) -> Optional[Dict[str, Any]]:
        """Update a schedule run record."""
        raise NotImplementedError

    async def get_schedule_run(self, run_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Get a schedule run by ID."""
        raise NotImplementedError

    async def get_latest_schedule_runs(self, schedule_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Return the latest run for each requested schedule in one query."""
        raise NotImplementedError

    async def get_schedule_runs(
        self,
        schedule_id: str,
        limit: int = 20,
        page: int = 1,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List runs for a schedule.

        Returns:
            Tuple of (runs, total_count)
        """
        raise NotImplementedError

    # --- Tool Results (Optional) ---
    # Optional: the index table for result offloading (agno_tool_results).
    # Implemented by PostgreSQL and SQLite; on any other backend the agent
    # runs with offloading off.

    async def upsert_tool_result(self, row: Dict[str, Any]) -> None:
        """Insert or replace one tool-result index row."""
        raise NotImplementedError

    async def get_tool_result(self, result_id: str) -> Optional[Dict[str, Any]]:
        """Get one tool-result index row by id."""
        raise NotImplementedError

    async def get_tool_results_for_session(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """The session's tool-result rows, newest first."""
        raise NotImplementedError

    async def delete_tool_results(self, result_ids: List[str]) -> int:
        """Delete index rows by id. Returns the number deleted."""
        raise NotImplementedError

    async def get_expired_tool_results(self, now: int) -> List[Dict[str, Any]]:
        """Rows whose expires_at has passed."""
        raise NotImplementedError

    # --- Approvals (Optional) ---
    # These methods are optional. Override in subclasses to enable approval persistence.

    async def create_approval(self, approval_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Create an approval record."""
        raise NotImplementedError

    async def get_approval(self, approval_id: str) -> Optional[Dict[str, Any]]:
        """Get an approval by ID."""
        raise NotImplementedError

    async def get_approvals(
        self,
        status: Optional[str] = None,
        source_type: Optional[str] = None,
        approval_type: Optional[str] = None,
        pause_type: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
        user_id: Optional[str] = None,
        schedule_id: Optional[str] = None,
        run_id: Optional[str] = None,
        limit: int = 100,
        page: int = 1,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List approvals with optional filtering. Returns (items, total_count)."""
        raise NotImplementedError

    async def update_approval(
        self, approval_id: str, expected_status: Optional[str] = None, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        """Update an approval. If expected_status is set, only updates if current status matches (atomic guard)."""
        raise NotImplementedError

    async def delete_approval(self, approval_id: str) -> bool:
        """Delete an approval by ID."""
        raise NotImplementedError

    async def get_pending_approval_count(self, user_id: Optional[str] = None) -> int:
        """Get count of pending approvals."""
        raise NotImplementedError

    async def update_approval_run_status(self, run_id: str, run_status: RunStatus) -> int:
        """Update run_status on all approvals for a given run_id.

        Args:
            run_id: The run ID to match.
            run_status: The new run status.

        Returns:
            Number of approvals updated.
        """
        raise NotImplementedError

    # --- Auth Tokens (Optional) ---

    async def get_auth_token(self, provider: str, user_id: Optional[str], service: str) -> Optional[Dict[str, Any]]:
        """Get stored OAuth token for a provider/user/service combination."""
        raise NotImplementedError

    async def upsert_auth_token(self, token: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Store or update OAuth token. Token dict must include provider, user_id, service, token_data."""
        raise NotImplementedError

    async def delete_auth_token(self, provider: str, user_id: Optional[str], service: str) -> bool:
        """Delete stored OAuth token for a provider/user/service combination. Returns True if deleted."""
        raise NotImplementedError

    # --- Service Accounts (Optional) ---
    # These methods are optional. Override in subclasses to enable service account persistence.

    async def create_service_account(self, account_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a service account. Raises on failure (including duplicate active name)."""
        raise NotImplementedError

    async def get_service_account(
        self, service_account_id: str, user_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Get a service account by ID. When ``user_id`` is set, only returns the account if it is
        owned by that user or is workspace-level (no owner)."""
        raise NotImplementedError

    async def get_service_account_by_token_hash(self, token_hash: str) -> Optional[Dict[str, Any]]:
        """Get a service account by its token hash."""
        raise NotImplementedError

    async def get_service_account_by_name(self, name: str, include_revoked: bool = False) -> Optional[Dict[str, Any]]:
        """Get a service account by name. By default only considers active (non-revoked) accounts."""
        raise NotImplementedError

    async def get_service_accounts(
        self,
        include_revoked: bool = True,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List service accounts.

        Returns:
            Tuple of (service_accounts, total_count)
        """
        raise NotImplementedError

    async def update_service_account(
        self, service_account_id: str, return_record: bool = True, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        """Update a service account by ID (e.g. set revoked_at or last_used_at).

        Only SERVICE_ACCOUNT_MUTABLE_COLUMNS may be updated; any other column, an
        empty update, or resetting revoked_at to None raises ValueError.
        """
        raise NotImplementedError

    async def delete_service_account(self, service_account_id: str) -> bool:
        """Hard-delete a service account by ID. Returns True if deleted."""
        raise NotImplementedError

    # -------------------------------------------------------------------------
    # Authorization (async twin of the BaseDb ``*_authz_*`` contract). Same method
    # names as the sync contract, declared ``async``; implemented by the async
    # SQLAlchemy backends and inherited as NotImplementedError everywhere else.
    # -------------------------------------------------------------------------
    async def get_authz_policies(self, roles: List[str]) -> List[Tuple[str, str, str, str]]:
        """All (role, resource, action, effect) rows whose role is in ``roles``."""
        raise NotImplementedError

    async def get_authz_policies_for_resources(self, resources: List[str]) -> List[Tuple[str, str, str, str]]:
        """All (role, resource, action, effect) rows on ``resources``, whichever role holds them."""
        raise NotImplementedError("Authorization is not supported by the configured database")

    async def get_authz_role_policies(self, role: str) -> List[Tuple[str, str, str]]:
        """One role's (resource, action, effect) rows."""
        raise NotImplementedError

    async def set_authz_role_policies(self, role: str, rows: List[Tuple[str, str, str]]) -> None:
        """Replace a role's policy rows in one transaction."""
        raise NotImplementedError

    async def upsert_authz_policy(self, *, role: str, resource: str, action: str, effect: str) -> None:
        """Add a grant, or flip the effect of the existing one for this (role, resource, action)."""
        raise NotImplementedError

    async def delete_authz_policy(
        self, *, role: str, resource: Optional[str] = None, action: Optional[str] = None
    ) -> None:
        """Delete a role's policy rows, optionally narrowed to one resource and action."""
        raise NotImplementedError

    async def get_authz_direct_roles(self, subject: str) -> List[str]:
        """Roles directly assigned to ``subject``."""
        raise NotImplementedError

    async def get_authz_direct_roles_many(self, subjects: List[str]) -> Dict[str, List[str]]:
        """Roles directly assigned to each of ``subjects`` (empty list when none), as
        one bulk read instead of one query per subject."""
        raise NotImplementedError

    async def list_authz_role_subjects(self, role: str) -> List[str]:
        """Names directly assigned ``role`` (subjects, plus roles when nesting)."""
        raise NotImplementedError

    async def authz_name_is_role(self, name: str) -> bool:
        """True if ``name`` carries policy or has something assigned to it."""
        raise NotImplementedError

    async def assign_authz_role(self, subject: str, role: str) -> None:
        """Add an assignment (idempotent)."""
        raise NotImplementedError

    async def unassign_authz_role(self, subject: str, role: str) -> None:
        """Remove an assignment (idempotent)."""
        raise NotImplementedError

    async def replace_authz_subject_roles(self, subject: str, role: str) -> None:
        """Atomically make ``role`` the subject's only role."""
        raise NotImplementedError

    async def list_authz_roles(self) -> List[str]:
        """Every role name known to policy or to assignments."""
        raise NotImplementedError

    async def delete_authz_role(self, role: str) -> None:
        """Drop a role entirely -- policy, assignments, metadata -- in one transaction."""
        raise NotImplementedError

    async def get_authz_role_meta(self, slug: str) -> Optional[Dict[str, Any]]:
        """Role metadata row, or None."""
        raise NotImplementedError

    async def list_authz_role_meta(self) -> List[Dict[str, Any]]:
        """All role metadata rows."""
        raise NotImplementedError

    async def upsert_authz_role_meta(self, slug: str, values: Dict[str, Any]) -> None:
        """Create or update a role metadata row."""
        raise NotImplementedError

    async def delete_authz_role_meta(self, slug: str) -> None:
        """Delete a role metadata row."""
        raise NotImplementedError

    async def get_authz_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        """A directory user row, or None."""
        raise NotImplementedError

    async def list_authz_users(
        self,
        limit: int = 1000,
        offset: int = 0,
        include_disabled: bool = True,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        order: str = "desc",
    ) -> List[Dict[str, Any]]:
        """A page of directory users."""
        raise NotImplementedError

    async def count_authz_users(self, include_disabled: bool = True, search: Optional[str] = None) -> int:
        """Total number of directory users."""
        raise NotImplementedError

    async def count_authz_users_by_status(self) -> Dict[str, int]:
        """``{"total": n, "disabled": n}`` read in one statement."""
        raise NotImplementedError

    async def list_authz_user_ids(self, include_disabled: bool = True) -> List[str]:
        """Every directory id, for bulk lookups keyed on the id."""
        raise NotImplementedError

    async def count_authz_users_by_day(
        self, starting_at: Optional[int] = None, ending_before: Optional[int] = None
    ) -> List[Dict[str, int]]:
        """Users created per UTC day as ``{"date": <day start epoch>, "count": n}`` rows,
        oldest first, bounded by ``created_at`` in ``[starting_at, ending_before)``."""
        raise NotImplementedError

    async def upsert_authz_user(self, user_id: str, values: Dict[str, Any]) -> None:
        """Write a directory row (never overwriting the ``disabled`` tombstone)."""
        raise NotImplementedError

    async def set_authz_user_disabled(self, user_id: str, disabled: bool) -> None:
        """Atomically set (or clear) a user's ``disabled`` flag."""
        raise NotImplementedError

    async def delete_authz_user(self, user_id: str) -> None:
        """Delete a directory user."""
        raise NotImplementedError

    async def is_authz_user_disabled(self, user_id: str) -> bool:
        """The kill switch: True only if the user exists AND is disabled."""
        raise NotImplementedError

    async def record_authz_audit_event(self, values: Dict[str, Any]) -> None:
        """Append one change-audit row."""
        raise NotImplementedError

    async def record_authz_decision(self, values: Dict[str, Any]) -> None:
        """Append one decision-audit row."""
        raise NotImplementedError

    async def read_authz_audit_events(
        self,
        limit: int = 100,
        offset: int = 0,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        order: str = "desc",
        decisions: bool = False,
    ) -> List[Dict[str, Any]]:
        """A page of audit rows (change trail, or decision trail when ``decisions``)."""
        raise NotImplementedError

    async def count_authz_audit_events(self, search: Optional[str] = None, decisions: bool = False) -> int:
        """Total number of audit rows (change or decision trail)."""
        raise NotImplementedError

    # Optional transcript storage for external agents.

    async def append_transcript_entries(
        self,
        framework: str,
        project_key: str,
        session_id: str,
        entries: List[Dict[str, Any]],
        agno_session_id: str,
        subpath: Optional[str] = None,
    ) -> None:
        """Append opaque transcript entries in order, ignoring entry UUIDs already in the transcript."""
        raise NotImplementedError

    async def get_transcript_entries(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Read transcript entries in append order."""
        raise NotImplementedError

    async def list_transcript_sessions(self, framework: str, project_key: str) -> List[Dict[str, Any]]:
        """List main transcripts with session_id and mtime in epoch milliseconds."""
        raise NotImplementedError

    async def list_transcript_subpaths(self, framework: str, project_key: str, session_id: str) -> List[str]:
        """List subagent transcript paths for a session."""
        raise NotImplementedError

    async def delete_transcript(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> None:
        """Delete one subpath, or the main transcript and all subpaths."""
        raise NotImplementedError
