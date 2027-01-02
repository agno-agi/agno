import time
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Literal, Optional, Sequence, Set, Tuple, Union, cast
from uuid import uuid4

from packaging import version as packaging_version

if TYPE_CHECKING:
    from agno.db.sql.history import HistoryQuery
    from agno.run.status_persist import RunPersistOutcome
    from agno.tracing.schemas import Span, Trace

from agno.db.base import (
    _UNSET_UPDATED_AT,
    DELETED_CONFIG_STAGE,
    PIN_LINK_KINDS,
    BaseDb,
    ComponentArchivedError,
    ComponentCycleError,
    ComponentDependencyError,
    ComponentDraftRequiredError,
    ComponentLastConfigError,
    ComponentType,
    ComponentVersionConflictError,
    SessionType,
    current_version_guard_clause,
    current_version_matches,
    project_config_identity,
)
from agno.db.migrations.manager import MigrationManager
from agno.db.postgres.engine import _serialized_url, create_postgres_engine
from agno.db.postgres.schemas import default_sandbox_table_name, get_table_schema_definition
from agno.db.postgres.utils import (
    METRICS_IN_LIST_LIMIT,
    METRICS_STALE_KEYS_LIMIT,
    _session_data_with_name,
    apply_sorting,
    build_component_metrics_legacy_runs_table,
    build_component_metrics_run,
    build_component_metrics_runs_query,
    build_component_metrics_totals_queries,
    build_metrics_by_owner_queries,
    bulk_upsert_aggregate_metrics_rows,
    bulk_upsert_component_metrics,
    create_schema,
    is_foreign_key_violation,
    is_lock_not_available,
    is_table_available,
    is_valid_table,
    reopen_metrics_day,
    reopen_metrics_days_from,
    reopen_metrics_month,
    upsert_aggregate_metrics_row,
)
from agno.db.schemas.authz import (
    AUTHZ_AUDIT,
    AUTHZ_DECISIONS,
    AUTHZ_GROUPING,
    AUTHZ_POLICY,
    AUTHZ_ROLES,
    AUTHZ_TABLE_NAME_ATTRS,
    AUTHZ_USERS,
)
from agno.db.schemas.evals import EvalFilterType, EvalRunRecord, EvalType, _eval_write_conflict
from agno.db.schemas.goals import _UNSET_OBJECTIVE
from agno.db.schemas.knowledge import KnowledgeRow
from agno.db.schemas.mcp_oauth import (
    MCP_OAUTH_CLIENTS,
    MCP_OAUTH_CODES,
    MCP_OAUTH_KEYS,
    MCP_OAUTH_REFRESH_TOKENS,
    MCP_OAUTH_TABLE_NAME_ATTRS,
    MCP_OAUTH_TRANSACTIONS,
)
from agno.db.schemas.memory import UserMemory
from agno.db.schemas.service_accounts import (
    resolve_service_account_sort_column,
    validate_service_account_update,
)
from agno.db.schemas.sources import source_record
from agno.db.sql import authz as authz_sql
from agno.db.sql import mcp_oauth as mcp_oauth_sql
from agno.db.utils import (
    AGGREGATE_METRICS_COUNT_COLUMNS,
    HISTORY_SKIP_STATUSES,
    METRICS_BATCH_SIZE,
    METRICS_LOCK_SECONDS,
    METRICS_REFRESH_ID,
    METRICS_STOPPED_ERROR,
    METRICS_TOKEN_FIELDS,
    SessionRunObjectCache,
    add_metrics_month_totals,
    aggregate_metrics_rows_to_write,
    bound_index_name,
    build_aggregate_metrics_month_rows,
    build_aggregate_metrics_rows,
    build_component_metrics_totals,
    build_metrics_by_owner,
    build_metrics_from_aggregate_metrics,
    build_single_run_row,
    calculate_date_component_metrics,
    component_config_without_credentials,
    component_metrics_rows_to_write,
    database_error_message,
    deserialize_run,
    deserialize_session,
    deserialize_sessions,
    filter_context_runs,
    get_months_to_calculate_metrics_for,
    goals_table_argument,
    goals_table_from_dict,
    learning_search_patterns,
    list_metrics_totals_models,
    merge_metrics_totals,
    merge_runs_table_with_legacy_blob,
    metrics_calculation_enabled,
    metrics_day_completed,
    metrics_day_to_reopen,
    metrics_days_since_last_calculation,
    metrics_full_months,
    metrics_month_end,
    metrics_nested_run_ids,
    metrics_refresh_status,
    metrics_remote_member_team_session_ids,
    metrics_versions,
    resolve_metrics_fields,
    table_schema_mismatch_error,
    validate_pagination,
)
from agno.run.agent import RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunOutput
from agno.run.workflow import WorkflowRunOutput
from agno.session import AgentSession, Session, TeamSession, WorkflowSession
from agno.utils.log import log_debug, log_error, log_info, log_warning
from agno.utils.string import generate_id, sanitize_postgres_string, sanitize_postgres_strings

try:
    from sqlalchemy import (
        BigInteger,
        ForeignKey,
        ForeignKeyConstraint,
        Index,
        PrimaryKeyConstraint,
        String,
        UniqueConstraint,
        and_,
        case,
        distinct,
        func,
        literal,
        null,
        or_,
        select,
        tuple_,
        union,
        update,
    )
    from sqlalchemy import cast as sa_cast
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.dialects.postgresql import TIMESTAMP
    from sqlalchemy.engine import URL, Connection, Engine
    from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
    from sqlalchemy.orm import scoped_session, sessionmaker
    from sqlalchemy.schema import Column, MetaData, Table
    from sqlalchemy.sql.expression import text
except ImportError:
    raise ImportError("`sqlalchemy` not installed. Please install it using `pip install sqlalchemy`")


def _db_epoch() -> Any:
    """Postgres transaction time as an integer epoch, for LEASE math.

    Lease decisions must be anchored to ONE clock. With app-side time a
    replica whose clock runs fast sees healthy leases as expired and sweeps
    live runs - and now that the sweep steals the lock, the victim's own
    completion is fenced out and its run is reported failed despite having
    finished. NOW() is transaction-start time, identical for every replica
    talking to the same database, so claim/heartbeat/sweep all agree.

    Not applied to enqueue's available_at (computed by the accepting replica
    before any transaction exists) or to queue_stats' age arithmetic; both
    only shift scheduling/reporting by the skew, never ownership.
    """
    return sa_cast(func.floor(func.extract("epoch", func.now())), BigInteger)


def _db_clock_epoch() -> Any:
    """Postgres wall-clock time as an integer epoch, for a heartbeat late in a long transaction.

    _db_epoch is the transaction's start time, so a heartbeat written at the end of a long transaction would date
    itself back by the transaction's length.
    """
    return sa_cast(func.floor(func.extract("epoch", func.clock_timestamp())), BigInteger)


class PostgresDb(BaseDb):
    serializes_sessions: bool = True

    def __init__(
        self,
        db_url: Optional[Union[str, URL]] = None,
        db_engine: Optional[Engine] = None,
        db_schema: Optional[str] = None,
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
        create_schema: bool = True,
        sandbox_table: Optional[str] = None,
        products_table: Optional[str] = None,
    ):
        """
        Interface for interacting with a PostgreSQL database.

        The following order is used to determine the database connection:
            1. Use the db_engine if provided
            2. Use the db_url
            3. Raise an error if neither is provided

        Args:
            db_url (str or URL): The database URL to connect to.
            db_engine (Optional[Engine]): The SQLAlchemy database engine to use.
            db_schema (Optional[str]): The database schema to use.
            session_table (Optional[str]): Name of the table to store Agent, Team and Workflow sessions.
            runs_table (Optional[str]): Name of the table to store the runs of each session.
            memory_table (Optional[str]): Name of the table to store memories.
            metrics_table (Optional[str]): Name of the table to store metrics.
            component_metrics_table (Optional[str]): Name of the table to store the metrics of each agent, team and
                workflow.
            aggregate_metrics_table (Optional[str]): Name of the table to store the metrics of each user.
            metrics_refreshes_table (Optional[str]): Name of the table to store the metrics refreshes.
            eval_table (Optional[str]): Name of the table to store evaluation runs data.
            knowledge_table (Optional[str]): Name of the table to store knowledge content.
            traces_table (Optional[str]): Name of the table to store run traces.
            spans_table (Optional[str]): Name of the table to store span events.
            versions_table (Optional[str]): Name of the table to store schema versions.
            components_table (Optional[str]): Name of the table to store components.
            component_configs_table (Optional[str]): Name of the table to store component configurations.
            component_links_table (Optional[str]): Name of the table to store component references.
            learnings_table (Optional[str]): Name of the table to store learnings.
            schedules_table (Optional[str]): Name of the table to store cron schedules.
            goals_table (Optional[str]): Name of the table to store Company Goals.
            products_table (Optional[str]): The agno 3.2.0 name of goals_table.
            projects_table (Optional[str]): Name of the table to store Company Projects.
            tasks_table (Optional[str]): Name of the table to store Company Tasks.
            schedule_runs_table (Optional[str]): Name of the table to store schedule run history.
            job_table (Optional[str]): Name of the table to store durable background run jobs.
            mcp_oauth_clients_table (Optional[str]): Name of the table to store MCP OAuth client registrations.
            mcp_oauth_transactions_table (Optional[str]): Name of the table to store MCP OAuth transactions.
            mcp_oauth_codes_table (Optional[str]): Name of the table to store MCP OAuth authorization codes.
            mcp_oauth_refresh_tokens_table (Optional[str]): Name of the table to store MCP OAuth refresh tokens.
            mcp_oauth_keys_table (Optional[str]): Name of the table to store MCP OAuth signing keys.
            id (Optional[str]): ID of the database.
            create_schema (bool): Whether to automatically create the database schema if it doesn't exist.
                Set to False if schema is managed externally (e.g., via migrations). Defaults to True.
            sandbox_table (Optional[str]): Name of the table to store sandbox session leases and recovery state.
                Defaults to "<session_table>_sandbox_bindings"; it serves exactly one session table.

        Raises:
            ValueError: If neither db_url nor db_engine is provided.
            ValueError: If none of the tables are provided.
        """
        _engine: Optional[Engine] = db_engine
        if _engine is None and db_url is not None:
            _engine = create_postgres_engine(db_url)
        if _engine is None:
            raise ValueError("One of db_url or db_engine must be provided")

        self.db_url: Optional[Union[str, URL]] = db_url
        self.db_engine: Engine = _engine

        if id is None:
            base_seed = db_url or str(db_engine.url)  # type: ignore
            schema_suffix = db_schema if db_schema is not None else "ai"
            seed = f"{base_seed}#{schema_suffix}"
            id = generate_id(seed)

        super().__init__(
            id=id,
            session_table=session_table,
            runs_table=runs_table,
            memory_table=memory_table,
            metrics_table=metrics_table,
            component_metrics_table=component_metrics_table,
            aggregate_metrics_table=aggregate_metrics_table,
            metrics_refreshes_table=metrics_refreshes_table,
            eval_table=eval_table,
            knowledge_table=knowledge_table,
            traces_table=traces_table,
            spans_table=spans_table,
            versions_table=versions_table,
            components_table=components_table,
            component_configs_table=component_configs_table,
            component_links_table=component_links_table,
            learnings_table=learnings_table,
            schedules_table=schedules_table,
            goals_table=goals_table_argument(goals_table, products_table),
            sources_table=sources_table,
            projects_table=projects_table,
            tasks_table=tasks_table,
            schedule_runs_table=schedule_runs_table,
            job_table=job_table,
            approvals_table=approvals_table,
            auth_tokens_table=auth_tokens_table,
            service_accounts_table=service_accounts_table,
            mcp_oauth_clients_table=mcp_oauth_clients_table,
            mcp_oauth_transactions_table=mcp_oauth_transactions_table,
            mcp_oauth_codes_table=mcp_oauth_codes_table,
            mcp_oauth_refresh_tokens_table=mcp_oauth_refresh_tokens_table,
            mcp_oauth_keys_table=mcp_oauth_keys_table,
        )
        if metrics_table is not None:
            log_warning("metrics_table is deprecated; use component_metrics_table and aggregate_metrics_table.")

        self.db_schema: str = db_schema if db_schema is not None else "ai"
        self.metadata: MetaData = MetaData(schema=self.db_schema)
        self.create_schema: bool = create_schema
        # The bindings table has a foreign key to one session table, so each gets its own.
        self.sandbox_table_name: str = sandbox_table or default_sandbox_table_name(self.session_table_name)

        # Initialize database session
        self.Session: scoped_session = scoped_session(sessionmaker(bind=self.db_engine, expire_on_commit=False))

        # Deserialized history-run objects, keyed per run by the raw row text;
        # see SessionRunObjectCache for the invalidation and immutability
        # contract. Per adapter instance, so it can never serve runs across
        # databases.
        self._run_object_cache = SessionRunObjectCache()
        # Zero means never refreshed; get_metrics uses this to refresh lazily, at most once per minute.
        # stop_metrics_refresh_on_read sets it to infinity, so reads never calculate
        self._metrics_refreshed_at: float = 0.0
        # Reads warn once that the deprecated metrics table is served until a first calculate_metrics has finished
        self._deprecated_metrics_logged: bool = False
        # The days whose metrics a write could not reopen, retried by the next write
        self._metrics_days_not_reopened: Set[date] = set()

    # -- Serialization methods --
    def to_dict(self):
        """Trusted round trip only. The connection URL may contain credentials."""
        base = super().to_dict()
        base.update(
            {
                "db_url": self.db_url,
                "db_schema": self.db_schema,
                "create_schema": self.create_schema,
                "sandbox_table": self.sandbox_table_name,
                "type": "postgres",
            }
        )
        return base

    @classmethod
    def from_dict(cls, data):
        return cls(
            db_url=_serialized_url(data.get("db_url")),
            create_schema=data.get("create_schema", True),
            db_schema=data.get("db_schema"),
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
            job_table=data.get("job_table"),
            auth_tokens_table=data.get("auth_tokens_table"),
            mcp_oauth_clients_table=data.get("mcp_oauth_clients_table"),
            mcp_oauth_transactions_table=data.get("mcp_oauth_transactions_table"),
            mcp_oauth_codes_table=data.get("mcp_oauth_codes_table"),
            mcp_oauth_refresh_tokens_table=data.get("mcp_oauth_refresh_tokens_table"),
            mcp_oauth_keys_table=data.get("mcp_oauth_keys_table"),
            sandbox_table=data.get("sandbox_table"),
            approvals_table=data.get("approvals_table"),
            service_accounts_table=data.get("service_accounts_table"),
            id=data.get("id"),
        )

    def close(self) -> None:
        """Close database connections and dispose of the connection pool.

        Should be called during application shutdown to properly release
        all database connections.
        """
        if self.db_engine is not None:
            self.db_engine.dispose()

    # -- DB methods --
    def table_exists(self, table_name: str) -> bool:
        """Check if a table with the given name exists in the Postgres database.

        Args:
            table_name: Name of the table to check

        Returns:
            bool: True if the table exists in the database, False otherwise
        """
        with self.Session() as sess:
            return is_table_available(session=sess, table_name=table_name, db_schema=self.db_schema)

    def _create_all_tables(self):
        """Create all tables for the database."""
        tables_to_create = [
            # Resolve concurrent creation of the version table before any other table needs a stamp.
            (self.versions_table_name, "versions"),
            (self.session_table_name, "sessions"),
            (self.runs_table_name, "runs"),
            (self.memory_table_name, "memories"),
            (self.component_metrics_table_name, "component_metrics"),
            (self.aggregate_metrics_table_name, "aggregate_metrics"),
            (self.metrics_refreshes_table_name, "metrics_refreshes"),
            (self.eval_table_name, "evals"),
            (self.eval_suites_table_name, "eval_suites"),
            (self.knowledge_table_name, "knowledge"),
            (self.components_table_name, "components"),
            (self.component_configs_table_name, "component_configs"),
            (self.component_links_table_name, "component_links"),
            (self.learnings_table_name, "learnings"),
            (self.schedules_table_name, "schedules"),
            (self.schedule_runs_table_name, "schedule_runs"),
            (self.approvals_table_name, "approvals"),
            (self.service_accounts_table_name, "service_accounts"),
            (self.tool_results_table_name, "tool_results"),
        ]

        for table_name, table_type in tables_to_create:
            # Re-verify against the live database (one existence check each), so
            # this call still recreates tables dropped externally - including
            # tables registered only as an FK side effect of another reflection
            if not self.table_exists(table_name):
                self._invalidate_table_cache(table_name)
            # Resolve concurrent creates and continue provisioning the remaining tables.
            self._get_table_on_first_use(table_type, table_name)

    def _create_table(self, table_name: str, table_type: str) -> Table:
        """
        Create a table with the appropriate schema based on the table type.

        Supports:
        - _unique_constraints: [{"name": "...", "columns": [...]}]
        - __primary_key__: ["col1", "col2", ...]
        - __foreign_keys__: [{"columns":[...], "ref_table":"...", "ref_columns":[...]}]
        - column-level foreign_key: "logical_table.column" (resolved via _resolve_* helpers)
        """
        try:
            # Pass table names and db_schema for foreign key resolution
            table_schema = get_table_schema_definition(
                table_type,
                traces_table_name=self.trace_table_name,
                db_schema=self.db_schema,
                schedules_table_name=self.schedules_table_name,
                session_table_name=self.session_table_name,
                runs_table_name=self.runs_table_name,
            ).copy()

            # Register FK parent tables on the metadata first, so SQLAlchemy
            # can resolve the FK references at ``Table(...)`` construction.
            # Gated on this dialect's schema actually declaring a foreign key:
            # the dependency map is a cross-dialect superset.
            declares_fk = bool(table_schema.get("__foreign_keys__")) or any(
                isinstance(cfg, dict) and "foreign_key" in cfg for cfg in table_schema.values()
            )
            if declares_fk:
                registered = {t.name for t in self.metadata.tables.values()}
                for ref_type, ref_name in self._fk_dependencies(table_type):
                    if ref_name not in registered:
                        # Under _resolve_lock: resolve directly so the parent is
                        # re-registered even if a stale cache entry exists
                        self._resolve_table(
                            table_name=ref_name,
                            table_type=ref_type,
                            create_table_if_not_found=True,
                        )

            columns: List[Column] = []
            indexes: List[str] = []

            # Extract special schema keys before iterating columns
            schema_unique_constraints = table_schema.pop("_unique_constraints", [])
            schema_primary_key = table_schema.pop("__primary_key__", None)
            schema_foreign_keys = table_schema.pop("__foreign_keys__", [])
            schema_composite_indexes = table_schema.pop("__composite_indexes__", [])
            schema_partial_unique_indexes = table_schema.pop("_partial_unique_indexes", [])

            # Build columns
            for col_name, col_config in table_schema.items():
                column_args = [col_name, col_config["type"]()]
                column_kwargs: Dict[str, Any] = {}

                # Column-level PK only if no composite PK is defined
                if col_config.get("primary_key", False) and schema_primary_key is None:
                    column_kwargs["primary_key"] = True

                if "nullable" in col_config:
                    column_kwargs["nullable"] = col_config["nullable"]

                if "default" in col_config:
                    column_kwargs["default"] = col_config["default"]

                if col_config.get("index", False):
                    indexes.append(col_name)

                if col_config.get("unique", False):
                    column_kwargs["unique"] = True

                # Single-column FK
                if "foreign_key" in col_config:
                    fk_ref = self._resolve_fk_reference(col_config["foreign_key"])
                    fk_kwargs: Dict[str, Any] = {}
                    if "ondelete" in col_config:
                        fk_kwargs["ondelete"] = col_config["ondelete"]
                    column_args.append(ForeignKey(fk_ref, **fk_kwargs))

                columns.append(Column(*column_args, **column_kwargs))

            # Create the table object
            table = Table(table_name, self.metadata, *columns, schema=self.db_schema)

            # Composite PK
            if schema_primary_key is not None:
                missing = [c for c in schema_primary_key if c not in table.c]
                if missing:
                    raise ValueError(f"Composite PK references missing columns in {table_name}: {missing}")

                pk_constraint_name = f"{table_name}_pkey"
                table.append_constraint(PrimaryKeyConstraint(*schema_primary_key, name=pk_constraint_name))

            # Composite FKs
            for fk_config in schema_foreign_keys:
                fk_columns = fk_config["columns"]
                ref_table_logical = fk_config["ref_table"]
                ref_columns = fk_config["ref_columns"]

                if len(fk_columns) != len(ref_columns):
                    raise ValueError(
                        f"Composite FK in {table_name} has mismatched columns/ref_columns: {fk_columns} vs {ref_columns}"
                    )

                missing = [c for c in fk_columns if c not in table.c]
                if missing:
                    raise ValueError(f"Composite FK references missing columns in {table_name}: {missing}")

                resolved_ref_table = self._resolve_table_name(ref_table_logical)
                fk_constraint_name = f"{table_name}_{'_'.join(fk_columns)}_fkey"

                # IMPORTANT: since Table(schema=self.db_schema) is used, do NOT schema-qualify these targets.
                ref_column_strings = [f"{resolved_ref_table}.{col}" for col in ref_columns]

                table.append_constraint(
                    ForeignKeyConstraint(
                        fk_columns,
                        ref_column_strings,
                        name=fk_constraint_name,
                    )
                )

            # Multi-column unique constraints
            for constraint in schema_unique_constraints:
                constraint_name = bound_index_name(type(self).__name__, f"{table_name}_{constraint['name']}")
                constraint_columns = constraint["columns"]

                missing = [c for c in constraint_columns if c not in table.c]
                if missing:
                    raise ValueError(f"Unique constraint references missing columns in {table_name}: {missing}")

                table.append_constraint(UniqueConstraint(*constraint_columns, name=constraint_name))

            # Indexes
            for idx_col in indexes:
                if idx_col not in table.c:
                    raise ValueError(f"Index references missing column in {table_name}: {idx_col}")
                idx_name = bound_index_name(type(self).__name__, f"idx_{table_name}_{idx_col}")
                where = table_schema[idx_col].get("index_where")
                Index(idx_name, table.c[idx_col], postgresql_where=text(where) if where else None)

            # Composite indexes
            for idx_config in schema_composite_indexes:
                idx_name = f"idx_{table_name}_{'_'.join(idx_config['columns'])}"
                if table_type == "component_metrics":
                    # Named after the session table, so a long session table name would push it past 63 bytes
                    idx_name = bound_index_name(type(self).__name__, idx_name)
                idx_cols = [table.c[c] for c in idx_config["columns"]]
                Index(idx_name, *idx_cols)

            # Partial unique indexes
            for idx_config in schema_partial_unique_indexes:
                idx_columns = idx_config["columns"]
                missing = [c for c in idx_columns if c not in table.c]
                if missing:
                    raise ValueError(f"Partial unique index references missing columns in {table_name}: {missing}")

                idx_name = bound_index_name(type(self).__name__, f"{table_name}_{idx_config['name']}")
                Index(
                    idx_name,
                    *[table.c[c] for c in idx_columns],
                    unique=True,
                    postgresql_where=text(idx_config["where"]),
                )

            # Create schema if requested
            if self.create_schema:
                with self.Session() as sess, sess.begin():
                    create_schema(session=sess, db_schema=self.db_schema)

            # Create table
            table_created = False
            if not self.table_exists(table_name):
                table.create(self.db_engine, checkfirst=True)
                log_debug(f"Created table {self.db_schema}.{table_name}")
                table_created = True
            else:
                log_debug(f"Table {self.db_schema}.{table_name} already exists", log_level=2)

            # Create indexes (Postgres)
            for idx in table.indexes:
                try:
                    with self.Session() as sess:
                        exists_query = text(
                            "SELECT 1 FROM pg_indexes WHERE schemaname = :schema AND indexname = :index_name"
                        )
                        exists = (
                            sess.execute(exists_query, {"schema": self.db_schema, "index_name": idx.name}).scalar()
                            is not None
                        )
                        if exists:
                            continue

                    idx.create(self.db_engine)
                    log_debug(f"Created index: {idx.name} for table {self.db_schema}.{table_name}")

                except Exception as e:
                    log_error(f"Error creating index {idx.name}: {str(e)}")

            # Store the schema version for the created table
            if table_name != self.versions_table_name and table_created:
                latest_schema_version = MigrationManager(self).latest_schema_version
                self.upsert_schema_version(table_name=table_name, version=latest_schema_version.public)

            return table

        except Exception as e:
            # Concurrent CREATE TABLE may lose the catalog's uniqueness race.
            # The caller still receives the exception and decides whether it can
            # resolve the winner; an existing winner is not a database outage.
            cause = getattr(e, "orig", e)
            sqlstate = getattr(cause, "sqlstate", getattr(cause, "pgcode", None))
            if sqlstate in ("42P07", "23505") and self.table_exists(table_name):
                log_debug(f"Concurrent table creation: {self.db_schema}.{table_name}", log_level=2)
            else:
                # Unregister the failed Table so a retry isn't rejected as "already defined".
                self._invalidate_table_cache(table_name)
                log_error(f"Could not create table {self.db_schema}.{table_name}: {str(e)}")
            raise

    def _resolve_fk_reference(self, fk_ref: str) -> str:
        """
        Resolve a simple foreign key reference to fully qualified name.

        Accepts:
        - "logical_table.column"  -> "{schema}.{resolved_table}.{column}"
        - already-qualified refs  -> returned as-is
        """
        parts = fk_ref.split(".")
        if len(parts) == 2:
            table, column = parts
            resolved_table = self._resolve_table_name(table)
            return f"{self.db_schema}.{resolved_table}.{column}"
        return fk_ref

    def _resolve_table_name(self, logical_name: str) -> str:
        """
        Resolve logical table name to configured table name.
        """
        table_map = {
            "traces": self.trace_table_name,
            "spans": self.span_table_name,
            "sessions": self.session_table_name,
            "runs": self.runs_table_name,
            "memories": self.memory_table_name,
            "metrics": self.metrics_table_name,
            "component_metrics": self.component_metrics_table_name,
            "aggregate_metrics": self.aggregate_metrics_table_name,
            "metrics_refreshes": self.metrics_refreshes_table_name,
            "evals": self.eval_table_name,
            "knowledge": self.knowledge_table_name,
            "versions": self.versions_table_name,
            "components": self.components_table_name,
            "component_configs": self.component_configs_table_name,
            "component_links": self.component_links_table_name,
        }
        return table_map.get(logical_name, logical_name)

    def _get_table(self, table_type: str, create_table_if_not_found: Optional[bool] = False) -> Optional[Table]:
        if table_type == "transcripts":
            return self._get_or_create_table(
                table_name=self.transcripts_table_name,
                table_type="transcripts",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "sessions":
            self.session_table = self._get_or_create_table(
                table_name=self.session_table_name,
                table_type="sessions",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.session_table

        if table_type == "runs":
            self.runs_table = self._get_or_create_table(
                table_name=self.runs_table_name,
                table_type="runs",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.runs_table

        if table_type == "memories":
            self.memory_table = self._get_or_create_table(
                table_name=self.memory_table_name,
                table_type="memories",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.memory_table

        if table_type == "metrics":
            self.metrics_table = self._get_or_create_table(
                table_name=self.metrics_table_name,
                table_type="metrics",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.metrics_table

        if table_type == "component_metrics":
            self.component_metrics_table = self._get_or_create_table(
                table_name=self.component_metrics_table_name,
                table_type="component_metrics",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.component_metrics_table

        if table_type == "aggregate_metrics":
            self.aggregate_metrics_table = self._get_or_create_table(
                table_name=self.aggregate_metrics_table_name,
                table_type="aggregate_metrics",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.aggregate_metrics_table

        if table_type == "metrics_refreshes":
            self.metrics_refreshes_table = self._get_or_create_table(
                table_name=self.metrics_refreshes_table_name,
                table_type="metrics_refreshes",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.metrics_refreshes_table

        if table_type == "eval_suites":
            return self._get_or_create_table(
                table_name=self.eval_suites_table_name,
                table_type="eval_suites",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "evals":
            self.eval_table = self._get_or_create_table(
                table_name=self.eval_table_name,
                table_type="evals",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.eval_table

        if table_type == "knowledge":
            self.knowledge_table = self._get_or_create_table(
                table_name=self.knowledge_table_name,
                table_type="knowledge",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.knowledge_table

        if table_type == "versions":
            self.versions_table = self._get_or_create_table(
                table_name=self.versions_table_name,
                table_type="versions",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.versions_table

        if table_type == "traces":
            self.traces_table = self._get_or_create_table(
                table_name=self.trace_table_name,
                table_type="traces",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.traces_table

        if table_type == "spans":
            # Ensure traces table exists first (spans has FK to traces)
            if create_table_if_not_found:
                self._get_table(table_type="traces", create_table_if_not_found=True)

            self.spans_table = self._get_or_create_table(
                table_name=self.span_table_name,
                table_type="spans",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.spans_table

        if table_type == "components":
            self.component_table = self._get_or_create_table(
                table_name=self.components_table_name,
                table_type="components",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.component_table

        if table_type == "component_configs":
            self.component_configs_table = self._get_or_create_table(
                table_name=self.component_configs_table_name,
                table_type="component_configs",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.component_configs_table

        if table_type == "component_links":
            self.component_links_table = self._get_or_create_table(
                table_name=self.component_links_table_name,
                table_type="component_links",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.component_links_table
        if table_type == "learnings":
            self.learnings_table = self._get_or_create_table(
                table_name=self.learnings_table_name,
                table_type="learnings",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.learnings_table

        if table_type == "findings":
            return self._get_or_create_table(
                table_name=self.findings_table_name,
                table_type="findings",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "sources":
            return self._get_or_create_table(
                table_name=self.sources_table_name,
                table_type="sources",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "company":
            return self._get_or_create_table(
                table_name=self.company_table_name,
                table_type="company",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "goal_declarations":
            return self._get_or_create_table(
                table_name=self.goal_declarations_table_name,
                table_type=table_type,
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "goals":
            return self._get_or_create_table(
                table_name=self.goals_table_name,
                table_type="goals",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "projects":
            return self._get_or_create_table(
                table_name=self.projects_table_name,
                table_type="projects",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "tasks":
            return self._get_or_create_table(
                table_name=self.tasks_table_name,
                table_type="tasks",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "schedules":
            self.schedules_table = self._get_or_create_table(
                table_name=self.schedules_table_name,
                table_type="schedules",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.schedules_table

        if table_type == "schedule_runs":
            self.schedule_runs_table = self._get_or_create_table(
                table_name=self.schedule_runs_table_name,
                table_type="schedule_runs",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.schedule_runs_table

        if table_type == "jobs":
            self.job_table = self._get_or_create_table(
                table_name=self.job_table_name,
                table_type="jobs",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.job_table

        if table_type == "sandbox_bindings":
            self.sandbox_table = self._get_or_create_table(
                table_name=self.sandbox_table_name,
                table_type="sandbox_bindings",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.sandbox_table

        if table_type == "tool_results":
            self.tool_results_table = self._get_or_create_table(
                table_name=self.tool_results_table_name,
                table_type="tool_results",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.tool_results_table

        if table_type == "approvals":
            self.approvals_table = self._get_or_create_table(
                table_name=self.approvals_table_name,
                table_type="approvals",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.approvals_table

        if table_type == "auth_tokens":
            self.auth_tokens_table = self._get_or_create_table(
                table_name=self.auth_tokens_table_name,
                table_type="auth_tokens",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.auth_tokens_table

        if table_type == "service_accounts":
            self.service_accounts_table = self._get_or_create_table(
                table_name=self.service_accounts_table_name,
                table_type="service_accounts",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.service_accounts_table

        if table_type == "compactions":
            self.compactions_table = self._get_or_create_table(
                table_name=self.compactions_table_name,
                table_type="compactions",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.compactions_table

        if table_type in MCP_OAUTH_TABLE_NAME_ATTRS:
            return self._get_or_create_table(
                table_name=getattr(self, MCP_OAUTH_TABLE_NAME_ATTRS[table_type]),
                table_type=table_type,
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type in AUTHZ_TABLE_NAME_ATTRS:
            return self._get_or_create_table(
                table_name=getattr(self, AUTHZ_TABLE_NAME_ATTRS[table_type]),
                table_type=table_type,
                create_table_if_not_found=create_table_if_not_found,
            )

        raise ValueError(f"Unknown table type: {table_type}")

    def _resolve_table(
        self, table_name: str, table_type: str, create_table_if_not_found: Optional[bool] = False
    ) -> Optional[Table]:
        """
        Check if the table exists and is valid, else create it.

        Args:
            table_name (str): Name of the table to get or create
            table_type (str): Type of table (used to get schema definition)

        Returns:
            Optional[Table]: SQLAlchemy Table object representing the schema.
        """
        with self.Session() as sess, sess.begin():
            table_is_available = is_table_available(session=sess, table_name=table_name, db_schema=self.db_schema)

        if not table_is_available:
            if not create_table_if_not_found:
                return None
            table = self._create_table(table_name=table_name, table_type=table_type)
            self._store_resolved_table(table_type, table_name, table)
            return table

        if not is_valid_table(
            db_engine=self.db_engine,
            table_name=table_name,
            table_type=table_type,
            db_schema=self.db_schema,
        ):
            raise table_schema_mismatch_error(f"{self.db_schema}.{table_name}", table_type=table_type)

        try:
            table = Table(table_name, self.metadata, schema=self.db_schema, autoload_with=self.db_engine)
            self._store_resolved_table(table_type, table_name, table)
            return table

        except Exception as e:
            log_error(f"Error loading existing table {self.db_schema}.{table_name}: {str(e)}")
            raise

    def get_latest_schema_version(self, table_name: str):
        """Get the latest version of the database schema."""
        table = self._get_table(table_type="versions", create_table_if_not_found=True)
        if table is None:
            return "2.0.0"
        with self.Session() as sess:
            stmt = select(table)
            # Latest version for the given table
            stmt = stmt.where(table.c.table_name == table_name)
            stmt = stmt.order_by(table.c.version.desc()).limit(1)
            result = sess.execute(stmt).fetchone()
            if result is None:
                return "2.0.0"
            version_dict = dict(result._mapping)
            return version_dict.get("version") or "2.0.0"

    def upsert_schema_version(self, table_name: str, version: str) -> None:
        """Upsert the schema version into the database."""
        table = self._get_table(table_type="versions", create_table_if_not_found=True)
        if table is None:
            return
        current_datetime = datetime.now().isoformat()
        with self.Session() as sess, sess.begin():
            stmt = postgresql.insert(table).values(
                table_name=table_name,
                version=version,
                created_at=current_datetime,  # Store as ISO format string
                updated_at=current_datetime,
            )
            # Update version if table_name already exists
            stmt = stmt.on_conflict_do_update(
                index_elements=["table_name"],
                set_=dict(version=version, updated_at=current_datetime),
            )
            sess.execute(stmt)

    def cleanup_legacy_runs_column(self, force: bool = False) -> bool:
        """Drop the legacy ``runs`` column from the sessions table.

        The v3.0.0 migration intentionally leaves the legacy ``runs`` column on
        the sessions table as a backup. Once you have verified the migration
        and taken a backup, call this to reclaim the storage.

        Args:
            force: If True, drop the column even if some sessions still hold
                non-null ``runs`` content (a sign that they were not migrated).
                Defaults to False.

        Returns:
            True if the column was dropped, False if it did not exist.
        """
        with self.Session() as sess, sess.begin():
            column_exists = (
                sess.execute(
                    text(
                        "SELECT 1 FROM information_schema.columns "
                        "WHERE table_schema = :schema AND table_name = :table AND column_name = 'runs'"
                    ),
                    {"schema": self.db_schema, "table": self.session_table_name},
                ).scalar()
                is not None
            )
            if not column_exists:
                log_info(f"{self.session_table_name}.runs column does not exist, nothing to clean up")
                return False

            if not force:
                pending = (
                    sess.execute(
                        text(
                            f'SELECT COUNT(*) FROM {self.db_schema}."{self.session_table_name}" WHERE runs IS NOT NULL'
                        )
                    ).scalar()
                    or 0
                )
                if pending > 0:
                    raise RuntimeError(
                        f"Refusing to drop {self.session_table_name}.runs: {pending} session(s) still have "
                        "non-null `runs` content. Run MigrationManager(db).up() first, or pass force=True."
                    )

            log_info(f"Dropping legacy runs column from {self.session_table_name}")
            sess.execute(text(f'ALTER TABLE {self.db_schema}."{self.session_table_name}" DROP COLUMN runs'))

        self._invalidate_table_cache(self.session_table_name)
        return True

    # -- Run methods --
    def _get_session_run_rows(self, sess, runs_table: Table, session_id: str) -> List[Tuple[str, str]]:
        """(run_id, raw run_data text) for the whole session, in insertion order.

        The raw text feeds the run-object cache, which parses and rebuilds a
        run only when its text changed since the last read. The cast keeps the
        JSON column's result processor out of the way -- the whole point is to
        not parse unchanged rows.
        """
        import json

        from sqlalchemy import Text

        stmt = (
            select(runs_table.c.run_id, runs_table.c.run_data.cast(Text))
            .where(runs_table.c.session_id == session_id)
            .order_by(
                runs_table.c.run_index.asc(),
                runs_table.c.created_at.asc(),
                runs_table.c.run_id.asc(),
            )
        )
        rows = sess.execute(stmt).fetchall()
        return [(run_id, run_data if isinstance(run_data, str) else json.dumps(run_data)) for run_id, run_data in rows]

    def _get_session_runs_data(
        self, sess, runs_table: Table, session_id: str, limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Get the raw run_data dicts for the given session, in insertion order.

        When ``limit`` is set, only the most recent ``limit`` context-relevant runs
        are fetched (indexed ``ORDER BY run_index DESC LIMIT``) and returned in
        ascending (chronological) order. "Context-relevant" mirrors the pre-slice
        filtering in ``get_messages``: member sub-runs (``parent_run_id`` set) and
        terminal-skip statuses are excluded in SQL, so the DB-side last-N matches
        the in-memory history window.
        """
        if limit is not None:
            stmt = (
                select(runs_table.c.run_data)
                .where(runs_table.c.session_id == session_id)
                .where(runs_table.c.parent_run_id.is_(None))
                .where(or_(runs_table.c.status.is_(None), runs_table.c.status.notin_(HISTORY_SKIP_STATUSES)))
                .order_by(
                    runs_table.c.run_index.desc(),
                    runs_table.c.created_at.desc(),
                    runs_table.c.run_id.desc(),
                )
                .limit(limit)
            )
            rows = [row[0] for row in sess.execute(stmt).fetchall()]
            rows.reverse()
            return rows
        stmt = (
            select(runs_table.c.run_data)
            .where(runs_table.c.session_id == session_id)
            .order_by(
                runs_table.c.run_index.asc(),
                runs_table.c.created_at.asc(),
                runs_table.c.run_id.asc(),
            )
        )
        return [row[0] for row in sess.execute(stmt).fetchall()]

    def _get_sessions_runs_data(
        self, sess, runs_table: Table, session_ids: List[str]
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Get the raw run_data dicts for the given sessions, grouped by session_id."""
        if not session_ids:
            return {}
        stmt = (
            select(runs_table.c.session_id, runs_table.c.run_data)
            .where(runs_table.c.session_id.in_(session_ids))
            .order_by(runs_table.c.run_index.asc(), runs_table.c.created_at.asc())
        )
        runs_by_session: Dict[str, List[Dict[str, Any]]] = {}
        for session_id, run_data in sess.execute(stmt).fetchall():
            runs_by_session.setdefault(session_id, []).append(run_data)
        return runs_by_session

    def get_run(
        self, run_id: str, deserialize: Optional[bool] = True
    ) -> Optional[Union[RunOutput, TeamRunOutput, WorkflowRunOutput, Dict[str, Any]]]:
        """Read a single run from the runs table.

        Args:
            run_id (str): The ID of the run to read.
            deserialize (Optional[bool]): Whether to deserialize the run. Defaults to True.

        Returns:
            - When deserialize=True: RunOutput, TeamRunOutput or WorkflowRunOutput object
            - When deserialize=False: Run row dictionary
        """
        try:
            table = self._get_table(table_type="runs")
            if table is None:
                return None

            with self.Session() as sess:
                result = sess.execute(select(table).where(table.c.run_id == run_id)).fetchone()
                if result is None:
                    return None

                run_row = dict(result._mapping)

            if not deserialize:
                return run_row

            return deserialize_run(run_row.get("run_type"), run_row["run_data"])

        except Exception as e:
            log_error(f"Exception reading from runs table: {str(e)}")
            raise e

    def cancel_pending_run(
        self,
        run_id: str,
        *,
        session_id: str,
        reason: str,
        user_id: Optional[str] = None,
        expected_status: str = "PENDING",
    ) -> bool:
        """Cancel an observed Pending or Running run; concurrent status changes win."""
        from agno.db.sql.runs import cancel_pending_run_statement

        table = self._get_table(table_type="runs")
        if table is None:
            return False
        # The stored created_at, which dates the run
        statement = cancel_pending_run_statement(
            table, "postgresql", run_id, session_id, reason, user_id, expected_status
        ).returning(table.c.created_at)
        with self.Session() as sess, sess.begin():
            cancelled_run = sess.execute(statement).first()
            if cancelled_run is None:
                return False
            self._reopen_metrics_days(sess, [cancelled_run.created_at])
            return True

    def update_run_if_matches(
        self,
        run_id: str,
        session_id: str,
        expected: Dict[str, Any],
        fields: Dict[str, Any],
        user_id: Optional[str] = None,
    ) -> bool:
        """Apply ``fields`` to a stored run only while it still matches ``expected``, as one atomic step.

        ``expected`` maps "status" and dotted paths into the run's data to the values they must hold. A
        paused run is handed over to its continuation this way: a repeated or stale writer finds the run
        changed and writes nothing. Returns whether the run was updated.
        """
        from agno.db.sql.runs import apply_run_fields, run_matches

        try:
            table = self._get_table(table_type="runs")
            if table is None:
                return False
            with self.Session() as sess, sess.begin():
                row = sess.execute(
                    select(table.c.run_data, table.c.status, table.c.created_at)
                    .where(table.c.run_id == run_id, table.c.session_id == session_id)
                    .where((table.c.user_id == user_id) | table.c.user_id.is_(None))
                    .with_for_update()
                ).fetchone()
                if row is None or row[0] is None or not run_matches(dict(row[0]), row[1], expected):
                    return False
                run, status = apply_run_fields(dict(row[0]), fields)
                values: Dict[str, Any] = {"run_data": sanitize_postgres_strings(run), "updated_at": int(time.time())}
                if status is not None:
                    values["status"] = status
                sess.execute(update(table).where(table.c.run_id == run_id).values(**values))
                self._reopen_metrics_days(sess, [row[2]])
                return True
        except Exception as e:
            log_warning(f"Error conditionally updating run {run_id}: {e}")
            raise

    def upsert_run(
        self,
        run: Union[RunOutput, TeamRunOutput, WorkflowRunOutput, Dict[str, Any]],
        session_id: str,
        user_id: Optional[str] = None,
        run_index: Optional[int] = None,
    ) -> None:
        """Upsert a single run to the runs table (O(1) operation).

        This is optimized for updating existing runs (e.g., status changes in HITL
        or background mode) without re-upserting all runs in the session.

        For new runs, the run_index should be provided or will be read from run_data.
        For updates to existing runs, run_index is preserved from the original insert.

        Args:
            run: The run object or dictionary to upsert.
            session_id: The session ID this run belongs to.
            user_id: Optional user ID to associate with the run.
            run_index: Optional run index for new runs. If not provided for new runs,
                will attempt to read from run_data.

        Raises:
            ValueError: If the run has no run_id.
            Exception: If an error occurs during upsert.
        """
        try:
            runs_table = self._get_table(table_type="runs", create_table_if_not_found=True)
            if runs_table is None:
                return

            row = build_single_run_row(
                run=run,
                session_id=session_id,
                user_id=user_id,
                run_index=run_index,
            )
            row["run_data"] = sanitize_postgres_strings(row["run_data"])

            with self.Session() as sess, sess.begin():
                # A new run always lands after the session's existing rows. Callers
                # pass the run's position in the in-memory ``session.runs`` list, and
                # after runs were deleted from the front of that list the position
                # collides with, or sorts before, rows that still exist. ON CONFLICT
                # preserves the existing index, so this only affects a genuine insert.
                # Serialize same-session inserts: under READ COMMITTED two concurrent
                # max-reads can both see the same MAX and land duplicate indexes. The
                # advisory lock is transaction-scoped and keyed on session_id.
                sess.execute(
                    text("SELECT pg_advisory_xact_lock(hashtext('agno_run_index'), hashtext(:sid))"),
                    {"sid": session_id},
                )
                current_max = sess.execute(
                    select(func.max(runs_table.c.run_index)).where(runs_table.c.session_id == session_id)
                ).scalar()
                next_index = (current_max + 1) if current_max is not None else 0
                provided_index = row.get("run_index")
                row["run_index"] = next_index if provided_index is None else max(provided_index, next_index)

                stmt = postgresql.insert(runs_table).values(**row)
                stmt = stmt.on_conflict_do_update(  # type: ignore
                    index_elements=["run_id"],
                    set_=dict(
                        status=stmt.excluded.status,
                        run_data=stmt.excluded.run_data,
                        user_id=stmt.excluded.user_id,
                        parent_run_id=stmt.excluded.parent_run_id,
                        updated_at=stmt.excluded.updated_at,
                        # Preserve a non-null run_index; only fill it in for a legacy row
                        # that was stored as NULL (COALESCE keeps the existing value if set).
                        run_index=func.coalesce(runs_table.c.run_index, stmt.excluded.run_index),
                    ),
                ).returning(runs_table.c.created_at)
                # The stored created_at, which a resumed run keeps
                created_at: int = sess.execute(stmt).scalar_one()
                self._reopen_metrics_days(sess, [created_at])

        except Exception as e:
            log_error(f"Exception upserting run to runs table: {str(e)}")
            raise e

    def _query_run_history(self, allowed: Dict[str, List[str]], request: "HistoryQuery") -> Dict[str, Any]:
        from agno.db.sql.history import query_history

        runs = self._get_table(table_type="runs")
        sessions = self._get_table(table_type="sessions")
        if runs is None or sessions is None:
            raise LookupError("Run storage is unavailable")
        with self.db_engine.connect() as connection:
            return query_history(connection, runs, sessions, allowed, request)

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
        """Get all runs matching the given filters.

        Args:
            session_id (Optional[str]): The ID of the session to filter by.
            user_id (Optional[str]): The ID of the user to filter by.
            agent_id (Optional[str]): The ID of the agent to filter by.
            team_id (Optional[str]): The ID of the team to filter by.
            workflow_id (Optional[str]): The ID of the workflow to filter by.
            status (Optional[RunStatus]): The run status to filter by.
            limit (Optional[int]): The maximum number of runs to return.
            page (Optional[int]): The page number to return.
            sort_by (Optional[str]): The field to sort by. Defaults to run_index when filtering by session.
            sort_order (Optional[str]): The sort order.
            deserialize (Optional[bool]): Whether to deserialize the runs. Defaults to True.

        Returns:
            - When deserialize=True: List of run output objects
            - When deserialize=False: Tuple of (run row dictionaries, total count)
        """
        validate_pagination(limit, page)
        try:
            table = self._get_table(table_type="runs")
            if table is None:
                return [] if deserialize else ([], 0)

            with self.Session() as sess:
                stmt = select(table)
                if session_id is not None:
                    stmt = stmt.where(table.c.session_id == session_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                if workflow_id is not None:
                    stmt = stmt.where(table.c.workflow_id == workflow_id)
                if status is not None:
                    status_value = status.value if isinstance(status, RunStatus) else status
                    stmt = stmt.where(table.c.status == status_value)

                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = sess.execute(count_stmt).scalar() or 0

                if sort_by is not None:
                    stmt = apply_sorting(stmt, table, sort_by, sort_order)
                else:
                    stmt = stmt.order_by(table.c.run_index.asc(), table.c.created_at.asc())

                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                records = sess.execute(stmt).fetchall()
                run_rows = [dict(record._mapping) for record in records]

            if not deserialize:
                return run_rows, total_count

            return [deserialize_run(row.get("run_type"), row["run_data"]) for row in run_rows]

        except Exception as e:
            log_error(f"Exception reading from runs table: {str(e)}")
            raise e

    def _scrub_run_ids_from_legacy_blob(self, run_ids: List[str], sess: Any, sessions_table: Any) -> bool:
        """Remove ``run_ids`` from every session row's legacy ``runs`` JSONB column.

        Partial-migration state: the v3 migration copied runs into the runs table
        but kept the legacy blob as a backup, and ``merge_runs_table_with_legacy_blob``
        still reads it. Runs inside the caller's transaction so the row delete and
        the scrub commit together or not at all; a fully migrated DB (no ``runs``
        column) is a no-op. ``sessions_table`` is resolved by the caller before
        the transaction opens, because ``_get_table`` uses the same scoped session.

        Returns True if any legacy blob held one of ``run_ids``.
        """
        if not run_ids or sessions_table is None or "runs" not in sessions_table.c:
            return False
        # Quote through the dialect so mixed-case schema or table names resolve; run_ids are bound params.
        table_ref = sess.get_bind().dialect.identifier_preparer.format_table(sessions_table)
        stmt = text(
            f"""
            UPDATE {table_ref}
            SET runs = COALESCE(
                (SELECT jsonb_agg(elem)
                 FROM jsonb_array_elements(runs) elem
                 WHERE elem->>'run_id' <> ALL(:ids)),
                '[]'::jsonb
            )
            WHERE runs IS NOT NULL
              AND jsonb_typeof(runs) = 'array'
              AND EXISTS (
                  SELECT 1 FROM jsonb_array_elements(runs) elem
                  WHERE elem->>'run_id' = ANY(:ids)
              )
            """
        )
        result = sess.execute(stmt, {"ids": list(run_ids)})
        return (result.rowcount or 0) > 0

    def delete_run(self, run_id: str) -> bool:
        """Delete a single run from the runs table.

        Also scrubs it from the legacy ``runs`` blob in the same transaction, so a
        partially migrated session cannot resurrect it on the next read.

        Args:
            run_id (str): The ID of the run to delete.

        Returns:
            bool: True if the run was removed from the runs table or a legacy blob, False otherwise.
        """
        try:
            table = self._get_table(table_type="runs")
            sessions_table = self._get_table(table_type="sessions")
            with self.Session() as sess, sess.begin():
                deleted = False
                if table is not None:
                    result = sess.execute(table.delete().where(table.c.run_id == run_id))
                    deleted = result.rowcount > 0
                scrubbed = self._scrub_run_ids_from_legacy_blob([run_id], sess, sessions_table)
            return deleted or scrubbed
        except Exception as e:
            if is_foreign_key_violation(e):
                # The sandbox bindings table references the run a turn holds; the run stays
                # until that turn ends, or until its session is deleted.
                log_warning(f"Run {run_id} was not deleted: an active sandbox turn still holds it")
                return False
            log_error(f"Error deleting run: {str(e)}")
            raise e

    def delete_runs(self, run_ids: List[str]) -> None:
        """Delete all given runs from the runs table.

        Also scrubs them from the legacy ``runs`` blob in the same transaction, so a
        partially migrated session cannot resurrect them on the next read.

        Args:
            run_ids (List[str]): The IDs of the runs to delete.
        """
        try:
            table = self._get_table(table_type="runs")
            sessions_table = self._get_table(table_type="sessions")
            with self.Session() as sess, sess.begin():
                if table is not None:
                    result = sess.execute(table.delete().where(table.c.run_id.in_(run_ids)))
                    log_debug(f"Successfully deleted {result.rowcount} runs")
                self._scrub_run_ids_from_legacy_blob(list(run_ids), sess, sessions_table)
        except Exception as e:
            if is_foreign_key_violation(e):
                # One statement, so none of the runs were deleted.
                log_warning("Runs were not deleted: an active sandbox turn still holds one of them")
                return
            log_error(f"Error deleting runs: {str(e)}")
            raise e

    # -- Session methods --
    def reassign_session_owner(self, session_id: str, *, previous_user_id: str, user_id: Optional[str]) -> bool:
        """Transfer only an idle session with the observed owner, without rewriting history."""
        table = self._get_table(table_type="sessions")
        runs = self._get_table(table_type="runs")
        if table is None or runs is None:
            return False
        active = select(runs.c.run_id).where(
            runs.c.session_id == session_id, runs.c.status.in_(["PENDING", "RUNNING", "PAUSED"])
        )
        statement = (
            table.update()
            .where(table.c.session_id == session_id, table.c.user_id == previous_user_id, ~active.exists())
            .values(user_id=user_id, updated_at=int(time.time()))
            .returning(table.c.created_at)
        )
        with self.Session() as sess, sess.begin():
            reassigned_session = sess.execute(statement).first()
            if reassigned_session is None:
                return False
            self._reopen_metrics_days(sess, [reassigned_session.created_at])
            return True

    def delete_session(self, session_id: str, user_id: Optional[str] = None) -> bool:
        """
        Delete a session from the database.

        Args:
            session_id (str): ID of the session to delete
            user_id (Optional[str]): User ID to filter by. Defaults to None.

        Returns:
            bool: True if the session was deleted, False otherwise.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = self._get_table(table_type="sessions")
            if table is None:
                return False
            runs_table = self._get_table(table_type="runs")
            transcripts_table = self._get_table(table_type="transcripts")
            compactions_table = self._get_table(table_type="compactions")

            with self.Session() as sess, sess.begin():
                sandbox_leftovers = self._collect_sandbox_leftovers(sess, [session_id])
                delete_stmt = table.delete().where(table.c.session_id == session_id)
                if user_id is not None:
                    delete_stmt = delete_stmt.where(table.c.user_id == user_id)
                result = sess.execute(delete_stmt)

                if result.rowcount == 0:
                    log_debug(f"No session found to delete with session_id: {session_id} in table {table.name}")
                    return False

                # Also delete the runs belonging to the session
                if runs_table is not None:
                    sess.execute(runs_table.delete().where(runs_table.c.session_id == session_id))
                # And external-agent transcripts, which also hold the conversation verbatim.
                if transcripts_table is not None:
                    sess.execute(transcripts_table.delete().where(transcripts_table.c.agno_session_id == session_id))
                # And its compaction records. They hold the folded transcript verbatim, and are
                # found by session id - left behind, a session recreated under the same id would
                # inherit the old fold and offer the agent a search over the deleted conversation.
                if compactions_table is not None:
                    sess.execute(compactions_table.delete().where(compactions_table.c.session_id == session_id))

                log_debug(f"Successfully deleted session with session_id: {session_id} in table {table.name}")

            # Cascade offloaded tool results after the session delete commits.
            self._cascade_tool_results([session_id])
            self._release_sandbox_leftovers(sandbox_leftovers)
            # A deleted session's deserialized history must not stay resident.
            self._run_object_cache.drop_session(session_id)
            return True

        except Exception as e:
            log_error(f"Error deleting session: {str(e)}")
            raise e

    def delete_sessions(self, session_ids: List[str], user_id: Optional[str] = None) -> None:
        """Delete all given sessions from the database.
        Can handle multiple session types in the same run.

        Args:
            session_ids (List[str]): The IDs of the sessions to delete.
            user_id (Optional[str]): User ID to filter by. Defaults to None.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = self._get_table(table_type="sessions")
            if table is None:
                return
            runs_table = self._get_table(table_type="runs")
            transcripts_table = self._get_table(table_type="transcripts")
            compactions_table = self._get_table(table_type="compactions")

            with self.Session() as sess, sess.begin():
                # The ids a user_id-scoped delete is allowed to touch. The
                # cascade below removes stored payloads, which no filter on the
                # sessions table would stop it from doing for another user's
                # session id.
                select_stmt = select(table.c.session_id).where(table.c.session_id.in_(session_ids))
                if user_id is not None:
                    select_stmt = select_stmt.where(table.c.user_id == user_id)
                deletable_ids = [row[0] for row in sess.execute(select_stmt)]
                # Stored payloads are cascaded only for sessions this delete
                # was allowed to remove. An unscoped delete has no other user
                # to protect, so it also cleans up after a session whose row
                # is already gone.
                cascade_ids = session_ids if user_id is None else deletable_ids
                sandbox_leftovers = self._collect_sandbox_leftovers(sess, deletable_ids)

                delete_stmt = table.delete().where(table.c.session_id.in_(deletable_ids))
                result = sess.execute(delete_stmt)

                # Also delete the runs belonging to the sessions
                if runs_table is not None:
                    runs_delete_stmt = runs_table.delete().where(runs_table.c.session_id.in_(session_ids))
                    if user_id is not None:
                        runs_delete_stmt = runs_delete_stmt.where(runs_table.c.user_id == user_id)
                    sess.execute(runs_delete_stmt)
                # And external-agent transcripts, which also hold the conversation verbatim.
                if transcripts_table is not None:
                    sess.execute(transcripts_table.delete().where(transcripts_table.c.agno_session_id.in_(cascade_ids)))

                # And their compaction records. They hold the folded transcript verbatim, and are
                # found by session id - left behind, a session recreated under the same id would
                # inherit the old fold and offer the agent a search over the deleted conversation.
                # Scoped like the tool-result cascade: only sessions this delete was allowed to remove.
                if compactions_table is not None:
                    sess.execute(compactions_table.delete().where(compactions_table.c.session_id.in_(cascade_ids)))

            log_debug(f"Successfully deleted {result.rowcount} sessions")

            # Cascade offloaded tool results after the session delete commits.
            self._cascade_tool_results(cascade_ids)
            self._release_sandbox_leftovers(sandbox_leftovers)
            for deleted_id in cascade_ids:
                self._run_object_cache.drop_session(deleted_id)

        except Exception as e:
            log_error(f"Error deleting sessions: {str(e)}")
            raise e

    def _collect_sandbox_leftovers(self, sess: Any, session_ids: List[str]) -> List[Any]:
        """Read what deleting these sessions would orphan in a sandbox, before the cascade drops their bindings.

        A savepoint keeps a failed read from rolling back the delete itself.
        """
        collected = []
        for coordinator in list(getattr(self, "sandbox_coordinators", None) or []):
            try:
                with sess.begin_nested():
                    collected.append(
                        (coordinator, coordinator.collect_deleted_sessions(sess.connection(), session_ids))
                    )
            except Exception as e:
                log_warning(f"Could not read sandbox resources of deleted sessions: {e}")
        return collected

    @staticmethod
    def _release_sandbox_leftovers(collected: List[Any]) -> None:
        """Remove deleted sessions' sandbox computers and checkpoints, after the delete commits."""
        for coordinator, leftovers in collected:
            if not leftovers:
                continue
            try:
                coordinator.release_deleted_sessions(leftovers)
            except Exception as e:
                log_warning(f"Could not remove sandbox resources of deleted sessions: {e}")

    def _cascade_tool_results(self, session_ids: List[str]) -> None:
        """Cascade result offloading on session delete: read the index rows,
        delete their payloads, then the index rows.

        Best-effort and outside the session delete, so a cascade failure can
        never poison or roll back the delete itself. Payloads are removed by
        the exact (namespace, path) of each index row, through the
        filesystems result stores registered on this db, or from the AgentFS
        table at its defaults when no store registered.
        """
        try:
            table = self._get_table(table_type="tool_results")
            if table is None:
                return
            with self.Session() as sess:
                rows = sess.execute(
                    select(table.c.result_id, table.c.namespace, table.c.path).where(
                        table.c.session_id.in_(session_ids)
                    )
                ).fetchall()
            if not rows:
                return
            # Payloads are removed through every filesystem a store on this db
            # registered, and from the default payload table as well: a fresh
            # process has no registrations, and the exact (namespace, path)
            # delete cannot touch anything but these rows. A row whose payload
            # was found nowhere is reported; its bytes live in a filesystem
            # this process cannot reach.
            removed = set()
            filesystems = list(getattr(self, "tool_result_filesystems", []) or [])
            if filesystems:
                from agno.fs import FileSystem

                for _, namespace, path in rows:
                    for fs in filesystems:
                        try:
                            if FileSystem(backend=fs.backend, namespace=str(namespace)).delete(str(path)):
                                removed.add((str(namespace), str(path)))
                        except Exception as e:
                            log_warning(f"Tool-result payload delete failed for {namespace}/{path}: {e}")
            with self.Session() as sess, sess.begin():
                if self._default_payload_table_exists(sess):
                    for _, namespace, path in rows:
                        if (str(namespace), str(path)) in removed:
                            continue
                        result = sess.execute(
                            text(f"DELETE FROM {self._default_payload_table()} WHERE namespace = :ns AND path = :p"),
                            {"ns": str(namespace), "p": str(path)},
                        )
                        if result.rowcount:
                            removed.add((str(namespace), str(path)))
            missing = [
                f"{namespace}/{path}" for _, namespace, path in rows if (str(namespace), str(path)) not in removed
            ]
            if missing:
                log_warning(
                    f"Tool-result cascade removed {len(rows) - len(missing)} of {len(rows)} payloads; "
                    f"{len(missing)} live in a filesystem this process has no store for: {missing[:3]}"
                )
            result_ids = [str(row[0]) for row in rows]
            for start in range(0, len(result_ids), 500):
                with self.Session() as sess, sess.begin():
                    sess.execute(table.delete().where(table.c.result_id.in_(result_ids[start : start + 500])))
        except Exception as e:
            log_warning(f"Tool-result cascade on session delete failed: {e}")

    @staticmethod
    def _default_payload_table() -> str:
        return '"fs".agno_fs'

    @staticmethod
    def _default_payload_table_exists(sess: Any) -> bool:
        return sess.execute(text("SELECT to_regclass('fs.agno_fs')")).scalar() is not None

    # -- Tool Results (result offloading index) --

    def upsert_tool_result(self, row: Dict[str, Any]) -> None:
        table = self._get_table(table_type="tool_results", create_table_if_not_found=True)
        if table is None:
            raise ValueError(f"Could not create table: {self.tool_results_table_name}")
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = pg_insert(table).values(**row)
        update_columns = {key: stmt.excluded[key] for key in row.keys() if key != "result_id"}
        stmt = stmt.on_conflict_do_update(index_elements=["result_id"], set_=update_columns)
        with self.Session() as sess, sess.begin():
            sess.execute(stmt)

    def get_tool_result(self, result_id: str) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="tool_results")
        if table is None:
            return None
        with self.Session() as sess:
            row = sess.execute(select(table).where(table.c.result_id == result_id)).fetchone()
            return dict(row._mapping) if row is not None else None

    def get_tool_results_for_session(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        table = self._get_table(table_type="tool_results")
        if table is None:
            return []
        stmt = (
            select(table).where(table.c.session_id == session_id).order_by(table.c.created_at.desc(), table.c.result_id)
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        with self.Session() as sess:
            return [dict(row._mapping) for row in sess.execute(stmt).fetchall()]

    def delete_tool_results(self, result_ids: List[str]) -> int:
        if not result_ids:
            return 0
        table = self._get_table(table_type="tool_results")
        if table is None:
            return 0
        with self.Session() as sess, sess.begin():
            result = sess.execute(table.delete().where(table.c.result_id.in_(result_ids)))
        return result.rowcount or 0

    def get_expired_tool_results(self, now: int) -> List[Dict[str, Any]]:
        table = self._get_table(table_type="tool_results")
        if table is None:
            return []
        stmt = select(table).where(table.c.expires_at.is_not(None)).where(table.c.expires_at <= now)
        with self.Session() as sess:
            return [dict(row._mapping) for row in sess.execute(stmt).fetchall()]

    # --- Compactions ---

    def upsert_compaction(self, row: Dict[str, Any]) -> None:
        """Insert one compaction record.

        Records are immutable facts about a single fold, so a conflicting id means
        the same record is being written twice; the insert is a no-op rather than
        an update.
        """
        table = self._get_table(table_type="compactions", create_table_if_not_found=True)
        if table is None:
            raise ValueError(f"Could not create table: {self.compactions_table_name}")
        from sqlalchemy.dialects.postgresql import insert as _insert

        stmt = _insert(table).values(**row).on_conflict_do_nothing(index_elements=["compaction_id"])
        with self.Session() as sess, sess.begin():
            sess.execute(stmt)

    def get_compaction(self, compaction_id: str) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="compactions")
        if table is None:
            return None
        with self.Session() as sess:
            row = sess.execute(select(table).where(table.c.compaction_id == compaction_id)).fetchone()
            return dict(row._mapping) if row is not None else None

    def get_compactions_for_session(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        table = self._get_table(table_type="compactions")
        if table is None:
            return []
        stmt = select(table).where(table.c.session_id == session_id).order_by(table.c.created_at.desc())
        if limit is not None:
            stmt = stmt.limit(limit)
        with self.Session() as sess:
            return [dict(r._mapping) for r in sess.execute(stmt).fetchall()]

    def delete_compactions_for_session(self, session_id: str) -> int:
        table = self._get_table(table_type="compactions")
        if table is None:
            return 0
        with self.Session() as sess, sess.begin():
            result = sess.execute(table.delete().where(table.c.session_id == session_id))
            return result.rowcount or 0

    def search_compactions(
        self, session_id: str, query: Union[str, Sequence[str]], limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Records whose archived transcript contains ``query`` - or any of several terms - newest first.

        A substring match, scoped to one session so a search can never reach another conversation's
        history. Several terms are one query, so every fold matching any of them is a candidate.
        """
        table = self._get_table(table_type="compactions")
        terms = [query] if isinstance(query, str) else list(query)
        terms = [term for term in terms if term]
        if table is None or not terms:
            return []
        stmt = (
            select(table)
            .where(table.c.session_id == session_id)
            .where(or_(*(table.c.archived_messages.ilike(f"%{term}%") for term in terms)))
            .order_by(table.c.created_at.desc())
            .limit(limit)
        )
        with self.Session() as sess:
            return [dict(r._mapping) for r in sess.execute(stmt).fetchall()]

    def get_session(
        self,
        session_id: str,
        session_type: Optional[SessionType] = None,
        user_id: Optional[str] = None,
        deserialize: Optional[bool] = True,
        runs_limit: Optional[int] = None,
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        """
        Read a session from the database.

        Args:
            session_id (str): ID of the session to read.
            session_type (SessionType): Type of session to get.
            user_id (Optional[str]): User ID to filter by. Defaults to None.
            deserialize (Optional[bool]): Whether to deserialize the session. Defaults to True.
            runs_limit (Optional[int]): If set, attach only the most recent ``runs_limit``
                runs instead of the full history. For a fully-migrated session this is an
                indexed ``ORDER BY run_index DESC LIMIT`` query; for a session that still
                carries a legacy ``runs`` blob it falls back to a full load + merge, then
                slices, so no history is ever lost.

        Returns:
            Union[Session, Dict[str, Any], None]:
                - When deserialize=True: Session object
                - When deserialize=False: Session dictionary

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            table = self._get_table(table_type="sessions")
            if table is None:
                return None
            runs_table = self._get_table(table_type="runs")

            with self.Session() as sess:
                stmt = select(table).where(table.c.session_id == session_id)

                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)

                result = sess.execute(stmt).fetchone()
                if result is None:
                    return None

                session = dict(result._mapping)

                # Attach the runs stored in the runs table, merged with any runs still
                # sitting in the legacy `runs` column (so partially-migrated sessions
                # don't silently lose history).
                legacy_runs = session.get("runs")
                run_rows: Optional[List[Tuple[str, str]]] = None
                if runs_table is not None and runs_limit is not None and not legacy_runs:
                    # Fully migrated: push "most recent N" down to the DB (indexed).
                    session["runs"] = self._get_session_runs_data(
                        sess=sess, runs_table=runs_table, session_id=session_id, limit=runs_limit
                    )
                elif (
                    runs_table is not None
                    and not legacy_runs
                    and deserialize
                    and session.get("session_type") == SessionType.AGENT.value
                    and (session_type is None or session_type == SessionType.AGENT)
                ):
                    # Fully-migrated agent session on the per-turn path: fetch
                    # the rows raw and serve run objects from the cache instead
                    # of rebuilding every run on every read.
                    run_rows = self._get_session_run_rows(sess=sess, runs_table=runs_table, session_id=session_id)
                    session["runs"] = None
                elif runs_table is not None:
                    # Full load + merge. Also the un-migrated fallback: the legacy blob
                    # holds the whole history in one column, so "last N" can't be pushed
                    # to SQL — load all, merge, then filter+slice to match the migrated path.
                    runs_data = self._get_session_runs_data(sess=sess, runs_table=runs_table, session_id=session_id)
                    merged = merge_runs_table_with_legacy_blob(runs_data, legacy_runs)
                    if runs_limit is not None:
                        merged = filter_context_runs(merged)[-runs_limit:]
                    session["runs"] = merged
                elif runs_limit is not None:
                    # No runs table yet (fully un-migrated): filter+slice the legacy blob.
                    merged = merge_runs_table_with_legacy_blob([], legacy_runs)
                    session["runs"] = filter_context_runs(merged)[-runs_limit:]

            if not deserialize:
                return session

            if run_rows is not None:
                session_obj = deserialize_session(session_type, session)
                session_obj.runs = self._run_object_cache.runs_from_rows(session_id, run_rows)  # type: ignore[union-attr]
                return session_obj
            return deserialize_session(session_type, session)

        except Exception as e:
            log_error(f"Exception reading from session table: {str(e)}")
            raise e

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
        filter_expr: Optional[Dict[str, Any]] = None,
    ) -> Union[List[Session], Tuple[List[Dict[str, Any]], int]]:
        """
        Get all sessions in the given table. Can filter by user_id and component_id.

        Pass ``include_runs=False`` to skip attaching each session's run history —
        a large, usually-unnecessary read for list views. The runs are untouched
        in storage; a single ``get_session`` still returns them. Defaults to True
        to preserve existing behavior.

        Args:
            session_type (Optional[SessionType]): The type of session to get.
            user_id (Optional[str]): The ID of the user to filter by.
            component_id (Optional[str]): The ID of the agent / workflow to filter by.
            start_timestamp (Optional[int]): The start timestamp to filter by.
            end_timestamp (Optional[int]): The end timestamp to filter by.
            session_name (Optional[str]): The name of the session to filter by.
            limit (Optional[int]): The maximum number of sessions to return. Defaults to None.
            page (Optional[int]): The page number to return. Defaults to None.
            sort_by (Optional[str]): The field to sort by. Defaults to None.
            sort_order (Optional[str]): The sort order. Defaults to None.
            deserialize (Optional[bool]): Whether to deserialize the sessions. Defaults to True.

        Returns:
            Union[List[Session], Tuple[List[Dict], int]]:
                - When deserialize=True: List of Session objects
                - When deserialize=False: Tuple of (session dictionaries, total count)

        Raises:
            Exception: If an error occurs during retrieval.
        """
        from agno.db.session_filters import normalize_session_filter, session_filter_to_sqlalchemy

        filter_expr = normalize_session_filter(filter_expr)
        validate_pagination(limit, page)
        try:
            table = self._get_table(table_type="sessions")
            if table is None:
                return [] if deserialize else ([], 0)
            runs_table = self._get_table(table_type="runs")

            with self.Session() as sess, sess.begin():
                stmt = select(table)

                if filter_expr is not None:
                    stmt = stmt.where(session_filter_to_sqlalchemy(filter_expr, table))

                # Filtering
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if component_id is not None:
                    if session_type == SessionType.AGENT:
                        stmt = stmt.where(table.c.agent_id == component_id)
                    elif session_type == SessionType.TEAM:
                        stmt = stmt.where(table.c.team_id == component_id)
                    elif session_type == SessionType.WORKFLOW:
                        stmt = stmt.where(table.c.workflow_id == component_id)
                    elif session_type is None:
                        stmt = stmt.where(
                            (table.c.agent_id == component_id)
                            | (table.c.team_id == component_id)
                            | (table.c.workflow_id == component_id)
                        )
                if start_timestamp is not None:
                    stmt = stmt.where(table.c.created_at >= start_timestamp)
                if end_timestamp is not None:
                    stmt = stmt.where(table.c.created_at <= end_timestamp)
                if session_name is not None:
                    stmt = stmt.where(
                        func.coalesce(table.c.session_data["session_name"].astext, "").ilike(f"%{session_name}%")
                    )
                if session_type is not None:
                    session_type_value = session_type.value if isinstance(session_type, SessionType) else session_type
                    stmt = stmt.where(table.c.session_type == session_type_value)

                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = sess.execute(count_stmt).scalar() or 0

                # Sorting
                stmt = apply_sorting(stmt, table, sort_by, sort_order)

                # Paginating
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                records = sess.execute(stmt).fetchall()
                if records is None:
                    return [], 0

                session = [dict(record._mapping) for record in records]

                # Attach the runs stored in the runs table. If a session has no rows in the
                # runs table, fall back to its legacy `runs` column content, if any.
                if include_runs and runs_table is not None:
                    runs_by_session = self._get_sessions_runs_data(
                        sess=sess, runs_table=runs_table, session_ids=[s["session_id"] for s in session]
                    )
                    for s in session:
                        runs_data = runs_by_session.get(s["session_id"], [])
                        s["runs"] = merge_runs_table_with_legacy_blob(runs_data, s.get("runs"))
                elif not include_runs:
                    # List views don't need run history; leave it unattached (storage untouched).
                    for s in session:
                        s["runs"] = None

                if not deserialize:
                    return session, total_count

            return deserialize_sessions(session_type, session)

        except Exception as e:
            log_error(f"Exception reading from session table: {str(e)}")
            raise e

    def rename_session(
        self,
        session_id: str,
        session_type: Optional[SessionType],
        session_name: str,
        user_id: Optional[str] = None,
        deserialize: Optional[bool] = True,
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        """
        Rename a session in the database.

        Args:
            session_id (str): The ID of the session to rename.
            session_type (Optional[SessionType]): The type of session to rename. Defaults to None.
            session_name (str): The new name for the session.
            user_id (Optional[str]): User ID to filter by. Defaults to None.
            deserialize (Optional[bool]): Whether to deserialize the session. Defaults to True.

        Returns:
            Optional[Union[Session, Dict[str, Any]]]:
                - When deserialize=True: Session object
                - When deserialize=False: Session dictionary

        Raises:
            Exception: If an error occurs during renaming.
        """
        try:
            table = self._get_table(table_type="sessions")
            if table is None:
                return None
            runs_table = self._get_table(table_type="runs")

            with self.Session() as sess, sess.begin():
                # Sanitize session_name to remove null bytes
                sanitized_session_name = sanitize_postgres_string(session_name)
                stmt = (
                    update(table)
                    .where(table.c.session_id == session_id)
                    .values(session_data=_session_data_with_name(table.c.session_data, sanitized_session_name))
                    .returning(*table.c)
                )
                if session_type is not None:
                    stmt = stmt.where(table.c.session_type == session_type.value)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = sess.execute(stmt)
                row = result.fetchone()
                if not row:
                    return None

                session = dict(row._mapping)

                # Attach the runs stored in the runs table, merged with any runs still
                # sitting in the legacy `runs` column (so partially-migrated sessions
                # don't silently lose history).
                if runs_table is not None:
                    runs_data = self._get_session_runs_data(sess=sess, runs_table=runs_table, session_id=session_id)
                    session["runs"] = merge_runs_table_with_legacy_blob(runs_data, session.get("runs"))

            log_debug(f"Renamed session with id '{session_id}' to '{session_name}'")

            if not deserialize:
                return session

            return deserialize_session(session_type, session)

        except Exception as e:
            log_error(f"Exception renaming session: {str(e)}")
            raise e

    def upsert_session(
        self, session: Session, deserialize: Optional[bool] = True
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        """
        Insert or update the session row.

        Runs are persisted independently via ``upsert_run()`` — this method does
        not touch the ``agno_runs`` table. Callers that want to write the full
        session (row + runs) should iterate ``upsert_run`` over ``session.runs``
        themselves.

        Args:
            session (Session): The session data to upsert.
            deserialize (Optional[bool]): Whether to deserialize the session. Defaults to True.

        Returns:
            Optional[Union[Session, Dict[str, Any]]]:
                - When deserialize=True: Session object
                - When deserialize=False: Session dictionary

        Raises:
            Exception: If an error occurs during upsert.
        """
        try:
            table = self._get_table(table_type="sessions", create_table_if_not_found=True)
            if table is None:
                return None

            session_dict = session.to_dict(include_runs=False)
            # Sanitize JSON/dict fields to remove null bytes from nested strings
            if session_dict.get("agent_data"):
                session_dict["agent_data"] = sanitize_postgres_strings(session_dict["agent_data"])
            if session_dict.get("team_data"):
                session_dict["team_data"] = sanitize_postgres_strings(session_dict["team_data"])
            if session_dict.get("workflow_data"):
                session_dict["workflow_data"] = sanitize_postgres_strings(session_dict["workflow_data"])
            if session_dict.get("session_data"):
                session_dict["session_data"] = sanitize_postgres_strings(session_dict["session_data"])
            if session_dict.get("summary"):
                session_dict["summary"] = sanitize_postgres_strings(session_dict["summary"])
            if session_dict.get("metadata"):
                session_dict["metadata"] = sanitize_postgres_strings(session_dict["metadata"])

            if isinstance(session, AgentSession):
                values = dict(
                    session_type=SessionType.AGENT.value,
                    agent_id=session_dict.get("agent_id"),
                    user_id=session_dict.get("user_id"),
                    agent_data=session_dict.get("agent_data"),
                    session_data=session_dict.get("session_data"),
                    summary=session_dict.get("summary"),
                    metadata=session_dict.get("metadata"),
                )
            elif isinstance(session, TeamSession):
                values = dict(
                    session_type=SessionType.TEAM.value,
                    team_id=session_dict.get("team_id"),
                    user_id=session_dict.get("user_id"),
                    team_data=session_dict.get("team_data"),
                    session_data=session_dict.get("session_data"),
                    summary=session_dict.get("summary"),
                    metadata=session_dict.get("metadata"),
                )
            elif isinstance(session, WorkflowSession):
                values = dict(
                    session_type=SessionType.WORKFLOW.value,
                    workflow_id=session_dict.get("workflow_id"),
                    user_id=session_dict.get("user_id"),
                    workflow_data=session_dict.get("workflow_data"),
                    session_data=session_dict.get("session_data"),
                    summary=session_dict.get("summary"),
                    metadata=session_dict.get("metadata"),
                )
            else:
                raise ValueError(f"Invalid session type: {session.session_type}")

            update_values = {k: v for k, v in values.items() if k != "session_type"}
            # The legacy `runs` column is intentionally left untouched here. Runs now
            # live in the runs table; the legacy column stays as a frozen backup and is
            # only reclaimed by the explicit cleanup_legacy_runs_column() helper. Nulling
            # it on write would lose history for sessions not yet migrated to the runs table.

            with self.Session() as sess, sess.begin():
                reopen_session_ids = self._get_metrics_reopen_session_ids(
                    sess,
                    table,
                    [
                        {
                            "session_id": session_dict.get("session_id"),
                            "created_at": session_dict.get("created_at"),
                            **values,
                        }
                    ],
                )
                stmt = postgresql.insert(table).values(
                    session_id=session_dict.get("session_id"),
                    created_at=session_dict.get("created_at"),
                    updated_at=session_dict.get("created_at"),
                    **values,
                )
                stmt = stmt.on_conflict_do_update(  # type: ignore
                    index_elements=["session_id"],
                    set_=dict(updated_at=int(time.time()), **update_values),
                    where=(table.c.user_id == session_dict.get("user_id")) | (table.c.user_id.is_(None)),
                ).returning(table)
                result = sess.execute(stmt)
                row = result.fetchone()
                if row is None:
                    return None
                session_dict = dict(row._mapping)
                if session_dict["session_id"] in reopen_session_ids:
                    self._reopen_metrics_days(sess, [session_dict["created_at"]])

            if not deserialize:
                session_dict["runs"] = [run if isinstance(run, dict) else run.to_dict() for run in session.runs or []]
                return session_dict

            session_dict.pop("runs", None)
            upserted_session = deserialize_session(None, session_dict)
            upserted_session.runs = session.runs  # type: ignore[union-attr]
            return upserted_session

        except Exception as e:
            log_error(f"Exception upserting into sessions table: {str(e)}")
            raise e

    def upsert_sessions(
        self, sessions: List[Session], deserialize: Optional[bool] = True, preserve_updated_at: bool = False
    ) -> List[Union[Session, Dict[str, Any]]]:
        """
        Bulk insert or update multiple sessions.

        Args:
            sessions (List[Session]): The list of session data to upsert.
            deserialize (Optional[bool]): Whether to deserialize the sessions. Defaults to True.
            preserve_updated_at (bool): If True, preserve the updated_at from the session object.

        Returns:
            List[Union[Session, Dict[str, Any]]]: List of upserted sessions

        Raises:
            Exception: If an error occurs during bulk upsert.
        """
        try:
            if not sessions:
                return []

            table = self._get_table(table_type="sessions", create_table_if_not_found=True)
            if table is None:
                return []

            # Group sessions by type for better handling
            agent_sessions = [s for s in sessions if isinstance(s, AgentSession)]
            team_sessions = [s for s in sessions if isinstance(s, TeamSession)]
            workflow_sessions = [s for s in sessions if isinstance(s, WorkflowSession)]

            sessions_by_id: Dict[str, Session] = {s.session_id: s for s in sessions}

            def _attach_runs(session_dict: Dict[str, Any]) -> Dict[str, Any]:
                original_session = sessions_by_id.get(session_dict.get("session_id"))  # type: ignore[arg-type]
                session_dict["runs"] = [
                    run if isinstance(run, dict) else run.to_dict()
                    for run in (original_session.runs if original_session else None) or []
                ]
                return session_dict

            results: List[Union[Session, Dict[str, Any]]] = []

            # Bulk upsert agent sessions
            if agent_sessions:
                session_records = []
                for agent_session in agent_sessions:
                    session_dict = agent_session.to_dict(include_runs=False)
                    # Sanitize JSON/dict fields to remove null bytes from nested strings
                    if session_dict.get("agent_data"):
                        session_dict["agent_data"] = sanitize_postgres_strings(session_dict["agent_data"])
                    if session_dict.get("session_data"):
                        session_dict["session_data"] = sanitize_postgres_strings(session_dict["session_data"])
                    if session_dict.get("summary"):
                        session_dict["summary"] = sanitize_postgres_strings(session_dict["summary"])
                    if session_dict.get("metadata"):
                        session_dict["metadata"] = sanitize_postgres_strings(session_dict["metadata"])

                    # Use preserved updated_at if flag is set (even if None), otherwise use current time
                    updated_at = session_dict.get("updated_at") if preserve_updated_at else int(time.time())
                    session_records.append(
                        {
                            "session_id": session_dict.get("session_id"),
                            "session_type": SessionType.AGENT.value,
                            "agent_id": session_dict.get("agent_id"),
                            "user_id": session_dict.get("user_id"),
                            "agent_data": session_dict.get("agent_data"),
                            "session_data": session_dict.get("session_data"),
                            "summary": session_dict.get("summary"),
                            "metadata": session_dict.get("metadata"),
                            "created_at": session_dict.get("created_at"),
                            "updated_at": updated_at,
                        }
                    )

                with self.Session() as sess, sess.begin():
                    stmt: Any = postgresql.insert(table)
                    update_columns = {
                        col.name: stmt.excluded[col.name]
                        for col in table.columns
                        if col.name not in ["id", "session_id", "created_at", "runs"]
                    }
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["session_id"],
                        set_=update_columns,
                        where=(table.c.user_id == stmt.excluded.user_id) | (table.c.user_id.is_(None)),
                    ).returning(table)

                    reopen_session_ids = self._get_metrics_reopen_session_ids(sess, table, session_records)
                    result = sess.execute(stmt, session_records)
                    rows = result.fetchall()
                    # The stored created_at, which a session keeps
                    self._reopen_metrics_days(
                        sess,
                        [
                            row._mapping["created_at"]
                            for row in rows
                            if row._mapping["session_id"] in reopen_session_ids
                        ],
                    )

                for row in rows:
                    session_dict = dict(row._mapping)
                    if deserialize:
                        deserialized_agent_session = AgentSession.from_dict(_attach_runs(session_dict))
                        if deserialized_agent_session is None:
                            continue
                        results.append(deserialized_agent_session)
                    else:
                        results.append(_attach_runs(session_dict))

            # Bulk upsert team sessions
            if team_sessions:
                session_records = []
                for team_session in team_sessions:
                    session_dict = team_session.to_dict(include_runs=False)
                    # Sanitize JSON/dict fields to remove null bytes from nested strings
                    if session_dict.get("team_data"):
                        session_dict["team_data"] = sanitize_postgres_strings(session_dict["team_data"])
                    if session_dict.get("session_data"):
                        session_dict["session_data"] = sanitize_postgres_strings(session_dict["session_data"])
                    if session_dict.get("summary"):
                        session_dict["summary"] = sanitize_postgres_strings(session_dict["summary"])
                    if session_dict.get("metadata"):
                        session_dict["metadata"] = sanitize_postgres_strings(session_dict["metadata"])

                    # Use preserved updated_at if flag is set (even if None), otherwise use current time
                    updated_at = session_dict.get("updated_at") if preserve_updated_at else int(time.time())
                    session_records.append(
                        {
                            "session_id": session_dict.get("session_id"),
                            "session_type": SessionType.TEAM.value,
                            "team_id": session_dict.get("team_id"),
                            "user_id": session_dict.get("user_id"),
                            "team_data": session_dict.get("team_data"),
                            "session_data": session_dict.get("session_data"),
                            "summary": session_dict.get("summary"),
                            "metadata": session_dict.get("metadata"),
                            "created_at": session_dict.get("created_at"),
                            "updated_at": updated_at,
                        }
                    )

                with self.Session() as sess, sess.begin():
                    stmt = postgresql.insert(table)
                    update_columns = {
                        col.name: stmt.excluded[col.name]
                        for col in table.columns
                        if col.name not in ["id", "session_id", "created_at", "runs"]
                    }
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["session_id"],
                        set_=update_columns,
                        where=(table.c.user_id == stmt.excluded.user_id) | (table.c.user_id.is_(None)),
                    ).returning(table)

                    reopen_session_ids = self._get_metrics_reopen_session_ids(sess, table, session_records)
                    result = sess.execute(stmt, session_records)
                    rows = result.fetchall()
                    # The stored created_at, which a session keeps
                    self._reopen_metrics_days(
                        sess,
                        [
                            row._mapping["created_at"]
                            for row in rows
                            if row._mapping["session_id"] in reopen_session_ids
                        ],
                    )

                for row in rows:
                    session_dict = dict(row._mapping)
                    if deserialize:
                        deserialized_team_session = TeamSession.from_dict(_attach_runs(session_dict))
                        if deserialized_team_session is None:
                            continue
                        results.append(deserialized_team_session)
                    else:
                        results.append(_attach_runs(session_dict))

            # Bulk upsert workflow sessions
            if workflow_sessions:
                session_records = []
                for workflow_session in workflow_sessions:
                    session_dict = workflow_session.to_dict(include_runs=False)
                    # Sanitize JSON/dict fields to remove null bytes from nested strings
                    if session_dict.get("workflow_data"):
                        session_dict["workflow_data"] = sanitize_postgres_strings(session_dict["workflow_data"])
                    if session_dict.get("session_data"):
                        session_dict["session_data"] = sanitize_postgres_strings(session_dict["session_data"])
                    if session_dict.get("summary"):
                        session_dict["summary"] = sanitize_postgres_strings(session_dict["summary"])
                    if session_dict.get("metadata"):
                        session_dict["metadata"] = sanitize_postgres_strings(session_dict["metadata"])

                    # Use preserved updated_at if flag is set (even if None), otherwise use current time
                    updated_at = session_dict.get("updated_at") if preserve_updated_at else int(time.time())
                    session_records.append(
                        {
                            "session_id": session_dict.get("session_id"),
                            "session_type": SessionType.WORKFLOW.value,
                            "workflow_id": session_dict.get("workflow_id"),
                            "user_id": session_dict.get("user_id"),
                            "workflow_data": session_dict.get("workflow_data"),
                            "session_data": session_dict.get("session_data"),
                            "summary": session_dict.get("summary"),
                            "metadata": session_dict.get("metadata"),
                            "created_at": session_dict.get("created_at"),
                            "updated_at": updated_at,
                        }
                    )

                with self.Session() as sess, sess.begin():
                    stmt = postgresql.insert(table)
                    update_columns = {
                        col.name: stmt.excluded[col.name]
                        for col in table.columns
                        if col.name not in ["id", "session_id", "created_at", "runs"]
                    }
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["session_id"],
                        set_=update_columns,
                        where=(table.c.user_id == stmt.excluded.user_id) | (table.c.user_id.is_(None)),
                    ).returning(table)

                    reopen_session_ids = self._get_metrics_reopen_session_ids(sess, table, session_records)
                    result = sess.execute(stmt, session_records)
                    rows = result.fetchall()
                    # The stored created_at, which a session keeps
                    self._reopen_metrics_days(
                        sess,
                        [
                            row._mapping["created_at"]
                            for row in rows
                            if row._mapping["session_id"] in reopen_session_ids
                        ],
                    )

                for row in rows:
                    session_dict = dict(row._mapping)
                    if deserialize:
                        deserialized_workflow_session = WorkflowSession.from_dict(_attach_runs(session_dict))
                        if deserialized_workflow_session is None:
                            continue
                        results.append(deserialized_workflow_session)
                    else:
                        results.append(_attach_runs(session_dict))

            return results

        except Exception as e:
            log_error(f"Exception bulk upserting sessions: {str(e)}")
            return []

    # -- Memory methods --
    def delete_user_memory(self, memory_id: str, user_id: Optional[str] = None):
        """Delete a user memory from the database.

        Args:
            memory_id (str): The ID of the memory to delete.
            user_id (Optional[str]): The ID of the user to filter by. Defaults to None.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = self._get_table(table_type="memories")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                delete_stmt = table.delete().where(table.c.memory_id == memory_id)

                if user_id is not None:
                    delete_stmt = delete_stmt.where(table.c.user_id == user_id)

                result = sess.execute(delete_stmt)

                success = result.rowcount > 0
                if success:
                    log_debug(f"Successfully deleted user memory id: {memory_id}")
                else:
                    log_debug(f"No user memory found with id: {memory_id}")

        except Exception as e:
            log_error(f"Error deleting user memory: {str(e)}")
            raise e

    def delete_user_memories(self, memory_ids: List[str], user_id: Optional[str] = None) -> None:
        """Delete user memories from the database.

        Args:
            memory_ids (List[str]): The IDs of the memories to delete.
            user_id (Optional[str]): The ID of the user to filter by. Defaults to None.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = self._get_table(table_type="memories")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                delete_stmt = table.delete().where(table.c.memory_id.in_(memory_ids))

                if user_id is not None:
                    delete_stmt = delete_stmt.where(table.c.user_id == user_id)

                result = sess.execute(delete_stmt)

                if result.rowcount == 0:
                    log_debug(f"No user memories found with ids: {memory_ids}")
                else:
                    log_debug(f"Successfully deleted {result.rowcount} user memories")

        except Exception as e:
            log_error(f"Error deleting user memories: {str(e)}")
            raise e

    def get_all_memory_topics(self, user_id: Optional[str] = None) -> List[str]:
        """Get all memory topics from the database.

        Args:
            user_id (Optional[str]): The ID of the user to filter by.

        Returns:
            List[str]: List of memory topics.
        """
        try:
            table = self._get_table(table_type="memories")
            if table is None:
                return []

            with self.Session() as sess, sess.begin():
                # Filter out NULL topics and ensure topics is an array before extracting elements
                # jsonb_typeof returns 'array' for JSONB arrays
                conditions = [
                    table.c.topics.is_not(None),
                    func.jsonb_typeof(table.c.topics) == "array",
                ]
                if user_id is not None:
                    conditions.append(table.c.user_id == user_id)

                try:
                    # jsonb_array_elements_text is a set-returning function that must be used with select_from
                    stmt = select(func.jsonb_array_elements_text(table.c.topics).label("topic"))
                    stmt = stmt.select_from(table)
                    stmt = stmt.where(and_(*conditions))
                    result = sess.execute(stmt).fetchall()
                except ProgrammingError:
                    # Retrying with json_array_elements_text. This works in older versions,
                    # where the topics column was of type JSON instead of JSONB
                    # For JSON (not JSONB), we use json_typeof
                    json_conditions = [
                        table.c.topics.is_not(None),
                        func.json_typeof(table.c.topics) == "array",
                    ]
                    if user_id is not None:
                        json_conditions.append(table.c.user_id == user_id)
                    stmt = select(func.json_array_elements_text(table.c.topics).label("topic"))
                    stmt = stmt.select_from(table)
                    stmt = stmt.where(and_(*json_conditions))
                    result = sess.execute(stmt).fetchall()

                # Extract topics from records - each record is a Row with a 'topic' attribute
                topics = [record.topic for record in result if record.topic is not None]
                return list(set(topics))

        except Exception as e:
            log_error(f"Exception reading from memory table: {str(e)}")
            return []

    def get_user_memory(
        self, memory_id: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[UserMemory, Dict[str, Any]]]:
        """Get a memory from the database.

        Args:
            memory_id (str): The ID of the memory to get.
            deserialize (Optional[bool]): Whether to deserialize the memory. Defaults to True.
            user_id (Optional[str]): The ID of the user to filter by. Defaults to None.

        Returns:
            Union[UserMemory, Dict[str, Any], None]:
                - When deserialize=True: UserMemory object
                - When deserialize=False: UserMemory dictionary

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            table = self._get_table(table_type="memories")
            if table is None:
                return None

            with self.Session() as sess, sess.begin():
                stmt = select(table).where(table.c.memory_id == memory_id)

                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)

                result = sess.execute(stmt).fetchone()
                if not result:
                    return None

                memory_raw = dict(result._mapping)
                if not deserialize:
                    return memory_raw

            return UserMemory.from_dict(memory_raw)

        except Exception as e:
            log_error(f"Exception reading from memory table: {str(e)}")
            raise e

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
        """Get all memories from the database as UserMemory objects.

        Args:
            user_id (Optional[str]): The ID of the user to filter by.
            agent_id (Optional[str]): The ID of the agent to filter by.
            team_id (Optional[str]): The ID of the team to filter by.
            topics (Optional[List[str]]): The topics to filter by.
            search_content (Optional[str]): The content to search for.
            limit (Optional[int]): The maximum number of memories to return.
            page (Optional[int]): The page number.
            sort_by (Optional[str]): The column to sort by.
            sort_order (Optional[str]): The order to sort by.
            deserialize (Optional[bool]): Whether to deserialize the memories. Defaults to True.


        Returns:
            Union[List[UserMemory], Tuple[List[Dict[str, Any]], int]]:
                - When deserialize=True: List of UserMemory objects
                - When deserialize=False: Tuple of (memory dictionaries, total count)

        Raises:
            Exception: If an error occurs during retrieval.
        """
        validate_pagination(limit, page)
        try:
            table = self._get_table(table_type="memories")
            if table is None:
                return [] if deserialize else ([], 0)

            with self.Session() as sess, sess.begin():
                stmt = select(table)
                # Filtering
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                if topics is not None:
                    for topic in topics:
                        stmt = stmt.where(func.cast(table.c.topics, String).like(f'%"{topic}"%'))
                if search_content is not None:
                    stmt = stmt.where(func.cast(table.c.memory, postgresql.TEXT).ilike(f"%{search_content}%"))

                # Get total count after applying filtering
                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = sess.execute(count_stmt).scalar()

                # Sorting
                stmt = apply_sorting(stmt, table, sort_by, sort_order)

                # Paginating
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = sess.execute(stmt).fetchall()
                if not result:
                    return [] if deserialize else ([], 0)

                memories_raw = [record._mapping for record in result]
                if not deserialize:
                    return memories_raw, total_count

            return [UserMemory.from_dict(record) for record in memories_raw]

        except Exception as e:
            log_error(f"Exception reading from memory table: {str(e)}")
            raise e

    def clear_memories(self) -> None:
        """Delete all memories from the database.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = self._get_table(table_type="memories")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                sess.execute(table.delete())

        except Exception as e:
            log_error(f"Exception deleting all memories: {str(e)}")
            raise e

    def get_user_memory_stats(
        self, limit: Optional[int] = None, page: Optional[int] = None, user_id: Optional[str] = None
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Get user memories stats.

        Args:
            limit (Optional[int]): The maximum number of user stats to return.
            page (Optional[int]): The page number.
            user_id (Optional[str]): User ID for filtering.

        Returns:
            Tuple[List[Dict[str, Any]], int]: A list of dictionaries containing user stats and total count.

        Example:
        (
            [
                {
                    "user_id": "123",
                    "total_memories": 10,
                    "last_memory_updated_at": 1714560000,
                },
            ],
            total_count: 1,
        )
        """
        validate_pagination(limit, page)
        try:
            table = self._get_table(table_type="memories")
            if table is None:
                return [], 0

            with self.Session() as sess, sess.begin():
                stmt = select(
                    table.c.user_id,
                    func.count(table.c.memory_id).label("total_memories"),
                    func.max(table.c.updated_at).label("last_memory_updated_at"),
                )
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                else:
                    stmt = stmt.where(table.c.user_id.is_not(None))
                stmt = stmt.group_by(table.c.user_id)
                stmt = stmt.order_by(func.max(table.c.updated_at).desc())

                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = sess.execute(count_stmt).scalar()

                # Pagination
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = sess.execute(stmt).fetchall()
                if not result:
                    return [], 0

                return [
                    {
                        "user_id": record.user_id,  # type: ignore
                        "total_memories": record.total_memories,
                        "last_memory_updated_at": record.last_memory_updated_at,
                    }
                    for record in result
                ], total_count

        except Exception as e:
            log_error(f"Exception getting user memory stats: {str(e)}")
            raise e

    def upsert_user_memory(
        self, memory: UserMemory, deserialize: Optional[bool] = True
    ) -> Optional[Union[UserMemory, Dict[str, Any]]]:
        """Upsert a user memory in the database.

        Args:
            memory (UserMemory): The user memory to upsert.
            deserialize (Optional[bool]): Whether to deserialize the memory. Defaults to True.

        Returns:
            Optional[Union[UserMemory, Dict[str, Any]]]:
                - When deserialize=True: UserMemory object
                - When deserialize=False: UserMemory dictionary

        Raises:
            Exception: If an error occurs during upsert.
        """
        try:
            table = self._get_table(table_type="memories", create_table_if_not_found=True)
            if table is None:
                return None

            # Sanitize string fields to remove null bytes (PostgreSQL doesn't allow them)
            sanitized_input = sanitize_postgres_string(memory.input)
            sanitized_feedback = sanitize_postgres_string(memory.feedback)

            with self.Session() as sess, sess.begin():
                if memory.memory_id is None:
                    memory.memory_id = str(uuid4())

                current_time = int(time.time())

                stmt = postgresql.insert(table).values(
                    memory_id=memory.memory_id,
                    memory=memory.memory,
                    input=sanitized_input,
                    user_id=memory.user_id,
                    agent_id=memory.agent_id,
                    team_id=memory.team_id,
                    topics=memory.topics,
                    feedback=sanitized_feedback,
                    created_at=memory.created_at,
                    updated_at=memory.updated_at
                    if memory.updated_at is not None
                    else (memory.created_at if memory.created_at is not None else current_time),
                )
                stmt = stmt.on_conflict_do_update(  # type: ignore
                    index_elements=["memory_id"],
                    set_=dict(
                        memory=memory.memory,
                        topics=memory.topics,
                        input=sanitized_input,
                        agent_id=memory.agent_id,
                        team_id=memory.team_id,
                        feedback=sanitized_feedback,
                        updated_at=current_time,
                        # Preserve created_at on update - don't overwrite existing value
                        created_at=table.c.created_at,
                    ),
                ).returning(table)

                result = sess.execute(stmt)
                row = result.fetchone()

            memory_raw = dict(row._mapping)

            if not memory_raw or not deserialize:
                return memory_raw

            return UserMemory.from_dict(memory_raw)

        except Exception as e:
            log_error(f"Exception upserting user memory: {str(e)}")
            raise e

    def upsert_memories(
        self, memories: List[UserMemory], deserialize: Optional[bool] = True, preserve_updated_at: bool = False
    ) -> List[Union[UserMemory, Dict[str, Any]]]:
        """
        Bulk insert or update multiple memories in the database for improved performance.

        Args:
            memories (List[UserMemory]): The list of memories to upsert.
            deserialize (Optional[bool]): Whether to deserialize the memories. Defaults to True.
            preserve_updated_at (bool): If True, preserve the updated_at from the memory object.
                                       If False (default), set updated_at to current time.

        Returns:
            List[Union[UserMemory, Dict[str, Any]]]: List of upserted memories

        Raises:
            Exception: If an error occurs during bulk upsert.
        """
        try:
            if not memories:
                return []

            table = self._get_table(table_type="memories", create_table_if_not_found=True)
            if table is None:
                return []

            # Prepare memory records for bulk insert
            memory_records = []
            current_time = int(time.time())

            for memory in memories:
                if memory.memory_id is None:
                    memory.memory_id = str(uuid4())

                # Use preserved updated_at if flag is set (even if None), otherwise use current time
                updated_at = memory.updated_at if preserve_updated_at else current_time

                # Sanitize string fields to remove null bytes (PostgreSQL doesn't allow them)
                sanitized_input = sanitize_postgres_string(memory.input)
                sanitized_feedback = sanitize_postgres_string(memory.feedback)

                memory_records.append(
                    {
                        "memory_id": memory.memory_id,
                        "memory": memory.memory,
                        "input": sanitized_input,
                        "user_id": memory.user_id,
                        "agent_id": memory.agent_id,
                        "team_id": memory.team_id,
                        "topics": memory.topics,
                        "feedback": sanitized_feedback,
                        "created_at": memory.created_at,
                        "updated_at": updated_at,
                    }
                )

            results: List[Union[UserMemory, Dict[str, Any]]] = []

            with self.Session() as sess, sess.begin():
                insert_stmt = postgresql.insert(table)
                update_columns = {
                    col.name: insert_stmt.excluded[col.name]
                    for col in table.columns
                    if col.name not in ["memory_id", "created_at"]  # Don't update primary key or created_at
                }
                stmt = insert_stmt.on_conflict_do_update(index_elements=["memory_id"], set_=update_columns).returning(
                    table
                )

                result = sess.execute(stmt, memory_records)
                for row in result.fetchall():
                    memory_dict = dict(row._mapping)
                    if deserialize:
                        deserialized_memory = UserMemory.from_dict(memory_dict)
                        if deserialized_memory is None:
                            continue
                        results.append(deserialized_memory)
                    else:
                        results.append(memory_dict)

            return results

        except Exception as e:
            log_error(f"Exception bulk upserting memories: {str(e)}")
            return []

    # -- Metrics methods --
    def _reopen_metrics_days(self, sess: Any, created_ats: Sequence[Optional[int]]) -> None:
        """Reopen the metrics of each day a write changed, in the write's transaction, so the next calculation
        rebuilds it. A day it could not reopen is retried by the next write.

        Args:
            sess (Any): The session of the write.
            created_ats (Sequence[Optional[int]]): The stored created_at of each run or session the write changed.
        """
        # Sorted, so two writers reopening the same days lock them in the same order
        days = sorted(
            {day for created_at in created_ats if (day := metrics_day_to_reopen(created_at)) is not None}
            | self._metrics_days_not_reopened
        )
        if not days:
            return
        try:
            with sess.begin_nested():
                # Looked up only when a day reopens, the table loaded on the write's own connection: a lookup
                # through another session would not run in the write's transaction. None when no day was calculated yet
                aggregate_metrics_table = self._get_cached_table("aggregate_metrics", self.aggregate_metrics_table_name)
                if aggregate_metrics_table is None:
                    if not is_table_available(
                        session=sess, table_name=self.aggregate_metrics_table_name, db_schema=self.db_schema
                    ):
                        self._metrics_days_not_reopened.clear()
                        return
                    if not is_valid_table(
                        db_engine=self.db_engine,
                        table_name=self.aggregate_metrics_table_name,
                        table_type="aggregate_metrics",
                        db_schema=self.db_schema,
                    ):
                        raise table_schema_mismatch_error(
                            f"{self.db_schema}.{self.aggregate_metrics_table_name}", table_type="aggregate_metrics"
                        )
                    with self._resolve_lock:
                        aggregate_metrics_table = Table(
                            self.aggregate_metrics_table_name,
                            self.metadata,
                            schema=self.db_schema,
                            autoload_with=sess.connection(),
                        )
                        self._store_resolved_table(
                            "aggregate_metrics", self.aggregate_metrics_table_name, aggregate_metrics_table
                        )
                for day in days:
                    reopen_metrics_day(session=sess, table=aggregate_metrics_table, day=day)
            self._metrics_days_not_reopened.difference_update(days)
        except Exception as e:
            self._metrics_days_not_reopened.update(days)
            log_warning(
                f"Could not reopen the metrics of {', '.join(str(day) for day in days)}: {database_error_message(e)}"
            )

    def _get_metrics_reopen_session_ids(
        self, sess: Any, table: Table, session_records: List[Dict[str, Any]]
    ) -> Set[str]:
        """Get the id of each session the given rows add, move to another owner or component, or give other
        compaction metrics."""
        written_session_ids = [record["session_id"] for record in session_records]
        stored_sessions: Dict[str, Any] = {}
        for start in range(0, len(written_session_ids), METRICS_IN_LIST_LIMIT):
            stored_stmt = select(
                table.c.session_id,
                table.c.user_id,
                table.c.agent_id,
                table.c.team_id,
                table.c.workflow_id,
                table.c.created_at,
                table.c.session_data["compaction_metrics"].label("compaction_metrics"),
            ).where(table.c.session_id.in_(written_session_ids[start : start + METRICS_IN_LIST_LIMIT]))
            stored_sessions.update((row.session_id, row) for row in sess.execute(stored_stmt).fetchall())
        session_ids: Set[str] = set()
        for record in session_records:
            stored_session = stored_sessions.get(record["session_id"])
            if (
                stored_session is None
                or any(
                    record[column] != getattr(stored_session, column)
                    for column in ["user_id", "agent_id", "team_id", "workflow_id"]
                    if column in record
                )
                or (
                    "session_data" in record
                    and (record["session_data"] if isinstance(record["session_data"], dict) else {}).get(
                        "compaction_metrics"
                    )
                    != stored_session.compaction_metrics
                )
            ):
                session_ids.add(record["session_id"])
        return session_ids

    def _get_table_on_first_use(self, table_type: str, table_name: str) -> Optional[Table]:
        """Create a table on first use, or resolve it if another process created it concurrently."""
        try:
            return self._get_table(table_type=table_type, create_table_if_not_found=True)
        except Exception as exc:
            # Another replica may have completed the first-time DDL meanwhile.
            cause = getattr(exc, "orig", exc)
            sqlstate = getattr(cause, "sqlstate", getattr(cause, "pgcode", None))
            if sqlstate not in ("42P07", "23505") or not self.table_exists(table_name):
                raise
            self._invalidate_table_cache(table_name)
            return self._get_table(table_type=table_type)

    def _get_metrics_refresh_row(self, refreshes_table: Table) -> Tuple[Optional[Dict[str, Any]], int]:
        """Get the row of the metrics refreshes table, and the locked_at at or before which its lock is stale, by the
        database's clock."""
        stale_lock_threshold = _db_epoch() - METRICS_LOCK_SECONDS
        with self.Session() as sess:
            row = (
                sess.execute(
                    select(refreshes_table, stale_lock_threshold.label("stale_lock_threshold")).where(
                        refreshes_table.c.id == METRICS_REFRESH_ID
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                # Before the first refresh there is no lock to judge stale
                return None, 0
        refresh_row = dict(row)
        return refresh_row, refresh_row.pop("stale_lock_threshold")

    def _claim_metrics_refresh(self, refreshes_table: Table, worker_id: str) -> Optional[Dict[str, Any]]:
        """Claim the row of the metrics refreshes table, so one process calculates metrics at a time.

        Args:
            refreshes_table (Table): The metrics refreshes table.
            worker_id (str): The id of this calculation, which heartbeats and releases the claim.

        Returns:
            Optional[Dict[str, Any]]: The claimed row, with when the last calculation finished and its fingerprint.
                None when another process holds it.
        """
        now = _db_epoch()
        try:
            with self.Session() as sess, sess.begin():
                # The holder's calculation keeps the row locked while it writes a day, so this returns instead of
                # waiting for it
                sess.execute(text("SET LOCAL lock_timeout = '1s'"))
                # One statement, so two processes never both find the row free
                stmt = postgresql.insert(refreshes_table).values(
                    id=METRICS_REFRESH_ID, locked_by=worker_id, locked_at=now, started_at=now, status="running"
                )
                stmt = stmt.on_conflict_do_update(  # type: ignore
                    index_elements=["id"],
                    set_=dict(locked_by=worker_id, locked_at=now, started_at=now, status="running", error=None),
                    # A stale lock is taken over: the process that held it stopped
                    where=or_(
                        refreshes_table.c.locked_by.is_(None),
                        refreshes_table.c.locked_at <= now - METRICS_LOCK_SECONDS,
                    ),
                ).returning(*refreshes_table.c)
                row = sess.execute(stmt).fetchone()
                return dict(row._mapping) if row is not None else None
        except DBAPIError as exc:
            if not is_lock_not_available(exc):
                raise
            return None

    def _mark_metrics_refresh_rebuild(self, refreshes_table: Table) -> bool:
        """Write a mark no fingerprint equals on the row of the metrics refreshes table, so the next calculation
        rebuilds yesterday and today. False when a calculation kept the row locked through every try."""
        for _ in range(3):
            try:
                with self.Session() as sess, sess.begin():
                    # A calculation keeps the row locked while it writes a day, and lets it go between days
                    sess.execute(text("SET LOCAL lock_timeout = '1s'"))
                    sess.execute(
                        update(refreshes_table)
                        .where(refreshes_table.c.id == METRICS_REFRESH_ID)
                        .values(fingerprint=["rebuild", uuid4().hex])
                    )
                return True
            except DBAPIError as exc:
                if not is_lock_not_available(exc):
                    raise
        return False

    def _heartbeat_metrics_refresh(self, sess: Any, refreshes_table: Table, worker_id: str) -> bool:
        """Refresh locked_at for this worker's metrics refresh. False when another process took it over."""
        result = sess.execute(
            update(refreshes_table)
            .where(refreshes_table.c.id == METRICS_REFRESH_ID, refreshes_table.c.locked_by == worker_id)
            .values(locked_at=_db_clock_epoch())
        )
        return result.rowcount > 0

    def _release_metrics_refresh(
        self,
        refreshes_table: Table,
        worker_id: Optional[str],
        error: Optional[str] = None,
        fingerprint: Optional[List[Any]] = None,
        stopped: bool = False,
        claimed_fingerprint: Optional[List[Any]] = None,
    ) -> None:
        """Release the row of the metrics refreshes table: completed, with the fingerprint, without an error, failed
        with one, and as the last completed refresh left it when the calculation stopped.

        Args:
            refreshes_table (Table): The metrics refreshes table.
            worker_id (Optional[str]): The id of the calculation that claimed the row. None writes the row only while
                no process holds it, and creates it before any refresh.
            error (Optional[str]): The error the calculation failed with. None when it completed.
            fingerprint (Optional[List[Any]]): The fingerprint of yesterday and today, stored once it completed.
            stopped (bool): Whether the calculation stopped before it finished.
            claimed_fingerprint (Optional[List[Any]]): The fingerprint of the claimed row. A rebuild that marked
                another one since keeps its mark.
        """
        values: Dict[str, Any] = {"locked_by": None, "locked_at": None}
        if stopped:
            # The days it did not reach stay open for the next calculation; a first one that stopped has none to show
            values.update(
                status=case((refreshes_table.c.finished_at.is_not(None), "completed"), else_="failed"),
                error=case((refreshes_table.c.finished_at.is_not(None), None), else_=METRICS_STOPPED_ERROR),
            )
        elif error is None:
            values.update(status="completed", error=None, finished_at=_db_epoch())
            # A rebuild that marked the fingerprint after the claim keeps its mark, so the next calculation rebuilds
            # yesterday and today. No fingerprint is stored as NULL, which a claim of NULL compares equal to
            values["fingerprint"] = case(
                (
                    refreshes_table.c.fingerprint.is_distinct_from(claimed_fingerprint),
                    refreshes_table.c.fingerprint,
                ),
                else_=null() if fingerprint is None else literal(fingerprint, refreshes_table.c.fingerprint.type),
            )
        else:
            values.update(status="failed", error=error)
        try:
            with self.Session() as sess, sess.begin():
                if worker_id is None:
                    # Before any refresh there is no row to update
                    sess.execute(
                        postgresql.insert(refreshes_table)
                        .values(id=METRICS_REFRESH_ID, started_at=_db_epoch(), status="failed", error=error)
                        .on_conflict_do_update(
                            index_elements=["id"], set_=values, where=refreshes_table.c.locked_by.is_(None)
                        )
                    )
                else:
                    sess.execute(
                        update(refreshes_table)
                        .where(refreshes_table.c.id == METRICS_REFRESH_ID, refreshes_table.c.locked_by == worker_id)
                        .values(**values)
                    )
        except Exception as e:
            log_debug(f"Error releasing metrics refresh: {e}")

    def _get_metrics_fingerprint(
        self, sess: Any, sessions_table: Table, runs_table: Optional[Table], yesterday: date
    ) -> Optional[List[Any]]:
        """Get the count and update times of the sessions and runs of yesterday and today. None while one of them was
        updated in the current second, which a second update in that same second would leave unchanged."""
        start_timestamp = int(datetime.combine(yesterday, datetime.min.time()).replace(tzinfo=timezone.utc).timestamp())
        current_time = int(time.time())
        fingerprint: List[Any] = [yesterday.isoformat()]
        for source_table in [sessions_table, runs_table]:
            if source_table is None:
                continue
            count, total_updated_at, latest_updated_at = sess.execute(
                select(func.count(), func.sum(source_table.c.updated_at), func.max(source_table.c.updated_at)).where(
                    source_table.c.created_at >= start_timestamp
                )
            ).one()
            if latest_updated_at is not None and latest_updated_at >= current_time:
                return None
            fingerprint.extend([count, int(total_updated_at or 0)])
        return fingerprint

    def _get_metrics_dates_to_calculate(
        self,
        aggregate_metrics_table: Table,
        sessions_table: Table,
        runs_table: Optional[Table],
        refresh_row: Dict[str, Any],
        rebuild_from: Optional[date] = None,
    ) -> Tuple[List[date], Optional[List[Any]]]:
        """Get the days whose metrics a calculation rebuilds, and the fingerprint of yesterday and today.

        Args:
            aggregate_metrics_table (Table): The aggregate metrics table.
            sessions_table (Table): The sessions table.
            runs_table (Optional[Table]): The runs table.
            refresh_row (Dict[str, Any]): The row of the metrics refreshes table, from _claim_metrics_refresh.
            rebuild_from (Optional[date]): The first day of a rebuild.

        Returns:
            Tuple[List[date], Optional[List[Any]]]: The days, oldest first, and the fingerprint to keep on the row of
                the metrics refreshes table.
        """
        today = datetime.now(timezone.utc).date()
        yesterday = today - timedelta(days=1)
        dates_to_process: Set[date] = set()
        with self.Session() as sess:
            fingerprint = self._get_metrics_fingerprint(sess, sessions_table, runs_table, yesterday)
            first_calculation = refresh_row["finished_at"] is None
            # Yesterday and today, when their sessions or runs changed since the last calculation
            if first_calculation or fingerprint is None or fingerprint != refresh_row["fingerprint"]:
                dates_to_process.update([yesterday, today])

            # Every earlier day still open: not yet completed, or reopened by a write since
            dates_to_process.update(
                sess.execute(
                    select(aggregate_metrics_table.c.date).where(
                        aggregate_metrics_table.c.aggregation_period == "daily",
                        aggregate_metrics_table.c.user_id == "",
                        aggregate_metrics_table.c.completed.is_(False),
                        aggregate_metrics_table.c.date < yesterday,
                    )
                )
                .scalars()
                .all()
            )
            # Every earlier day from the day before the last calculation finished, whose writes reopened nothing while
            # it was yesterday or today
            if not first_calculation:
                dates_to_process.update(metrics_days_since_last_calculation(refresh_row["finished_at"], yesterday))

            # Until a first calculation has finished, every day with a session or a run not yet completed; with
            # rebuild_from, every day with one from that date on. Only days with data, so one session dated long ago
            # never builds every empty day since
            if first_calculation or rebuild_from is not None:
                day_stmts = [
                    select(func.floor(source_table.c.created_at / 86400).label("day")).distinct()
                    for source_table in [sessions_table, runs_table]
                    if source_table is not None
                ]
                completed_days: Set[date] = set()
                if first_calculation:
                    completed_days = set(
                        sess.execute(
                            select(aggregate_metrics_table.c.date).where(
                                aggregate_metrics_table.c.aggregation_period == "daily",
                                aggregate_metrics_table.c.user_id == "",
                                aggregate_metrics_table.c.completed.is_(True),
                            )
                        )
                        .scalars()
                        .all()
                    )
                for (day,) in sess.execute(union(*day_stmts)).fetchall():
                    data_date = date(1970, 1, 1) + timedelta(days=int(cast(Any, day)))
                    # A rebuild takes every day with data from its first day, completed or not
                    rebuilt = rebuild_from is not None and data_date >= rebuild_from
                    if data_date <= today and (rebuilt or (first_calculation and data_date not in completed_days)):
                        dates_to_process.add(data_date)

        return sorted(dates_to_process), fingerprint

    def _get_open_metrics_months(self, aggregate_metrics_table: Table) -> List[date]:
        """Get the first day of every month before the current one whose month row is still open: not completed yet,
        or reopened by a day a calculation rebuilt before it stopped."""
        current_month = datetime.now(timezone.utc).date().replace(day=1)
        with self.Session() as sess:
            return list(
                sess.execute(
                    select(aggregate_metrics_table.c.date).where(
                        aggregate_metrics_table.c.aggregation_period == "monthly",
                        aggregate_metrics_table.c.user_id == "",
                        aggregate_metrics_table.c.completed.is_(False),
                        aggregate_metrics_table.c.date < current_month,
                    )
                )
                .scalars()
                .all()
            )

    def _get_metrics_parent_runs(self, sess: Any, runs_table: Table, parent_run_ids: List[str]) -> List[Dict[str, Any]]:
        """Get the stored runs that started the given runs, and the runs that started those, up to the whole run."""
        parent_runs: List[Dict[str, Any]] = []
        seen_run_ids: Set[str] = set()
        while parent_run_ids:
            seen_run_ids.update(parent_run_ids)
            for start in range(0, len(parent_run_ids), METRICS_IN_LIST_LIMIT):
                parents_stmt = select(
                    runs_table.c.run_id,
                    runs_table.c.run_type,
                    runs_table.c.agent_id,
                    runs_table.c.team_id,
                    runs_table.c.workflow_id,
                    runs_table.c.parent_run_id,
                ).where(runs_table.c.run_id.in_(parent_run_ids[start : start + METRICS_IN_LIST_LIMIT]))
                parent_runs.extend(dict(record._mapping) for record in sess.execute(parents_stmt).fetchall())
            parent_run_ids = sorted(
                {run["parent_run_id"] for run in parent_runs if run.get("parent_run_id")} - seen_run_ids
            )
        return parent_runs

    def _write_aggregate_metrics_rows(
        self,
        sess: Any,
        aggregate_metrics_table: Table,
        aggregate_metrics_rows: List[Dict[str, Any]],
        rows_changed: bool,
        read_version: Optional[int],
    ) -> None:
        """Write a period's rows of the aggregate metrics table, from build_aggregate_metrics_rows, in its transaction:
        the user rows, then the everyone row, which is completed only while it still has the version read before the
        period's rows."""
        period, period_date = aggregate_metrics_rows[0]["aggregation_period"], aggregate_metrics_rows[0]["date"]
        stored_rows = (
            sess.execute(
                select(aggregate_metrics_table).where(
                    aggregate_metrics_table.c.aggregation_period == period,
                    aggregate_metrics_table.c.date == period_date,
                )
            )
            .mappings()
            .all()
        )
        everyone_row, changed_rows, stale_user_ids = aggregate_metrics_rows_to_write(
            aggregate_metrics_rows, [dict(row) for row in stored_rows], rows_changed
        )
        for start in range(0, len(stale_user_ids), METRICS_IN_LIST_LIMIT):
            sess.execute(
                aggregate_metrics_table.delete().where(
                    aggregate_metrics_table.c.aggregation_period == period,
                    aggregate_metrics_table.c.date == period_date,
                    aggregate_metrics_table.c.user_id.in_(stale_user_ids[start : start + METRICS_IN_LIST_LIMIT]),
                )
            )
        bulk_upsert_aggregate_metrics_rows(
            session=sess, table=aggregate_metrics_table, aggregate_metrics_rows=changed_rows
        )
        if everyone_row is not None:
            upsert_aggregate_metrics_row(
                session=sess,
                table=aggregate_metrics_table,
                aggregate_metrics_row=everyone_row,
                read_version=read_version,
            )

    def _calculate_date_metrics(
        self,
        table: Table,
        aggregate_metrics_table: Table,
        sessions_table: Table,
        runs_table: Optional[Table],
        date_to_process: date,
        legacy_run_rows: List[Any],
        legacy_run_rows_by_id: Dict[str, Any],
        refreshes_table: Table,
        worker_id: str,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """Rebuild one day's component and aggregate metrics rows in one transaction. False when nothing was written."""
        start_timestamp = int(
            datetime.combine(date_to_process, datetime.min.time()).replace(tzinfo=timezone.utc).timestamp()
        )
        end_timestamp = int(
            datetime.combine(date_to_process + timedelta(days=1), datetime.min.time())
            .replace(tzinfo=timezone.utc)
            .timestamp()
        )
        # Each day is its own transaction, so a day that fails never holds back the rows of the days before it
        with self.Session() as sess, sess.begin():
            # Read before the day's runs, so a run written while they are read moves it
            read_version = sess.execute(
                select(aggregate_metrics_table.c.version).where(
                    aggregate_metrics_table.c.aggregation_period == "daily",
                    aggregate_metrics_table.c.date == date_to_process,
                    aggregate_metrics_table.c.user_id == "",
                )
            ).scalar()

            sessions_stmt = select(
                sessions_table.c.session_id,
                sessions_table.c.session_type,
                sessions_table.c.user_id,
                sessions_table.c.agent_id,
                sessions_table.c.team_id,
                sessions_table.c.workflow_id,
                sessions_table.c.metadata,
                sessions_table.c.session_data["compaction_metrics"].label("compaction_metrics"),
            ).where(sessions_table.c.created_at >= start_timestamp, sessions_table.c.created_at < end_timestamp)
            result = sess.execute(sessions_stmt).fetchall()
            sessions = [dict(record._mapping) for record in result]

            runs: List[Dict[str, Any]] = []
            stored_run_ids: Set[str] = set()
            if runs_table is not None:
                # JIT compiling this query costs more than reading a day of runs
                sess.execute(text("SET LOCAL jit = off"))
                run_rows = sess.execute(
                    build_component_metrics_runs_query(runs_table, start_timestamp, end_timestamp)
                ).fetchall()
                for start in range(0, len(run_rows), METRICS_BATCH_SIZE):
                    # Checked between batches too, so a stop never waits for the whole of a large day
                    if should_stop is not None and should_stop():
                        return False
                    runs.extend(
                        build_component_metrics_run(record) for record in run_rows[start : start + METRICS_BATCH_SIZE]
                    )
            # A legacy run migrated to the runs table since the legacy runs were read is among the day's runs, and
            # is counted from there
            day_run_ids = {run["run_id"] for run in runs}
            runs.extend(
                build_component_metrics_run(record) for record in legacy_run_rows if record.run_id not in day_run_ids
            )
            nested_run_ids = metrics_nested_run_ids(runs)

            # A run started by a run of another day, such as a member run after midnight, names that run's
            # agent, team or workflow as its parent, read from the legacy runs of the rebuild or the runs table
            day_run_ids = {run["run_id"] for run in runs if run.get("run_id")}
            parent_run_ids = sorted({run["parent_run_id"] for run in runs if run.get("parent_run_id")} - day_run_ids)
            parent_runs = [
                dict(legacy_run_rows_by_id[run_id]._mapping)
                for run_id in parent_run_ids
                if run_id in legacy_run_rows_by_id
            ]
            parent_run_ids = [run_id for run_id in parent_run_ids if run_id not in legacy_run_rows_by_id]
            # A nested run also stored as a legacy run of its own is counted from that run, whatever day it is on
            stored_run_ids.update(run_id for run_id in nested_run_ids if run_id in legacy_run_rows_by_id)

            if runs_table is not None:
                # A nested run also stored as a run of its own is counted from that row, whatever day it is on
                run_ids = sorted(nested_run_ids)
                for start in range(0, len(run_ids), METRICS_IN_LIST_LIMIT):
                    stored_stmt = select(runs_table.c.run_id).where(
                        runs_table.c.run_id.in_(run_ids[start : start + METRICS_IN_LIST_LIMIT])
                    )
                    stored_run_ids.update(record.run_id for record in sess.execute(stored_stmt).fetchall())

                # A remote member's run after midnight is named by its team's run of the day before
                team_session_ids = sorted(metrics_remote_member_team_session_ids(runs))
                for start in range(0, len(team_session_ids), METRICS_IN_LIST_LIMIT):
                    team_runs_stmt = build_component_metrics_runs_query(
                        runs_table, start_timestamp - 86400, start_timestamp
                    ).where(runs_table.c.session_id.in_(team_session_ids[start : start + METRICS_IN_LIST_LIMIT]))
                    team_runs = [
                        build_component_metrics_run(record) for record in sess.execute(team_runs_stmt).fetchall()
                    ]
                    parent_runs.extend(team_runs)
                    parent_run_ids.extend(run["parent_run_id"] for run in team_runs if run.get("parent_run_id"))

                parent_runs.extend(self._get_metrics_parent_runs(sess, runs_table, parent_run_ids))

            records = calculate_date_component_metrics(date_to_process, sessions, runs, stored_run_ids, parent_runs)
            result = sess.execute(
                select(table).where(table.c.aggregation_period == "daily", table.c.date == date_to_process)
            ).fetchall()
            stored_rows = [dict(record._mapping) for record in result]

            # Checked in the transaction of the rows, so a process whose lock went stale never overwrites the rows of
            # the process that took the refresh over
            if not self._heartbeat_metrics_refresh(sess, refreshes_table, worker_id):
                return False
            changed_rows, stale_keys = component_metrics_rows_to_write(records, stored_rows)
            for start in range(0, len(stale_keys), METRICS_STALE_KEYS_LIMIT):
                sess.execute(
                    table.delete().where(
                        table.c.aggregation_period == "daily",
                        table.c.date == date_to_process,
                        tuple_(
                            table.c.user_id,
                            table.c.component_type,
                            table.c.component_id,
                            table.c.parent_component_id,
                            table.c.root_component_id,
                        ).in_(stale_keys[start : start + METRICS_STALE_KEYS_LIMIT]),
                    )
                )
            bulk_upsert_component_metrics(session=sess, table=table, component_metrics_records=changed_rows)

            # Written last, in the day's transaction, so its version never moves without the rows it tells of
            self._write_aggregate_metrics_rows(
                sess,
                aggregate_metrics_table,
                build_aggregate_metrics_rows(records, "daily", date_to_process, metrics_day_completed(date_to_process)),
                rows_changed=bool(changed_rows or stale_keys),
                read_version=read_version,
            )
            if changed_rows or stale_keys:
                # Reopened with the day, so a calculation that stops before its months leaves the month for the next
                reopen_metrics_month(
                    session=sess, table=aggregate_metrics_table, month_start=date_to_process.replace(day=1)
                )
            return True

    def _calculate_month_metrics(
        self, table: Table, aggregate_metrics_table: Table, month_start: date, refreshes_table: Table, worker_id: str
    ) -> bool:
        """Rebuild the month rows of the aggregate metrics table from the component metrics rows of the month's days, in
        one transaction. False when another process took the refresh over, and nothing was written."""
        with self.Session() as sess, sess.begin():
            read_version = sess.execute(
                select(aggregate_metrics_table.c.version).where(
                    aggregate_metrics_table.c.aggregation_period == "monthly",
                    aggregate_metrics_table.c.date == month_start,
                    aggregate_metrics_table.c.user_id == "",
                )
            ).scalar()
            # Server-side cursor, so a month of many rows is added up a batch at a time instead of held whole
            result = sess.execute(
                select(table).where(
                    table.c.aggregation_period == "daily",
                    table.c.date >= month_start,
                    table.c.date <= metrics_month_end(month_start),
                ),
                execution_options={"stream_results": True},
            )
            per_owner: Dict[Tuple[str, str, str, str, str], Dict[str, Any]] = {}
            while True:
                batch = result.fetchmany(METRICS_BATCH_SIZE)
                if not batch:
                    break
                add_metrics_month_totals(per_owner, [dict(record._mapping) for record in batch])

            # Checked in the transaction of the rows, so a process whose lock went stale never overwrites the rows of
            # the process that took the refresh over
            if not self._heartbeat_metrics_refresh(sess, refreshes_table, worker_id):
                return False
            # Added up per owner and component over the month, so a user of several days is one user of the month
            self._write_aggregate_metrics_rows(
                sess,
                aggregate_metrics_table,
                build_aggregate_metrics_month_rows(month_start, per_owner),
                rows_changed=False,
                read_version=read_version,
            )
            return True

    def calculate_metrics(self, rebuild_from: Optional[date] = None) -> Optional[list[dict]]:
        """Calculate metrics for every day that changed since the last calculation.

        One process calculates at a time, whichever process or replica it runs in: the others return at once,
        having read nothing.

        Args:
            rebuild_from (Optional[date]): Also rebuild every day from this date to today, as after a release that
                changed how metrics are counted.

        Returns:
            Optional[list[dict]]: The metrics of the days calculated, or of today when nothing changed, as get_metrics
                returns them. None when another process is calculating them.

        Raises:
            Exception: If an error occurs during metrics calculation.
        """
        try:
            calculated_dates = self.calculate_metrics_dates(rebuild_from=rebuild_from)
            if calculated_dates is None:
                return None
            if not calculated_dates:
                # A refresh that changed no day answers with today's metrics
                calculated_dates = [datetime.now(timezone.utc).date()]
            metrics, _ = self._get_metrics_rows(calculated_dates[0], calculated_dates[-1], None)
            return [metric for metric in metrics if metric["date"] in calculated_dates]

        except Exception as e:
            log_error(f"Exception refreshing metrics: {str(e)}")
            raise e

    def calculate_metrics_dates(
        self, should_stop: Optional[Callable[[], bool]] = None, rebuild_from: Optional[date] = None
    ) -> Optional[List[date]]:
        """Calculate metrics for every day that changed since the last calculation, as calculate_metrics does,
        without reading back the metrics of those days.

        Args:
            should_stop (Optional[Callable[[], bool]]): Checked before each day and month, and between a day's
                batches. Once it returns True, the calculation releases the refresh and stops; the next one continues
                from the first day still open.
            rebuild_from (Optional[date]): Also rebuild every day from this date to today.

        Returns:
            Optional[List[date]]: The days calculated, oldest first. None when another process is calculating them.

        Raises:
            Exception: If an error occurs during metrics calculation.
        """
        table = self._get_table_on_first_use("component_metrics", self.component_metrics_table_name)
        aggregate_metrics_table = self._get_table_on_first_use("aggregate_metrics", self.aggregate_metrics_table_name)
        refreshes_table = self._get_table_on_first_use("metrics_refreshes", self.metrics_refreshes_table_name)
        sessions_table = self._get_table(table_type="sessions")
        if table is None or aggregate_metrics_table is None or refreshes_table is None or sessions_table is None:
            log_debug("No session data found. Won't calculate metrics.")
            return []
        runs_table = self._get_table(table_type="runs")

        if rebuild_from is not None:
            # Reopened as a write reopens a day, before the claim, so a calculation another process is running
            # leaves them to the next one
            try:
                # A transaction of its own, without locking the refresh row, so it never waits on a day's calculation
                with self.Session() as sess, sess.begin():
                    reopen_metrics_days_from(session=sess, table=aggregate_metrics_table, starting_date=rebuild_from)
                # Yesterday and today are picked by the fingerprint, so it is marked for the next one too
                if not self._mark_metrics_refresh_rebuild(refreshes_table):
                    return None
            except Exception as e:
                # Failed before the claim, so the refresh status shows it
                self._release_metrics_refresh(
                    refreshes_table,
                    None,
                    error=database_error_message(e),
                )
                raise

        worker_id = str(uuid4())
        # Claimed before anything is read, so a process that finds another calculating reads nothing
        refresh_row = self._claim_metrics_refresh(refreshes_table, worker_id)
        if refresh_row is None:
            return None

        try:
            dates_to_process, fingerprint = self._get_metrics_dates_to_calculate(
                aggregate_metrics_table, sessions_table, runs_table, refresh_row, rebuild_from
            )

            legacy_run_rows_by_day: Dict[date, List[Any]] = {}
            legacy_run_rows_by_id: Dict[str, Any] = {}
            # Read once for every day until the v3.0.0 migration is stamped: no index finds one day's legacy runs
            if dates_to_process and packaging_version.parse(
                self.get_latest_schema_version(self.session_table_name)
            ) < packaging_version.parse("3.0.0"):
                start_timestamp = int(
                    datetime.combine(dates_to_process[0], datetime.min.time()).replace(tzinfo=timezone.utc).timestamp()
                )
                end_timestamp = int(
                    datetime.combine(dates_to_process[-1] + timedelta(days=1), datetime.min.time())
                    .replace(tzinfo=timezone.utc)
                    .timestamp()
                )
                legacy_runs_table = build_component_metrics_legacy_runs_table(
                    sessions_table, runs_table, start_timestamp, end_timestamp
                )
                if legacy_runs_table is not None:
                    with self.Session() as sess, sess.begin():
                        # JIT compiling this query costs more than reading a day of runs
                        sess.execute(text("SET LOCAL jit = off"))
                        # Planned for every row, not a cursor's first: the whole result is always read
                        sess.execute(text("SET LOCAL cursor_tuple_fraction = 1.0"))
                        legacy_runs_result = sess.execute(
                            build_component_metrics_runs_query(legacy_runs_table, start_timestamp, end_timestamp),
                            execution_options={"stream_results": True},
                        )
                        while True:
                            batch = legacy_runs_result.fetchmany(METRICS_BATCH_SIZE)
                            if not batch:
                                break
                            for record in batch:
                                legacy_run_day = datetime.fromtimestamp(record.created_at, tz=timezone.utc).date()
                                legacy_run_rows_by_day.setdefault(legacy_run_day, []).append(record)
                                legacy_run_rows_by_id[record.run_id] = record
                        if not self._heartbeat_metrics_refresh(sess, refreshes_table, worker_id):
                            return None
                    # A legacy run is dated on its own day, which may hold no session or run of the tables
                    today = datetime.now(timezone.utc).date()
                    dates_to_process = sorted(
                        set(dates_to_process)
                        | {
                            day
                            for day in legacy_run_rows_by_day
                            if day <= today
                            and (
                                refresh_row["finished_at"] is None or (rebuild_from is not None and day >= rebuild_from)
                            )
                        }
                    )

            calculated_dates: List[date] = []
            for date_to_process in dates_to_process:
                if should_stop is not None and should_stop():
                    self._release_metrics_refresh(refreshes_table, worker_id, stopped=True)
                    return None
                if not self._calculate_date_metrics(
                    table,
                    aggregate_metrics_table,
                    sessions_table,
                    runs_table,
                    date_to_process,
                    legacy_run_rows_by_day.get(date_to_process, []),
                    legacy_run_rows_by_id,
                    refreshes_table,
                    worker_id,
                    should_stop,
                ):
                    if should_stop is not None and should_stop():
                        self._release_metrics_refresh(refreshes_table, worker_id, stopped=True)
                    return None
                calculated_dates.append(date_to_process)

            # A month row is read only once completed, so a month is built only once its last day can be completed
            month_starts = sorted(
                month_start
                for month_start in set(get_months_to_calculate_metrics_for(calculated_dates))
                | set(self._get_open_metrics_months(aggregate_metrics_table))
                if metrics_day_completed(metrics_month_end(month_start))
            )
            for month_start in month_starts:
                if should_stop is not None and should_stop():
                    self._release_metrics_refresh(refreshes_table, worker_id, stopped=True)
                    return None
                if not self._calculate_month_metrics(
                    table, aggregate_metrics_table, month_start, refreshes_table, worker_id
                ):
                    return None

        except Exception as e:
            self._release_metrics_refresh(refreshes_table, worker_id, error=database_error_message(e))
            raise

        self._release_metrics_refresh(
            refreshes_table, worker_id, fingerprint=fingerprint, claimed_fingerprint=refresh_row["fingerprint"]
        )

        if not calculated_dates:
            log_debug("Metrics already calculated for all relevant dates.", log_level=2)
            return []

        return calculated_dates

    def stop_metrics_refresh_on_read(self) -> None:
        """Stop calculating metrics before a read, for a database whose metrics are calculated in the background."""
        self._metrics_refreshed_at = float("inf")

    def _get_metrics_by_owner(
        self, starting_date: Optional[date], ending_date: Optional[date], user_id: Optional[str]
    ) -> Tuple[List[dict], Optional[int]]:
        """Get the metrics of each user and day from the component metrics, in the shape of the metrics table."""
        table = self._get_table(table_type="component_metrics")
        if table is None:
            return [], None

        queries = build_metrics_by_owner_queries(table, starting_date, ending_date, user_id)
        with self.Session() as sess, sess.begin():
            rows_by_query = {name: sess.execute(query).fetchall() for name, query in queries.items()}
            if not rows_by_query["totals"]:
                return [], None

            # Get the latest updated_at, scoped to the same user filter
            latest_stmt = select(func.max(table.c.updated_at))
            if user_id is not None:
                latest_stmt = latest_stmt.where(table.c.user_id == user_id)
            latest_updated_at = sess.execute(latest_stmt).scalar()

        return build_metrics_by_owner(rows_by_query["totals"], rows_by_query["model_metrics"]), latest_updated_at

    def _get_aggregate_metrics_rows(
        self, starting_date: Optional[date], ending_date: Optional[date], user_id: Optional[str]
    ) -> Tuple[List[dict], Optional[int]]:
        """Get the day rows of the aggregate metrics table in the shape of the metrics table: the everyone rows for
        ``""``, one user's rows for a name, and every user's rows for ``None``."""
        aggregate_metrics_table = self._get_table(table_type="aggregate_metrics")
        if aggregate_metrics_table is None:
            return [], None

        filters = [aggregate_metrics_table.c.aggregation_period == "daily"]
        if starting_date:
            filters.append(aggregate_metrics_table.c.date >= starting_date)
        if ending_date:
            filters.append(aggregate_metrics_table.c.date <= ending_date)
        filters.append(
            aggregate_metrics_table.c.user_id != "" if user_id is None else aggregate_metrics_table.c.user_id == user_id
        )
        # A day without sessions or runs keeps an everyone row of zeros, where agno_metrics kept no row. A day whose
        # only run is a regenerated one has its tokens but no count
        filters.append(
            or_(
                *[
                    aggregate_metrics_table.c[column] > 0
                    for column in AGGREGATE_METRICS_COUNT_COLUMNS
                    if column != "users_count"
                ],
                aggregate_metrics_table.c.total_tokens > 0,
            )
        )
        # Only what build_metrics_from_aggregate_metrics reads, so the maps of timings are never decoded
        columns = [
            aggregate_metrics_table.c[column]
            for column in [
                "date",
                "user_id",
                *AGGREGATE_METRICS_COUNT_COLUMNS,
                *[field for field in METRICS_TOKEN_FIELDS if field in aggregate_metrics_table.c],
                "token_details",
                "model_metrics",
                "created_at",
                "updated_at",
            ]
        ]
        with self.Session() as sess:
            rows = (
                sess.execute(
                    select(*columns)
                    .where(*filters)
                    .order_by(aggregate_metrics_table.c.date, aggregate_metrics_table.c.user_id)
                )
                .mappings()
                .all()
            )
            if not rows:
                return [], None

            # Get the latest updated_at, scoped to the same user filter
            latest_updated_at = sess.execute(
                select(func.max(aggregate_metrics_table.c.updated_at)).where(
                    aggregate_metrics_table.c.aggregation_period == "daily",
                    aggregate_metrics_table.c.user_id != ""
                    if user_id is None
                    else aggregate_metrics_table.c.user_id == user_id,
                )
            ).scalar()
        return build_metrics_from_aggregate_metrics(rows), latest_updated_at

    def _get_metrics_rows(
        self, starting_date: Optional[date], ending_date: Optional[date], user_id: Optional[str]
    ) -> Tuple[List[dict], Optional[int]]:
        """Get the metrics of each user and day, as get_metrics returns them once the first calculate_metrics has
        finished: a user's from that user's rows, the runs with no user from their component metrics rows."""
        if user_id == "":
            return self._get_metrics_by_owner(starting_date, ending_date, user_id)
        metrics, latest_updated_at = self._get_aggregate_metrics_rows(starting_date, ending_date, user_id)
        if user_id is not None:
            return metrics, latest_updated_at

        unowned_metrics, unowned_updated_at = self._get_metrics_by_owner(starting_date, ending_date, "")
        latest_updated_at = max(
            (updated_at for updated_at in [latest_updated_at, unowned_updated_at] if updated_at is not None),
            default=None,
        )
        return sorted(metrics + unowned_metrics, key=lambda x: (x["date"], x["user_id"] or "")), latest_updated_at

    def _metrics_calculated(self, refreshes_table: Optional[Table]) -> bool:
        """Whether the first calculate_metrics has finished, so reads take the metrics tables over agno_metrics."""
        refresh_row = self._get_metrics_refresh_row(refreshes_table)[0] if refreshes_table is not None else None
        return refresh_row is not None and refresh_row["finished_at"] is not None

    def _has_deprecated_metrics(self) -> bool:
        """Whether the deprecated metrics table has rows, which reads serve until a first build has finished."""
        table = self._get_table(table_type="metrics")
        if table is None:
            return False
        with self.Session() as sess, sess.begin():
            return sess.execute(select(table.c.id).limit(1)).first() is not None

    def _refresh_metrics_before_read(self) -> None:
        """Calculate metrics before a read, at most once per minute per process, unless metrics calculation is turned
        off or the deprecated metrics table is served until a first calculate_metrics has finished. Another process
        calculating them holds the metrics refresh, so the read goes on at once."""
        if time.time() - self._metrics_refreshed_at < 60:
            return
        # Stamp first so failed runs are throttled too instead of retried on every read
        self._metrics_refreshed_at = time.time()
        try:
            if not metrics_calculation_enabled():
                return
            # A first build reads every run, so a read runs one only when the deprecated metrics table has no rows to
            # serve meanwhile
            if (
                not self._metrics_calculated(self._get_table(table_type="metrics_refreshes"))
                and self._has_deprecated_metrics()
            ):
                return
            self.calculate_metrics_dates()
        except Exception as e:
            log_warning(f"Could not refresh metrics before reading them: {str(e)}")

    def get_metrics(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
        user_id: Optional[str] = None,
    ) -> Tuple[List[dict], Optional[int]]:
        """Get all metrics matching the given date range.

        Metrics are read from the aggregate metrics and component metrics once the first calculate_metrics has finished,
        and from the deprecated metrics table until then. They are refreshed first, at most once per minute per
        process, unless stop_metrics_refresh_on_read was called.

        Args:
            starting_date (Optional[date]): The starting date to filter metrics by.
            ending_date (Optional[date]): The ending date to filter metrics by.
            user_id (Optional[str]): When set, return only this user's bucket. ``None`` returns every
                bucket, including the empty-string one holding unowned sessions.

        Returns:
            Tuple[List[dict], Optional[int]]: A tuple containing the metrics and the timestamp of the latest update.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            self._refresh_metrics_before_read()
            if self._metrics_calculated(self._get_table(table_type="metrics_refreshes")):
                return self._get_metrics_rows(starting_date, ending_date, user_id)

            table = self._get_table(table_type="metrics")
            if table is None:
                return [], None

            with self.Session() as sess, sess.begin():
                stmt = select(table)
                if starting_date:
                    stmt = stmt.where(table.c.date >= starting_date)
                if ending_date:
                    stmt = stmt.where(table.c.date <= ending_date)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = sess.execute(stmt).fetchall()
                if not result:
                    return [], None

                # Get the latest updated_at, scoped to the same user filter
                latest_stmt = select(func.max(table.c.updated_at))
                if user_id is not None:
                    latest_stmt = latest_stmt.where(table.c.user_id == user_id)
                latest_updated_at = sess.execute(latest_stmt).scalar()

            # Map the empty-string owner sentinel back to None for API consumers
            rows: List[dict] = []
            for row in result:
                row_dict = dict(row._mapping)
                if row_dict.get("user_id") == "":
                    row_dict["user_id"] = None
                rows.append(row_dict)

            if not self._deprecated_metrics_logged:
                self._deprecated_metrics_logged = True
                log_warning(
                    f"{self.metrics_table_name} is no longer updated and is served until a first build; "
                    "call calculate_metrics() once to build the new metrics tables."
                )
            return rows, latest_updated_at

        except Exception as e:
            log_error(f"Exception getting metrics: {str(e)}")
            raise e

    def get_metrics_by_date(
        self,
        starting_date: Optional[date] = None,
        ending_date: Optional[date] = None,
    ) -> Tuple[List[dict], Optional[int]]:
        """Get the metrics of every user, one row per day, matching the given date range.

        Read from the everyone rows of the aggregate metrics once the first calculate_metrics has finished, and from the
        deprecated metrics table until then. They are refreshed first, as get_metrics does.

        Args:
            starting_date (Optional[date]): The starting date to filter metrics by.
            ending_date (Optional[date]): The ending date to filter metrics by.

        Returns:
            Tuple[List[dict], Optional[int]]: A tuple containing the metrics and the timestamp of the latest update.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            self._refresh_metrics_before_read()
            if self._metrics_calculated(self._get_table(table_type="metrics_refreshes")):
                return self._get_aggregate_metrics_rows(starting_date, ending_date, "")
            return super().get_metrics_by_date(starting_date, ending_date)

        except Exception as e:
            log_error(f"Exception getting metrics: {str(e)}")
            raise e

    def get_metrics_refresh_status(self) -> Optional[Dict[str, Any]]:
        """Get the status of the most recent calculate_metrics, from the metrics refreshes table.

        Returns:
            Optional[Dict[str, Any]]: The status ('running', 'completed' or 'failed'), when it started and finished,
                and its error. None before the first calculation.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            refreshes_table = self._get_table(table_type="metrics_refreshes")
            if refreshes_table is None:
                return None
            return metrics_refresh_status(*self._get_metrics_refresh_row(refreshes_table))

        except Exception as e:
            log_error(f"Exception getting metrics refresh status: {str(e)}")
            raise e

    def _get_component_metrics_totals_by_date(
        self,
        starting_date: date,
        ending_date: date,
        user_id: Optional[str],
        fields: List[str],
        use_month_rows: bool = False,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        """Total the component metrics of the given date range, every day from one period.

        Args:
            starting_date (date): The first day to total.
            ending_date (date): The last day to total.
            user_id (Optional[str]): Total only this owner's rows. ``None`` totals every owner, ``""`` the runs with
                no user.
            fields (List[str]): The columns to total.
            use_month_rows (bool): Total a calendar month inside the date range from its month aggregate metrics row, as
                one date.

        Returns:
            Tuple[List[Dict[str, Any]], Optional[int]]: The totals of each date, and when they were last updated.
        """
        aggregate_metrics_table = self._get_table(table_type="aggregate_metrics")
        # Every owner is read from the everyone rows and a user from the user's rows; the runs with no user have no
        # aggregate metrics row of their own, so they are read from their component rows
        table = self._get_table(table_type="component_metrics") if user_id == "" else aggregate_metrics_table
        if aggregate_metrics_table is None or table is None:
            return [], None

        # The component metrics table keeps day rows only, so the runs with no user are read day by day
        full_months = metrics_full_months(starting_date, ending_date) if use_month_rows and user_id != "" else []
        month_starts: Sequence[date] = []
        rows_by_query = {}
        with self.Session() as sess, sess.begin():
            # One snapshot for every query of the read, so a rebuild committing between them is never half seen
            sess.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            if full_months:
                # Only a completed month's row stands for its days; an open one, reopened by a day rebuilt since
                # or not yet built, is read from its days
                month_starts = (
                    sess.execute(
                        select(aggregate_metrics_table.c.date).where(
                            aggregate_metrics_table.c.aggregation_period == "monthly",
                            aggregate_metrics_table.c.user_id == "",
                            aggregate_metrics_table.c.completed.is_(True),
                            # The full months follow each other, so a range finds them however long the window is
                            aggregate_metrics_table.c.date.between(full_months[0], full_months[-1]),
                        )
                    )
                    .scalars()
                    .all()
                )
            queries = build_component_metrics_totals_queries(
                table, starting_date, ending_date, user_id or "", fields, month_starts=month_starts
            )
            for name, query in queries.items():
                rows_by_query[name] = sess.execute(query).fetchall()
        return build_component_metrics_totals(fields, rows_by_query)

    def get_component_metrics(
        self,
        starting_date: date,
        ending_date: date,
        user_id: Optional[str] = None,
        fields: Optional[List[str]] = None,
    ) -> Tuple[List[Dict[str, Any]], Optional[int]]:
        """Get the component metrics totals of each day in the given date range.

        For every owner, each day is read from its everyone row; for one owner, from its rows. A read never calculates
        them: calculate_metrics does.

        Args:
            starting_date (date): The first day to total.
            ending_date (date): The last day to total.
            user_id (Optional[str]): Total only this owner's rows. ``None`` totals every owner, ``""`` the runs with
                no user.
            fields (Optional[List[str]]): The columns to total. ``None`` totals all.

        Returns:
            Tuple[List[Dict[str, Any]], Optional[int]]: The totals of each day, and when they were last updated.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            fields = resolve_metrics_fields(fields)
            metrics, latest_updated_at = self._get_component_metrics_totals_by_date(
                starting_date, ending_date, user_id, fields
            )
            return [list_metrics_totals_models(day_totals) for day_totals in metrics], latest_updated_at

        except Exception as e:
            log_error(f"Exception getting component metrics: {str(e)}")
            raise e

    def get_metrics_totals(
        self,
        starting_date: date,
        ending_date: date,
        user_id: Optional[str] = None,
        fields: Optional[List[str]] = None,
    ) -> Tuple[Dict[str, Any], Optional[int]]:
        """Get the component metrics totals of the whole given date range.

        A calendar month inside the date range that has month rows is read from them, and every other day as
        get_component_metrics reads it.

        Args:
            starting_date (date): The first day to total.
            ending_date (date): The last day to total.
            user_id (Optional[str]): Total only this owner's rows. ``None`` totals every owner, ``""`` the runs with
                no user.
            fields (Optional[List[str]]): The columns to total. ``None`` totals all.

        Returns:
            Tuple[Dict[str, Any], Optional[int]]: The totals of the date range, and when they were last updated.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            fields = resolve_metrics_fields(fields)
            totals, latest_updated_at = self._get_component_metrics_totals_by_date(
                starting_date, ending_date, user_id, fields, use_month_rows=True
            )
            return list_metrics_totals_models(merge_metrics_totals(totals, fields)), latest_updated_at

        except Exception as e:
            log_error(f"Exception getting metrics totals: {str(e)}")
            raise e

    def get_metrics_versions(self, starting_date: date, ending_date: date) -> Optional[Dict[str, int]]:
        """Get the version of every everyone row of a day or a month of the aggregate metrics in the given date range.

        Metrics are refreshed first, as get_metrics refreshes them.

        Args:
            starting_date (date): The first day of the date range.
            ending_date (date): The last day of the date range.

        Returns:
            Optional[Dict[str, int]]: The version of each everyone row, keyed by its aggregation period and date. The
                same again only while no calculation wrote a row of the date range. ``None`` until the first
                calculate_metrics has finished, or without an aggregate metrics table: a read would find no rows to
                total.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            self._refresh_metrics_before_read()
            table = self._get_table(table_type="aggregate_metrics")
            if table is None or not self._metrics_calculated(self._get_table(table_type="metrics_refreshes")):
                return None

            with self.Session() as sess, sess.begin():
                rows = sess.execute(
                    select(table.c.aggregation_period, table.c.date, table.c.version).where(
                        table.c.user_id == "",
                        table.c.date.between(starting_date, ending_date),
                    )
                ).fetchall()
            return metrics_versions(rows)

        except Exception as e:
            log_error(f"Exception getting metrics versions: {str(e)}")
            raise e

    # -- Knowledge methods --
    def delete_knowledge_content(self, id: str, user_id: Optional[str] = None):
        """Delete a knowledge row from the database.

        Args:
            id (str): The ID of the knowledge row to delete.
            user_id (Optional[str]): When set, only delete the row if owned by this user. Shared
                (``user_id IS NULL``) rows are not deleted.
        """
        try:
            table = self._get_table(table_type="knowledge")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                stmt = table.delete().where(table.c.id == id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                sess.execute(stmt)

        except Exception as e:
            log_error(f"Exception deleting knowledge content: {str(e)}")
            raise e

    @staticmethod
    def _page_namespace_filter(session: Any, table: Table, page_scope: Callable[[Connection], str]):
        conn = session.connection(execution_options={"isolation_level": "REPEATABLE READ", "postgresql_readonly": True})
        namespace = page_scope(conn)
        metadata = table.c.metadata["_agno"]
        return and_(
            table.c.type.in_(("source", "page")),
            func.coalesce(metadata["page"]["namespace"].as_string(), metadata["namespace"].as_string()) == namespace,
        )

    def get_knowledge_content(
        self, id: str, user_id: Optional[str] = None, *, page_scope: Optional[Callable[[Connection], str]] = None
    ) -> Optional[KnowledgeRow]:
        """Get a knowledge row from the database.

        Args:
            id (str): The ID of the knowledge row to get.
            page_scope: Validate the page binding and return its namespace within the catalog snapshot.
            user_id (Optional[str]): When set, only return the row if owned by this user or shared
                (``user_id IS NULL``).

        Returns:
            Optional[KnowledgeRow]: The knowledge row, or None if it doesn't exist.
        """
        try:
            table = self._get_table(table_type="knowledge")
            if table is None:
                return None

            with self.Session() as sess, sess.begin():
                stmt = select(table).where(table.c.id == id)
                if page_scope is not None:
                    stmt = stmt.where(self._page_namespace_filter(sess, table, page_scope))
                if user_id is not None:
                    stmt = stmt.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))
                result = sess.execute(stmt).fetchone()
                if result is None:
                    return None

                return KnowledgeRow.model_validate(result._mapping)

        except Exception as e:
            log_error(f"Exception getting knowledge content: {str(e)}")
            raise e

    def get_knowledge_contents(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
        linked_to: Optional[str] = None,
        user_id: Optional[str] = None,
        *,
        page_scope: Optional[Callable[[Connection], str]] = None,
    ) -> Tuple[List[KnowledgeRow], int]:
        """Get all knowledge contents from the database.

        Args:
            limit (Optional[int]): The maximum number of knowledge contents to return.
            page (Optional[int]): The page number.
            sort_by (Optional[str]): The column to sort by.
            sort_order (Optional[str]): The order to sort by.
            linked_to (Optional[str]): Filter by linked_to value (knowledge instance name).
            page_scope: Validate the page binding and return its namespace within the catalog snapshot.
            user_id (Optional[str]): When set, return rows owned by this user plus shared
                (``user_id IS NULL``) rows.

        Returns:
            List[KnowledgeRow]: The knowledge contents.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        validate_pagination(limit, page)
        try:
            table = self._get_table(table_type="knowledge")
            if table is None:
                return [], 0

            with self.Session() as sess, sess.begin():
                stmt = select(table)

                # Apply linked_to filter if provided
                if linked_to == "":
                    # Legacy unnamed rows use NULL. None as a filter means all collections.
                    stmt = stmt.where((table.c.linked_to == "") | table.c.linked_to.is_(None))
                elif linked_to is not None:
                    stmt = stmt.where(table.c.linked_to == linked_to)

                if page_scope is not None:
                    stmt = stmt.where(self._page_namespace_filter(sess, table, page_scope))

                # Apply owner scoping if provided
                if user_id is not None:
                    stmt = stmt.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))

                # Apply sorting
                stmt = apply_sorting(stmt, table, sort_by, sort_order)

                # Get total count before applying limit and pagination
                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = sess.execute(count_stmt).scalar()

                # Apply pagination after count
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = sess.execute(stmt).fetchall()
                return [KnowledgeRow.model_validate(record._mapping) for record in result], total_count

        except Exception as e:
            log_error(f"Exception getting knowledge contents: {str(e)}")
            raise e

    def _upsert_knowledge_content_on(self, conn, table, knowledge_row: KnowledgeRow) -> None:
        """Publish a catalog record in the coordinator's existing transaction.

        Trusted setup resolves the table first. Unlike the standalone upsert, explicit
        nulls clear obsolete processing errors and this helper never opens or commits a transaction.
        """
        values = {key: value for key, value in knowledge_row.model_dump().items() if key in table.c}
        stmt = postgresql.insert(table).values(values)
        conn.execute(
            stmt.on_conflict_do_update(
                index_elements=[table.c.id],
                set_={key: value for key, value in values.items() if key not in ("id", "created_at")},
            )
        )

    def upsert_knowledge_content(self, knowledge_row: KnowledgeRow):
        """Upsert knowledge content in the database.

        Args:
            knowledge_row (KnowledgeRow): The knowledge row to upsert.

        Returns:
            Optional[KnowledgeRow]: The upserted knowledge row, or None if the operation fails.
        """
        try:
            table = self._get_table(table_type="knowledge", create_table_if_not_found=True)
            if table is None:
                return None

            with self.Session() as sess, sess.begin():
                # A scoped write must not overwrite a row it does not own
                if knowledge_row.user_id is not None and knowledge_row.id:
                    stored = sess.execute(select(table.c.user_id).where(table.c.id == knowledge_row.id)).fetchone()
                    if stored is not None and stored[0] != knowledge_row.user_id:
                        raise ValueError(f"Knowledge content {knowledge_row.id} not found")

                # Get the actual table columns to avoid "unconsumed column names" error
                table_columns = set(table.columns.keys())

                # Only include fields that exist in the table and are not None
                insert_data = {}
                update_fields = {}

                # Map of KnowledgeRow fields to table columns
                field_mapping = {
                    "id": "id",
                    "name": "name",
                    "description": "description",
                    "metadata": "metadata",
                    "type": "type",
                    "size": "size",
                    "linked_to": "linked_to",
                    "access_count": "access_count",
                    "status": "status",
                    "status_message": "status_message",
                    "created_at": "created_at",
                    "updated_at": "updated_at",
                    "external_id": "external_id",
                    "user_id": "user_id",
                }

                # Build insert and update data only for fields that exist in the table
                # String fields that need sanitization
                string_fields = {"name", "description", "type", "status", "status_message", "external_id", "linked_to"}

                for model_field, table_column in field_mapping.items():
                    if table_column in table_columns:
                        value = getattr(knowledge_row, model_field, None)
                        if value is not None:
                            # Sanitize string fields to remove null bytes
                            if table_column in string_fields and isinstance(value, str):
                                value = sanitize_postgres_string(value)
                            # Sanitize metadata dict if present
                            elif table_column == "metadata" and isinstance(value, dict):
                                value = sanitize_postgres_strings(value)
                            insert_data[table_column] = value
                            # Don't include ID in update_fields since it's the primary key
                            if table_column != "id":
                                update_fields[table_column] = value

                # Ensure id is always included for the insert
                if "id" in table_columns and knowledge_row.id:
                    insert_data["id"] = knowledge_row.id

                # Handle case where update_fields is empty (all fields are None or don't exist in table)
                if not update_fields:
                    # If we have insert_data, just do an insert without conflict resolution
                    if insert_data:
                        stmt = postgresql.insert(table).values(insert_data)
                        sess.execute(stmt)
                    else:
                        # If we have no data at all, this is an error
                        log_error("No valid fields found for knowledge row upsert")
                        return None
                else:
                    # Normal upsert with conflict resolution
                    stmt = (
                        postgresql.insert(table)
                        .values(insert_data)
                        .on_conflict_do_update(index_elements=["id"], set_=update_fields)
                    )
                    sess.execute(stmt)

            return knowledge_row

        except Exception as e:
            log_error(f"Error upserting knowledge row: {str(e)}")
            raise e

    # -- Saved eval suites --
    def create_eval_suite(self, definition: Dict[str, Any], user_id: Optional[str] = None) -> Dict[str, Any]:
        from agno.db.sql.eval_suites import insert_suite

        table = self._get_table_on_first_use("eval_suites", self.eval_suites_table_name)
        if table is None:
            raise ValueError("Evaluation suites table unavailable")
        with self.Session() as sess, sess.begin():
            return insert_suite(sess, table, definition, user_id)

    def get_eval_suite(self, suite_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        from agno.db.sql.eval_suites import read_suite

        table = self._get_table("eval_suites")
        if table is None:
            return None
        with self.Session() as sess:
            return read_suite(sess, table, suite_id, user_id)

    def get_eval_suites(
        self, *, user_id: Optional[str] = None, limit: int = 20, page: int = 1
    ) -> Tuple[List[Dict[str, Any]], int]:
        from agno.db.sql.eval_suites import list_suites

        table = self._get_table("eval_suites")
        if table is None:
            return [], 0
        with self.Session() as sess:
            return list_suites(sess, table, user_id, limit, page)

    def update_eval_suite(
        self, suite_id: str, definition: Dict[str, Any], *, expected_revision: int, user_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        from agno.db.sql.eval_suites import change_suite

        table = self._get_table("eval_suites")
        if table is None:
            return None
        with self.Session() as sess, sess.begin():
            return change_suite(sess, table, suite_id, expected_revision, user_id, definition)

    def delete_eval_suite(self, suite_id: str, *, expected_revision: int, user_id: Optional[str] = None) -> bool:
        from agno.db.sql.eval_suites import change_suite

        table = self._get_table("eval_suites")
        if table is None:
            return False
        with self.Session() as sess, sess.begin():
            return change_suite(sess, table, suite_id, expected_revision, user_id) is not None

    # -- Eval methods --
    def create_eval_run(self, eval_run: EvalRunRecord) -> Optional[EvalRunRecord]:
        """Create an EvalRunRecord in the database.

        Args:
            eval_run (EvalRunRecord): The eval run to create.

        Returns:
            Optional[EvalRunRecord]: The created eval run, or None if the operation fails.

        Raises:
            Exception: If an error occurs during creation.
        """
        try:
            table = self._get_table(table_type="evals", create_table_if_not_found=True)
            if table is None:
                return None

            with self.Session() as sess, sess.begin():
                current_time = int(time.time())
                eval_data = eval_run.model_dump()
                # Sanitize string fields in eval_run
                if eval_data.get("name"):
                    eval_data["name"] = sanitize_postgres_string(eval_data["name"])
                if eval_data.get("evaluated_component_name"):
                    eval_data["evaluated_component_name"] = sanitize_postgres_string(
                        eval_data["evaluated_component_name"]
                    )
                # Sanitize nested dicts/JSON fields
                if eval_data.get("eval_data"):
                    eval_data["eval_data"] = sanitize_postgres_strings(eval_data["eval_data"])
                if eval_data.get("eval_input"):
                    eval_data["eval_input"] = sanitize_postgres_strings(eval_data["eval_input"])

                stmt = postgresql.insert(table).values(
                    {"created_at": current_time, "updated_at": current_time, **eval_data}
                )
                sess.execute(stmt)

            log_debug(f"Created eval run with id '{eval_run.run_id}'")

            return eval_run

        except Exception as e:
            log_error(f"Error creating eval run: {str(e)}")
            raise e

    def delete_eval_run(self, eval_run_id: str) -> None:
        """Delete an eval run from the database.

        Args:
            eval_run_id (str): The ID of the eval run to delete.
        """
        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                stmt = table.delete().where(table.c.run_id == eval_run_id)
                result = sess.execute(stmt)

                if result.rowcount == 0:
                    log_warning(f"No eval run found with ID: {eval_run_id}")
                else:
                    log_debug(f"Deleted eval run with ID: {eval_run_id}")

        except Exception as e:
            log_error(f"Error deleting eval run {eval_run_id}: {str(e)}")
            raise e

    def delete_eval_runs(self, eval_run_ids: List[str], user_id: Optional[str] = None) -> None:
        """Delete multiple eval runs from the database.

        Args:
            eval_run_ids (List[str]): List of eval run IDs to delete.
            user_id (Optional[str]): If set, only delete runs owned by this user.
        """
        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                stmt = table.delete().where(table.c.run_id.in_(eval_run_ids))
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = sess.execute(stmt)

                if result.rowcount == 0:
                    log_warning(f"No eval runs found with IDs: {eval_run_ids}")
                else:
                    log_debug(f"Deleted {result.rowcount} eval runs")

        except Exception as e:
            log_error(f"Error deleting eval runs {eval_run_ids}: {str(e)}")
            raise e

    def get_eval_run(
        self, eval_run_id: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[EvalRunRecord, Dict[str, Any]]]:
        """Get an eval run from the database.

        Args:
            eval_run_id (str): The ID of the eval run to get.
            deserialize (Optional[bool]): Whether to deserialize the eval run. Defaults to True.
            user_id (Optional[str]): If set, only return the run if owned by this user.

        Returns:
            Optional[Union[EvalRunRecord, Dict[str, Any]]]:
                - When deserialize=True: EvalRunRecord object
                - When deserialize=False: EvalRun dictionary

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return None

            with self.Session() as sess, sess.begin():
                stmt = select(table).where(table.c.run_id == eval_run_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = sess.execute(stmt).fetchone()
                if result is None:
                    return None

                eval_run_raw = dict(result._mapping)
                if not deserialize:
                    return eval_run_raw

                return EvalRunRecord.model_validate(eval_run_raw)

        except Exception as e:
            log_error(f"Exception getting eval run {eval_run_id}: {str(e)}")
            raise e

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
        """Get all eval runs from the database.

        Args:
            limit (Optional[int]): The maximum number of eval runs to return.
            page (Optional[int]): The page number.
            sort_by (Optional[str]): The column to sort by.
            sort_order (Optional[str]): The order to sort by.
            agent_id (Optional[str]): The ID of the agent to filter by.
            team_id (Optional[str]): The ID of the team to filter by.
            workflow_id (Optional[str]): The ID of the workflow to filter by.
            model_id (Optional[str]): The ID of the model to filter by.
            eval_type (Optional[List[EvalType]]): The type(s) of eval to filter by.
            filter_type (Optional[EvalFilterType]): Filter by component type (agent, team, workflow).
            deserialize (Optional[bool]): Whether to deserialize the eval runs. Defaults to True.
            user_id (Optional[str]): If set, only return runs owned by this user.
            status (Optional[str]): The suite status to filter by (PASS, FAIL, RUNNING, ERROR or CANCELLED).
            suite_id (Optional[str]): Only runs of this registered suite.

        Returns:
            Union[List[EvalRunRecord], Tuple[List[Dict[str, Any]], int]]:
                - When deserialize=True: List of EvalRunRecord objects
                - When deserialize=False: List of eval run dictionaries and the total count

        Raises:
            Exception: If an error occurs during retrieval.
        """
        validate_pagination(limit, page)
        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return [] if deserialize else ([], 0)

            with self.Session() as sess, sess.begin():
                stmt = select(table)

                # Filtering
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                if workflow_id is not None:
                    stmt = stmt.where(table.c.workflow_id == workflow_id)
                if model_id is not None:
                    stmt = stmt.where(table.c.model_id == model_id)
                if suite_id is not None:
                    stmt = stmt.where(table.c.eval_input["suite_id"].as_string() == suite_id)
                if status is not None:
                    stmt = stmt.where(table.c.eval_data["summary"]["status"].as_string() == status)
                if eval_type is not None and len(eval_type) > 0:
                    stmt = stmt.where(table.c.eval_type.in_(eval_type))
                if filter_type is not None:
                    if filter_type == EvalFilterType.AGENT:
                        stmt = stmt.where(table.c.agent_id.is_not(None))
                    elif filter_type == EvalFilterType.TEAM:
                        stmt = stmt.where(table.c.team_id.is_not(None))
                    elif filter_type == EvalFilterType.WORKFLOW:
                        stmt = stmt.where(table.c.workflow_id.is_not(None))

                # Get total count after applying filtering
                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = sess.execute(count_stmt).scalar()

                # Sorting
                if sort_by is None:
                    stmt = stmt.order_by(table.c.created_at.desc())
                else:
                    stmt = apply_sorting(stmt, table, sort_by, sort_order)

                # Paginating
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = sess.execute(stmt).fetchall()
                if not result:
                    return [] if deserialize else ([], 0)

                eval_runs_raw = [row._mapping for row in result]
                if not deserialize:
                    return eval_runs_raw, total_count

                return [EvalRunRecord.model_validate(row) for row in eval_runs_raw]

        except Exception as e:
            log_error(f"Exception getting eval runs: {str(e)}")
            raise e

    def rename_eval_run(
        self, eval_run_id: str, name: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[EvalRunRecord, Dict[str, Any]]]:
        """Upsert the name of an eval run in the database, returning raw dictionary.

        Args:
            eval_run_id (str): The ID of the eval run to update.
            name (str): The new name of the eval run.
            user_id (Optional[str]): If set, only rename the run if owned by this user.

        Returns:
            Optional[Dict[str, Any]]: The updated eval run, or None if the operation fails.

        Raises:
            Exception: If an error occurs during update.
        """
        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return None

            with self.Session() as sess, sess.begin():
                # Sanitize string field to remove null bytes
                sanitized_name = sanitize_postgres_string(name)
                stmt = (
                    table.update()
                    .where(table.c.run_id == eval_run_id)
                    .values(name=sanitized_name, updated_at=int(time.time()))
                )
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                sess.execute(stmt)

            eval_run_raw = self.get_eval_run(eval_run_id=eval_run_id, deserialize=deserialize, user_id=user_id)
            if not eval_run_raw or not deserialize:
                return eval_run_raw

            return EvalRunRecord.model_validate(eval_run_raw)

        except Exception as e:
            log_error(f"Error upserting eval run name {eval_run_id}: {str(e)}")
            raise e

    def update_eval_run_user_id(self, eval_run_id: str, user_id: str) -> None:
        """Set the owner (user_id) on an existing eval run.

        Args:
            eval_run_id (str): The ID of the eval run to update.
            user_id (str): The owner to set.
        """
        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                stmt = table.update().where(table.c.run_id == eval_run_id).values(user_id=user_id)
                sess.execute(stmt)

        except Exception as e:
            log_error(f"Error setting owner on eval run {eval_run_id}: {str(e)}")
            raise e

    def update_eval_run_data(self, eval_run_id: str, eval_data: Dict[str, Any]) -> None:
        """Replace the eval_data of an existing eval run.

        Args:
            eval_run_id (str): The ID of the eval run to update.
            eval_data (Dict[str, Any]): The eval data to store.
        """
        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                # Sanitize nested dicts/JSON fields
                sanitized_eval_data = sanitize_postgres_strings(eval_data)
                stmt = (
                    table.update()
                    .where(table.c.run_id == eval_run_id)
                    .values(eval_data=sanitized_eval_data, updated_at=int(time.time()))
                )
                sess.execute(stmt)

        except Exception as e:
            log_error(f"Error updating eval data on eval run {eval_run_id}: {str(e)}")
            raise e

    def update_eval_run_data_in_attempt(
        self, eval_run_id: str, eval_data: Dict[str, Any], expected_attempt: int
    ) -> "RunPersistOutcome":
        """Sync twin of AsyncPostgresDb.update_eval_run_data_in_attempt; see that docstring."""
        from agno.run.status_persist import RunPersistOutcome

        try:
            table = self._get_table(table_type="evals")
            if table is None:
                return RunPersistOutcome.MISSING
            with self.Session() as sess, sess.begin():
                row = sess.execute(
                    select(table.c.eval_data).where(table.c.run_id == eval_run_id).with_for_update()
                ).fetchone()
                if row is None:
                    return RunPersistOutcome.MISSING
                conflict = _eval_write_conflict(row[0] or {}, eval_data, expected_attempt)
                if conflict is not None:
                    return conflict
                sanitized_eval_data = sanitize_postgres_strings({**eval_data, "queue_attempt": expected_attempt})
                sess.execute(
                    table.update()
                    .where(table.c.run_id == eval_run_id)
                    .values(eval_data=sanitized_eval_data, updated_at=int(time.time()))
                )
                return RunPersistOutcome.UPDATED
        except Exception as e:
            log_error(f"Error updating eval data on eval run {eval_run_id}: {str(e)}")
            raise e

    # -- Migrations --

    def migrate_table_from_v1_to_v2(self, v1_db_schema: str, v1_table_name: str, v1_table_type: str):
        """Migrate all content in the given table to the right v2 table"""

        from agno.db.migrations.v1_to_v2 import (
            get_all_table_content,
            parse_agent_sessions,
            parse_memories,
            parse_team_sessions,
            parse_workflow_sessions,
        )

        # Get all content from the old table
        old_content: list[dict[str, Any]] = get_all_table_content(
            db=self,
            db_schema=v1_db_schema,
            table_name=v1_table_name,
        )
        if not old_content:
            log_info(f"No content to migrate from table {v1_table_name}")
            return

        # Parse the content into the new format
        memories: List[UserMemory] = []
        sessions: Sequence[Union[AgentSession, TeamSession, WorkflowSession]] = []
        if v1_table_type == "agent_sessions":
            sessions = parse_agent_sessions(old_content)
        elif v1_table_type == "team_sessions":
            sessions = parse_team_sessions(old_content)
        elif v1_table_type == "workflow_sessions":
            sessions = parse_workflow_sessions(old_content)
        elif v1_table_type == "memories":
            memories = parse_memories(old_content)
        else:
            raise ValueError(f"Invalid table type: {v1_table_type}")

        # Insert the new content into the new table
        if v1_table_type == "agent_sessions":
            for session in sessions:
                self.upsert_session(session)
            log_info(f"Migrated {len(sessions)} Agent sessions to table: {self.session_table_name}")

        elif v1_table_type == "team_sessions":
            for session in sessions:
                self.upsert_session(session)
            log_info(f"Migrated {len(sessions)} Team sessions to table: {self.session_table_name}")

        elif v1_table_type == "workflow_sessions":
            for session in sessions:
                self.upsert_session(session)
            log_info(f"Migrated {len(sessions)} Workflow sessions to table: {self.session_table_name}")

        elif v1_table_type == "memories":
            for memory in memories:
                self.upsert_user_memory(memory)
            log_info(f"Migrated {len(memories)} memories to table: {self.memory_table}")

    # --- Traces ---
    def _get_traces_base_query(self, table: Table, spans_table: Optional[Table] = None):
        """Build base query for traces with aggregated span counts.

        Args:
            table: The traces table.
            spans_table: The spans table (optional).

        Returns:
            SQLAlchemy select statement with total_spans and error_count calculated dynamically.
        """
        from sqlalchemy import case, literal

        if spans_table is not None:
            # JOIN with spans table to calculate total_spans and error_count
            return (
                select(
                    table,
                    func.coalesce(func.count(spans_table.c.span_id), 0).label("total_spans"),
                    func.coalesce(func.sum(case((spans_table.c.status_code == "ERROR", 1), else_=0)), 0).label(
                        "error_count"
                    ),
                )
                .select_from(table.outerjoin(spans_table, table.c.trace_id == spans_table.c.trace_id))
                .group_by(table.c.trace_id)
            )
        else:
            # Fallback if spans table doesn't exist
            return select(table, literal(0).label("total_spans"), literal(0).label("error_count"))

    def _get_trace_component_level_expr(self, workflow_id_col, team_id_col, agent_id_col, name_col):
        """Build a SQL CASE expression that returns the component level for a trace.

        Component levels (higher = more important):
            - 3: Workflow root (.run or .arun with workflow_id)
            - 2: Team root (.run or .arun with team_id)
            - 1: Agent root (.run or .arun with agent_id)
            - 0: Child span (not a root)

        Args:
            workflow_id_col: SQL column/expression for workflow_id
            team_id_col: SQL column/expression for team_id
            agent_id_col: SQL column/expression for agent_id
            name_col: SQL column/expression for name

        Returns:
            SQLAlchemy CASE expression returning the component level as an integer.
        """
        is_root_name = or_(name_col.contains(".run"), name_col.contains(".arun"))

        return case(
            # Workflow root (level 3)
            (and_(workflow_id_col.isnot(None), is_root_name), 3),
            # Team root (level 2)
            (and_(team_id_col.isnot(None), is_root_name), 2),
            # Agent root (level 1)
            (and_(agent_id_col.isnot(None), is_root_name), 1),
            # Child span or unknown (level 0)
            else_=0,
        )

    def upsert_trace(self, trace: "Trace") -> None:
        """Create or update a single trace record in the database.

        Uses INSERT ... ON CONFLICT DO UPDATE (upsert) to handle concurrent inserts
        atomically and avoid race conditions.

        Args:
            trace: The Trace object to store (one per trace_id).
        """
        try:
            table = self._get_table(table_type="traces", create_table_if_not_found=True)
            if table is None:
                return

            trace_dict = trace.to_dict()
            trace_dict.pop("total_spans", None)
            trace_dict.pop("error_count", None)
            # Sanitize string fields and nested JSON structures
            if trace_dict.get("name"):
                trace_dict["name"] = sanitize_postgres_string(trace_dict["name"])
            if trace_dict.get("status"):
                trace_dict["status"] = sanitize_postgres_string(trace_dict["status"])
            # Sanitize any nested dict/JSON fields
            trace_dict = cast(Dict[str, Any], sanitize_postgres_strings(trace_dict))

            with self.Session() as sess, sess.begin():
                # Use upsert to handle concurrent inserts atomically
                # On conflict, update fields while preserving existing non-null context values
                # and keeping the earliest start_time
                insert_stmt = postgresql.insert(table).values(trace_dict)

                # Build component level expressions for comparing trace priority
                new_level = self._get_trace_component_level_expr(
                    insert_stmt.excluded.workflow_id,
                    insert_stmt.excluded.team_id,
                    insert_stmt.excluded.agent_id,
                    insert_stmt.excluded.name,
                )
                existing_level = self._get_trace_component_level_expr(
                    table.c.workflow_id,
                    table.c.team_id,
                    table.c.agent_id,
                    table.c.name,
                )

                # Build the ON CONFLICT DO UPDATE clause
                # Use LEAST for start_time, GREATEST for end_time to capture full trace duration
                # Use COALESCE to preserve existing non-null context values
                upsert_stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["trace_id"],
                    set_={
                        "end_time": func.greatest(table.c.end_time, insert_stmt.excluded.end_time),
                        "start_time": func.least(table.c.start_time, insert_stmt.excluded.start_time),
                        "duration_ms": func.extract(
                            "epoch",
                            func.cast(
                                func.greatest(table.c.end_time, insert_stmt.excluded.end_time),
                                TIMESTAMP(timezone=True),
                            )
                            - func.cast(
                                func.least(table.c.start_time, insert_stmt.excluded.start_time),
                                TIMESTAMP(timezone=True),
                            ),
                        )
                        * 1000,
                        "status": insert_stmt.excluded.status,
                        # Update name only if new trace is from a higher-level component
                        # Priority: workflow (3) > team (2) > agent (1) > child spans (0)
                        "name": case(
                            (new_level > existing_level, insert_stmt.excluded.name),
                            else_=table.c.name,
                        ),
                        # Preserve existing non-null context values: COALESCE returns
                        # the first non-null arg, so put the existing column first.
                        # Otherwise a later upsert from a child span (e.g. a post-hook
                        # agent's run with a different session_id) would overwrite
                        # the trace's already-correct context.
                        "run_id": func.coalesce(table.c.run_id, insert_stmt.excluded.run_id),
                        "session_id": func.coalesce(table.c.session_id, insert_stmt.excluded.session_id),
                        "user_id": func.coalesce(table.c.user_id, insert_stmt.excluded.user_id),
                        "agent_id": func.coalesce(table.c.agent_id, insert_stmt.excluded.agent_id),
                        "team_id": func.coalesce(table.c.team_id, insert_stmt.excluded.team_id),
                        "workflow_id": func.coalesce(table.c.workflow_id, insert_stmt.excluded.workflow_id),
                    },
                )
                sess.execute(upsert_stmt)

        except Exception as e:
            log_error(f"Error creating trace: {str(e)}")
            # Don't raise - tracing should not break the main application flow

    def get_trace(
        self,
        trace_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ):
        """Get a single trace by trace_id or other filters.

        Args:
            trace_id: The unique trace identifier.
            run_id: Filter by run ID (returns first match).

        Returns:
            Optional[Trace]: The trace if found, None otherwise.

        Note:
            If multiple filters are provided, trace_id takes precedence.
            For other filters, the most recent trace is returned.
        """
        try:
            from agno.tracing.schemas import Trace

            table = self._get_table(table_type="traces")
            if table is None:
                return None

            # Get spans table for JOIN
            spans_table = self._get_table(table_type="spans")

            with self.Session() as sess:
                # Build query with aggregated span counts
                stmt = self._get_traces_base_query(table, spans_table)

                if trace_id:
                    stmt = stmt.where(table.c.trace_id == trace_id)
                elif run_id:
                    stmt = stmt.where(table.c.run_id == run_id)
                else:
                    log_debug("get_trace called without any filter parameters")
                    return None

                # Order by most recent and get first result
                stmt = stmt.order_by(table.c.start_time.desc()).limit(1)
                result = sess.execute(stmt).fetchone()

                if result:
                    return Trace.from_dict(dict(result._mapping))
                return None

        except Exception as e:
            log_error(f"Error getting trace: {str(e)}")
            return None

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
            status: Filter by status (OK, ERROR, UNSET).
            start_time: Filter traces starting after this datetime.
            end_time: Filter traces ending before this datetime.
            limit: Maximum number of traces to return per page.
            page: Page number (1-indexed).
            filter_expr: Advanced filter expression dict (from FilterExpr.to_dict()).

        Returns:
            tuple[List[Trace], int]: Tuple of (list of matching traces, total count).
        """
        try:
            from agno.tracing.schemas import Trace

            table = self._get_table(table_type="traces")
            if table is None:
                log_debug("Traces table not found")
                return [], 0

            # Get spans table for JOIN
            spans_table = self._get_table(table_type="spans")

            with self.Session() as sess:
                # Build base query with aggregated span counts
                base_stmt = self._get_traces_base_query(table, spans_table)

                # Apply filters
                if run_id:
                    base_stmt = base_stmt.where(table.c.run_id == run_id)
                if session_id:
                    base_stmt = base_stmt.where(table.c.session_id == session_id)
                if user_id is not None:
                    base_stmt = base_stmt.where(table.c.user_id == user_id)
                if agent_id:
                    base_stmt = base_stmt.where(table.c.agent_id == agent_id)
                if team_id:
                    base_stmt = base_stmt.where(table.c.team_id == team_id)
                if workflow_id:
                    base_stmt = base_stmt.where(table.c.workflow_id == workflow_id)
                if status:
                    base_stmt = base_stmt.where(table.c.status == status)
                if start_time:
                    # Convert datetime to ISO string for comparison
                    base_stmt = base_stmt.where(table.c.start_time >= start_time.isoformat())
                if end_time:
                    # Convert datetime to ISO string for comparison
                    base_stmt = base_stmt.where(table.c.end_time <= end_time.isoformat())

                # Apply advanced filter expression
                if filter_expr:
                    try:
                        from agno.db.filter_converter import TRACE_COLUMNS, filter_expr_to_sqlalchemy

                        base_stmt = base_stmt.where(
                            filter_expr_to_sqlalchemy(filter_expr, table, allowed_columns=TRACE_COLUMNS)
                        )
                    except ValueError:
                        # Re-raise ValueError for proper 400 response at API layer
                        raise
                    except (KeyError, TypeError) as e:
                        raise ValueError(f"Invalid filter expression: {e}") from e

                # Get total count
                count_stmt = select(func.count()).select_from(base_stmt.alias())
                total_count = sess.execute(count_stmt).scalar() or 0

                # Apply pagination
                offset = (page - 1) * limit if page and limit else 0
                paginated_stmt = base_stmt.order_by(table.c.start_time.desc()).limit(limit).offset(offset)

                results = sess.execute(paginated_stmt).fetchall()

                traces = [Trace.from_dict(dict(row._mapping)) for row in results]
                return traces, total_count

        except Exception as e:
            log_error(f"Error getting traces: {str(e)}")
            return [], 0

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
                the original output shape, ordered by last activity. "agent", "team" and
                "workflow" group by the corresponding component id, add duration and
                error aggregates, and are ordered by total_traces descending; traces
                without the grouping id are excluded. "endpoint" groups traces that
                carry no component id at all (HTTP/MCP entrypoint wrappers) by trace
                name, with the same aggregates.

        Returns:
            tuple[List[Dict], int]: Tuple of (list of stats dicts, total count).
                With group_by="session", each dict contains: session_id, user_id,
                agent_id, team_id, workflow_id, total_traces, first_trace_at, last_trace_at.
                With a component grouping, each dict contains: <group>_id, total_traces,
                total_sessions, avg_duration_ms, p95_duration_ms, max_duration_ms,
                error_traces (traces with status ERROR), first_trace_at, last_trace_at.
                With group_by="endpoint", the grouping key is name instead of <group>_id.
        """
        if group_by not in ("session", "agent", "team", "workflow", "endpoint"):
            raise ValueError(f"Invalid group_by value: {group_by!r}. Allowed: session, agent, team, workflow, endpoint")

        try:
            table = self._get_table(table_type="traces")
            if table is None:
                log_debug("Traces table not found")
                return [], 0

            with self.Session() as sess:
                if group_by == "session":
                    # Build base query grouped by session_id
                    base_stmt = (
                        select(
                            table.c.session_id,
                            func.max(table.c.user_id).label("user_id"),
                            func.max(table.c.agent_id).label("agent_id"),
                            func.max(table.c.team_id).label("team_id"),
                            func.max(table.c.workflow_id).label("workflow_id"),
                            func.count(table.c.trace_id).label("total_traces"),
                            func.min(table.c.created_at).label("first_trace_at"),
                            func.max(table.c.created_at).label("last_trace_at"),
                        )
                        .where(table.c.session_id.isnot(None))  # Only sessions with session_id
                        .group_by(table.c.session_id)
                    )
                else:
                    if group_by == "endpoint":
                        # Endpoint-level traces (HTTP/MCP entrypoint wrappers) carry no component ids
                        group_column = table.c.name
                        group_label = "name"
                        group_filter = and_(
                            table.c.agent_id.is_(None),
                            table.c.team_id.is_(None),
                            table.c.workflow_id.is_(None),
                        )
                    else:
                        group_column = {
                            "agent": table.c.agent_id,
                            "team": table.c.team_id,
                            "workflow": table.c.workflow_id,
                        }[group_by]
                        group_label = f"{group_by}_id"
                        group_filter = group_column.isnot(None)  # Only traces attributed to the grouping component
                    base_stmt = (
                        select(
                            group_column.label(group_label),
                            func.count(table.c.trace_id).label("total_traces"),
                            func.count(distinct(table.c.session_id)).label("total_sessions"),
                            func.avg(table.c.duration_ms).label("avg_duration_ms"),
                            func.percentile_cont(0.95).within_group(table.c.duration_ms).label("p95_duration_ms"),
                            func.max(table.c.duration_ms).label("max_duration_ms"),
                            func.sum(case((table.c.status == "ERROR", 1), else_=0)).label("error_traces"),
                            func.min(table.c.created_at).label("first_trace_at"),
                            func.max(table.c.created_at).label("last_trace_at"),
                        )
                        .where(group_filter)
                        .group_by(group_column)
                    )

                # Apply filters
                if user_id is not None:
                    base_stmt = base_stmt.where(table.c.user_id == user_id)
                if workflow_id:
                    base_stmt = base_stmt.where(table.c.workflow_id == workflow_id)
                if team_id:
                    base_stmt = base_stmt.where(table.c.team_id == team_id)
                if agent_id:
                    base_stmt = base_stmt.where(table.c.agent_id == agent_id)
                if start_time:
                    # Convert datetime to ISO string for comparison
                    base_stmt = base_stmt.where(table.c.created_at >= start_time.isoformat())
                if end_time:
                    # Convert datetime to ISO string for comparison
                    base_stmt = base_stmt.where(table.c.created_at <= end_time.isoformat())

                # Apply advanced filter expression
                if filter_expr:
                    try:
                        from agno.db.filter_converter import TRACE_COLUMNS, filter_expr_to_sqlalchemy

                        base_stmt = base_stmt.where(
                            filter_expr_to_sqlalchemy(filter_expr, table, allowed_columns=TRACE_COLUMNS)
                        )
                    except ValueError:
                        # Re-raise ValueError for proper 400 response at API layer
                        raise
                    except (KeyError, TypeError) as e:
                        raise ValueError(f"Invalid filter expression: {e}") from e

                # Get total count of groups
                count_stmt = select(func.count()).select_from(base_stmt.alias())
                total_count = sess.execute(count_stmt).scalar() or 0

                # Apply pagination and ordering
                offset = (page - 1) * limit if page and limit else 0
                order_by: List[Any] = (
                    [func.max(table.c.created_at).desc()]
                    if group_by == "session"
                    else [func.count(table.c.trace_id).desc(), group_column]
                )
                paginated_stmt = base_stmt.order_by(*order_by).limit(limit).offset(offset)

                results = sess.execute(paginated_stmt).fetchall()

                # Convert to list of dicts with datetime objects
                stats_list = []
                for row in results:
                    # Parse ISO format strings to datetime objects
                    first_trace_at = datetime.fromisoformat(row.first_trace_at.replace("Z", "+00:00"))
                    last_trace_at = datetime.fromisoformat(row.last_trace_at.replace("Z", "+00:00"))

                    if group_by == "session":
                        stats_list.append(
                            {
                                "session_id": row.session_id,
                                "user_id": row.user_id,
                                "agent_id": row.agent_id,
                                "team_id": row.team_id,
                                "workflow_id": row.workflow_id,
                                "total_traces": row.total_traces,
                                "first_trace_at": first_trace_at,
                                "last_trace_at": last_trace_at,
                            }
                        )
                    else:
                        stats_list.append(
                            {
                                group_label: getattr(row, group_label),
                                "total_traces": row.total_traces,
                                "total_sessions": row.total_sessions,
                                "avg_duration_ms": round(float(row.avg_duration_ms), 1)
                                if row.avg_duration_ms is not None
                                else None,
                                "p95_duration_ms": round(float(row.p95_duration_ms), 1)
                                if row.p95_duration_ms is not None
                                else None,
                                "max_duration_ms": row.max_duration_ms,
                                "error_traces": row.error_traces,
                                "first_trace_at": first_trace_at,
                                "last_trace_at": last_trace_at,
                            }
                        )

                return stats_list, total_count

        except Exception as e:
            log_error(f"Error getting trace stats: {str(e)}")
            return [], 0

    # --- Spans ---
    def create_span(self, span: "Span") -> None:
        """Create a single span in the database.

        Args:
            span: The Span object to store.
        """
        try:
            table = self._get_table(table_type="spans", create_table_if_not_found=True)
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                span_dict = span.to_dict()
                # Sanitize string fields and nested JSON structures
                if span_dict.get("name"):
                    span_dict["name"] = sanitize_postgres_string(span_dict["name"])
                if span_dict.get("status_code"):
                    span_dict["status_code"] = sanitize_postgres_string(span_dict["status_code"])
                # Sanitize any nested dict/JSON fields
                span_dict = cast(Dict[str, Any], sanitize_postgres_strings(span_dict))
                stmt = postgresql.insert(table).values(span_dict)
                sess.execute(stmt)

        except Exception as e:
            log_error(f"Error creating span: {str(e)}")

    def create_spans(self, spans: List) -> None:
        """Create multiple spans in the database as a batch.

        Args:
            spans: List of Span objects to store.
        """
        if not spans:
            return

        try:
            table = self._get_table(table_type="spans", create_table_if_not_found=True)
            if table is None:
                return

            with self.Session() as sess, sess.begin():
                for span in spans:
                    span_dict = span.to_dict()
                    # Sanitize string fields and nested JSON structures
                    if span_dict.get("name"):
                        span_dict["name"] = sanitize_postgres_string(span_dict["name"])
                    if span_dict.get("status_code"):
                        span_dict["status_code"] = sanitize_postgres_string(span_dict["status_code"])
                    # Sanitize any nested dict/JSON fields
                    span_dict = sanitize_postgres_strings(span_dict)
                    stmt = postgresql.insert(table).values(span_dict)
                    sess.execute(stmt)

        except Exception as e:
            log_error(f"Error creating spans batch: {str(e)}")

    def get_span(self, span_id: str):
        """Get a single span by its span_id.

        Args:
            span_id: The unique span identifier.

        Returns:
            Optional[Span]: The span if found, None otherwise.
        """
        try:
            from agno.tracing.schemas import Span

            table = self._get_table(table_type="spans")
            if table is None:
                return None

            with self.Session() as sess:
                stmt = select(table).where(table.c.span_id == span_id)
                result = sess.execute(stmt).fetchone()
                if result:
                    return Span.from_dict(dict(result._mapping))
                return None

        except Exception as e:
            log_error(f"Error getting span: {str(e)}")
            return None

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
        try:
            from agno.tracing.schemas import Span

            table = self._get_table(table_type="spans")
            if table is None:
                return []

            with self.Session() as sess:
                stmt = select(table)

                # Apply filters
                if trace_id:
                    stmt = stmt.where(table.c.trace_id == trace_id)
                if parent_span_id:
                    stmt = stmt.where(table.c.parent_span_id == parent_span_id)

                if limit:
                    stmt = stmt.limit(limit)

                results = sess.execute(stmt).fetchall()
                return [Span.from_dict(dict(row._mapping)) for row in results]

        except Exception as e:
            log_error(f"Error getting spans: {str(e)}")
            return []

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
        """Get span statistics aggregated SQL-side by span name and span type.

        Only span names, durations and status are aggregated. The span attributes
        payload, which can hold full conversation content, is never selected — the
        single "openinference.span.kind" key is extracted in SQL as the span type.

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
        try:
            table = self._get_table(table_type="spans")
            if table is None:
                log_debug("Spans table not found")
                return [], 0

            span_type_col = table.c.attributes["openinference.span.kind"].astext

            total_calls_col = func.count(table.c.span_id)
            avg_duration_col = func.avg(table.c.duration_ms)
            p95_duration_col = func.percentile_cont(0.95).within_group(table.c.duration_ms)
            max_duration_col = func.max(table.c.duration_ms)
            error_count_col = func.sum(case((table.c.status_code == "ERROR", 1), else_=0))
            last_called_at_col = func.max(table.c.start_time)

            with self.Session() as sess:
                stmt = select(
                    table.c.name,
                    span_type_col.label("span_type"),
                    total_calls_col.label("total_calls"),
                    avg_duration_col.label("avg_duration_ms"),
                    p95_duration_col.label("p95_duration_ms"),
                    max_duration_col.label("max_duration_ms"),
                    error_count_col.label("error_count"),
                    last_called_at_col.label("last_called_at"),
                ).group_by(table.c.name, span_type_col)

                # Component filters live on the traces table
                if agent_id or team_id or workflow_id:
                    traces_table = self._get_table(table_type="traces")
                    if traces_table is None:
                        log_debug("Traces table not found")
                        return [], 0
                    stmt = stmt.select_from(table.join(traces_table, table.c.trace_id == traces_table.c.trace_id))
                    if agent_id:
                        stmt = stmt.where(traces_table.c.agent_id == agent_id)
                    if team_id:
                        stmt = stmt.where(traces_table.c.team_id == team_id)
                    if workflow_id:
                        stmt = stmt.where(traces_table.c.workflow_id == workflow_id)

                if start_time:
                    # Convert datetime to ISO string for comparison
                    stmt = stmt.where(table.c.start_time >= start_time.isoformat())
                if end_time:
                    # Convert datetime to ISO string for comparison
                    stmt = stmt.where(table.c.start_time <= end_time.isoformat())
                if name:
                    stmt = stmt.where(table.c.name == name)
                if span_type:
                    stmt = stmt.where(span_type_col == span_type)

                # Get total count of groups
                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = sess.execute(count_stmt).scalar() or 0

                sort_columns = {
                    "total_calls": total_calls_col,
                    "avg_duration_ms": avg_duration_col,
                    "p95_duration_ms": p95_duration_col,
                    "max_duration_ms": max_duration_col,
                    "error_count": error_count_col,
                    "last_called_at": last_called_at_col,
                }
                sort_col = sort_columns.get(sort_by)
                if sort_col is None:
                    log_debug(f"Invalid sort field: '{sort_by}'. Sorting by total_calls.")
                    sort_col = total_calls_col
                order_by = sort_col.asc() if sort_order == "asc" else sort_col.desc()

                offset = (page - 1) * limit if page and limit else 0
                paginated_stmt = stmt.order_by(order_by, table.c.name, span_type_col).limit(limit).offset(offset)

                results = sess.execute(paginated_stmt).fetchall()

                stats_list = []
                for row in results:
                    last_called_at = (
                        datetime.fromisoformat(row.last_called_at.replace("Z", "+00:00"))
                        if row.last_called_at
                        else None
                    )
                    stats_list.append(
                        {
                            "name": row.name,
                            "span_type": row.span_type,
                            "total_calls": row.total_calls,
                            "avg_duration_ms": round(float(row.avg_duration_ms), 1)
                            if row.avg_duration_ms is not None
                            else None,
                            "p95_duration_ms": round(float(row.p95_duration_ms), 1)
                            if row.p95_duration_ms is not None
                            else None,
                            "max_duration_ms": row.max_duration_ms,
                            "error_count": row.error_count,
                            "last_called_at": last_called_at,
                        }
                    )

                return stats_list, total_count

        except Exception as e:
            log_error(f"Error getting span stats: {str(e)}")
            return [], 0

    # --- Components ---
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
            component_type: Optional type filter (agent|team|workflow).
            user_id: If set, return the component only if this user may see it:
                owned by them, unowned (shared), or published.
            include_deleted: Also return an archived (soft-deleted) row.

        Returns:
            Component dictionary or None if not found.
        """
        try:
            table = self._get_table(table_type="components")
            if table is None:
                return None

            with self.Session() as sess:
                stmt = select(table).where(table.c.component_id == component_id)
                if not include_deleted:
                    stmt = stmt.where(table.c.deleted_at.is_(None))

                if component_type is not None:
                    stmt = stmt.where(table.c.component_type == component_type.value)
                if user_id is not None:
                    # Catalog visibility, stated once for every scoped catalog read:
                    # a scoped caller sees its own rows, unowned (shared) rows, and any
                    # component carrying a published version. Publishing is what puts a
                    # component on the platform; a draft stays private to its owner.
                    # Visibility only -- mutation stays owner-scoped, because user_id
                    # remains a plain WHERE filter on every write.
                    stmt = stmt.where(
                        or_(
                            table.c.user_id == user_id,
                            table.c.user_id.is_(None),
                            # Live published rows only. Archiving is the off-switch:
                            # it withdraws a component from every other user even
                            # under include_deleted, which relaxes the tombstone
                            # filter for the OWNER's own history, never across owners.
                            and_(
                                table.c.current_version.isnot(None),
                                table.c.deleted_at.is_(None),
                            ),
                        )
                    )

                row = sess.execute(stmt).mappings().one_or_none()
                return dict(row) if row else None

        except Exception as e:
            log_error(f"Error getting component: {str(e)}")
            raise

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
        """
        metadata = component_config_without_credentials(metadata)
        try:
            table = self._get_table(table_type="components", create_table_if_not_found=True)
            if table is None:
                raise ValueError("Components table not found")

            # Resolved outside the transaction: _get_table may open its own.
            configs_table = self._get_table(table_type="component_configs") if current_version is not None else None

            with self.Session() as sess, sess.begin():
                existing_stmt = select(table).where(table.c.component_id == component_id)
                if user_id is not None:
                    existing_stmt = existing_stmt.where(table.c.user_id == user_id)
                existing = sess.execute(existing_stmt).fetchone()
                if existing is None:
                    # The row may exist under another owner: fail closed rather than collide on the PK
                    if user_id is not None:
                        unscoped = sess.execute(
                            select(table.c.component_id).where(table.c.component_id == component_id)
                        ).fetchone()
                        if unscoped is not None:
                            raise ValueError(f"Component {component_id} not found")

                    # Create new component
                    if component_type is None:
                        raise ValueError("component_type is required when creating a new component")

                    sess.execute(
                        table.insert().values(
                            component_id=component_id,
                            component_type=component_type.value,
                            name=name,
                            user_id=user_id,
                            description=description,
                            current_version=None,
                            metadata=metadata,
                            created_at=int(time.time()),
                        )
                    )
                    log_debug(f"Created component {component_id}")

                elif existing.deleted_at is not None:
                    # Archived ids are reserved and their rows immutable. The old
                    # implicit reactivation let a create silently inherit a dead
                    # component's history; restore is explicit now.
                    raise ComponentArchivedError(
                        f"Component {component_id} is archived; restore it explicitly before writing to it"
                    )

                else:
                    # Update existing
                    updates: Dict[str, Any] = {"updated_at": int(time.time())}
                    if component_type is not None:
                        # A component's type is part of its identity, not a
                        # field: it decides the run endpoint every schedule
                        # stores, which loader rebuilds it, and how every
                        # stored reference resolves. Rewriting it silently
                        # invalidates all of them - and the archive cascade,
                        # which matches on (type, id), would then miss the very
                        # schedules it exists to disable. Create a new
                        # component instead.
                        if str(existing.component_type) != str(component_type.value):
                            raise ValueError(
                                f"Cannot change component {component_id} from {existing.component_type} "
                                f"to {component_type.value}; a component's type is fixed at creation."
                            )
                        updates["component_type"] = component_type.value
                    if name is not None:
                        updates["name"] = name
                    if description is not None:
                        updates["description"] = description
                    if current_version is not None:
                        # The current pointer names what the platform runs, and
                        # what every actor can see: the catalog's visibility
                        # predicate reads "has a current version" as published.
                        # So the same invariant set_current_version enforces is
                        # enforced here - the version must exist and be
                        # published - or this writer becomes the way around it.
                        if configs_table is not None:
                            target_stage = sess.execute(
                                select(configs_table.c.stage).where(
                                    configs_table.c.component_id == component_id,
                                    configs_table.c.version == current_version,
                                )
                            ).scalar()
                            if target_stage == DELETED_CONFIG_STAGE:
                                raise ValueError(
                                    f"Cannot set deleted config {component_id} v{current_version} as current"
                                )
                            if target_stage is None:
                                raise ValueError(
                                    f"Cannot set missing config {component_id} v{current_version} as current"
                                )
                            if target_stage != "published":
                                raise ValueError(
                                    f"Cannot set draft config {component_id} v{current_version} as current. "
                                    "Only published configs can be current."
                                )
                        updates["current_version"] = current_version
                    if metadata is not None:
                        updates["metadata"] = metadata

                    # deleted_at is re-asserted on the UPDATE itself: the
                    # archived pre-check above is check-then-write, so a
                    # concurrent archive committing in the gap must fail this
                    # write rather than be overtaken by it.
                    update_result = sess.execute(
                        table.update()
                        .where(
                            table.c.component_id == component_id,
                            table.c.deleted_at.is_(None),
                        )
                        .values(**updates)
                    )
                    if update_result.rowcount == 0:
                        raise ComponentArchivedError(
                            f"Component {component_id} is archived; restore it explicitly before writing to it"
                        )
                    log_debug(f"Updated component {component_id}")

                # The answer is read inside the transaction that wrote it, and
                # without the archived filter. A read taken after the commit can
                # be overtaken by an archive on another connection - on Postgres
                # that archiver is queued on the row lock this transaction just
                # released - and reporting a committed write as a failure hands
                # the caller a 4xx for a write that landed.
                written = sess.execute(select(table).where(table.c.component_id == component_id)).fetchone()
                if written is None:
                    raise ValueError(f"Failed to get component {component_id} after upsert")
                result = dict(written._mapping)

            return result

        except Exception as e:
            log_error(f"Error upserting component: {str(e)}")
            raise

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

        Every schedule aimed at the component is disabled in the same
        transaction, so no delete surface can leave a schedule firing at a
        target that is gone; a cascade failure rolls the delete back.

        Args:
            component_id: The component ID.
            hard_delete: If True, permanently delete rows and links. Otherwise archive.
            user_id: If set, only delete the component if owned by this user.
            expected_current_version: Optional CAS guard on current_version.
            require_no_dependents: Refuse when other components pin this one.

        Returns:
            True if deleted, False if not found.
        """
        try:
            components_table = self._get_table(table_type="components")
            configs_table = self._get_table(table_type="component_configs")
            links_table = self._get_table(table_type="component_links")
            schedules_table = self._get_table(table_type="schedules")

            if components_table is None:
                return False

            # Scope to owner: a non-owner must not delete the component or its configs/links.
            if user_id is not None:
                # Reads treat unowned as shared, but delete stays strict: only the owner (or admin) removes it
                component = self.get_component(component_id, user_id=user_id, include_deleted=hard_delete)
                if component is None or component.get("user_id") != user_id:
                    return False

            if require_no_dependents:
                # An archive breaks only live parents; a hard delete breaks even an
                # archived parent's history, so it checks every link. This read is
                # the early, friendly refusal; the one that cannot be overtaken
                # runs after the write below.
                # Scoped to parents this caller owns (plus unowned ones).
                # Publishing shares a component for composing, so any other
                # tenant can pin it from a draft the owner can never see, edit
                # or reach - and an unscoped veto would then make the owner's
                # own component permanently unarchivable, with the blocking id
                # redacted out of the message. A parent the caller cannot act
                # on does not get to veto; archiving is exactly the signal that
                # such a parent must stop resolving. An unscoped caller (an
                # operator) still sees every parent.
                dependents = self.get_dependents(
                    component_id, active_parents_only=not hard_delete, parent_user_id=user_id
                )
                if dependents:
                    parents = sorted(
                        {str(d["parent_component_id"]) for d in dependents if d.get("parent_component_id")}
                    )
                    raise ComponentDependencyError(
                        f"Cannot delete {component_id}: referenced by {', '.join(str(x) for x in parents)}"
                    )

            with self.Session() as sess, sess.begin():
                # Locked read (a row lock on Postgres): the guard is decided
                # before any row goes, so a raced pointer move conflicts instead
                # of interleaving with the deletes below, and a concurrent
                # writer pinning this component serializes on the same row.
                row = sess.execute(
                    select(
                        components_table.c.current_version,
                        components_table.c.component_type,
                        components_table.c.user_id,
                    )
                    .where(components_table.c.component_id == component_id)
                    .with_for_update()
                ).fetchone()
                if row is None:
                    return False
                # The scope above is the friendly early exit, read on its own
                # connection; this is the one that cannot be overtaken. Ids are
                # caller-chosen and reusable, so a component freed and
                # re-claimed by another owner in the gap must not be deleted
                # under the first caller's authority.
                if user_id is not None and row.user_id != user_id:
                    return False
                component_type = str(row.component_type)
                if expected_current_version is not None and not current_version_matches(
                    row.current_version, expected_current_version
                ):
                    raise ComponentVersionConflictError(
                        f"Component {component_id} current version is {row.current_version}, "
                        f"expected {expected_current_version}"
                    )

                if hard_delete:
                    # FK order: links and configs go before the component row
                    # (the FKs have no ON DELETE CASCADE, so the reverse order
                    # violates them on every populated component). The guard
                    # was taken as a locked read above; the predicate on the
                    # final DELETE is the belt over that lock.
                    if links_table is not None:
                        # This component's OWN outgoing pins go first. They are
                        # not the evidence the guard below reads, and deleting
                        # them takes the write lock, which is what makes that
                        # read see a parent committed since the friendly
                        # pre-read - the same reason the archive branch
                        # re-asserts after its UPDATE rather than before it.
                        sess.execute(links_table.delete().where(links_table.c.parent_component_id == component_id))
                    if require_no_dependents:
                        # Same check-then-write gap the archive branch closes,
                        # and it has to run while the incoming links still
                        # exist: those rows ARE the evidence. Raising here rolls
                        # the whole delete back.
                        self._refuse_if_dependents(
                            sess,
                            links_table,
                            components_table,
                            configs_table,
                            component_id,
                            active_parents_only=False,
                            parent_user_id=user_id,
                        )
                    if links_table is not None:
                        sess.execute(links_table.delete().where(links_table.c.child_component_id == component_id))
                    if configs_table is not None:
                        sess.execute(configs_table.delete().where(configs_table.c.component_id == component_id))
                    component_delete = components_table.delete().where(components_table.c.component_id == component_id)
                    if user_id is not None:
                        component_delete = component_delete.where(components_table.c.user_id == user_id)
                    if expected_current_version is not None:
                        component_delete = component_delete.where(
                            current_version_guard_clause(components_table.c.current_version, expected_current_version)
                        )
                    result = sess.execute(component_delete)
                    if result.rowcount == 0 and expected_current_version is not None:
                        raise ComponentVersionConflictError(
                            f"Component {component_id} current version changed; expected {expected_current_version}"
                        )
                else:
                    # Archive: stamp deleted_at on a live row only, so the call is
                    # idempotent-visible (a second archive returns False). The
                    # guard rides the UPDATE, so a raced pointer move conflicts
                    # instead of archiving the wrong state.
                    now = int(time.time())
                    archive_update = (
                        components_table.update()
                        .where(
                            components_table.c.component_id == component_id,
                            components_table.c.deleted_at.is_(None),
                        )
                        .values(deleted_at=now, updated_at=now)
                    )
                    if user_id is not None:
                        # The scope rides the WRITE, not just the reads above:
                        # the locked read is still check-then-write against an
                        # id that was hard-deleted and re-claimed by another
                        # owner in the gap, and this UPDATE would otherwise
                        # match that new row.
                        archive_update = archive_update.where(components_table.c.user_id == user_id)
                    if expected_current_version is not None:
                        archive_update = archive_update.where(
                            current_version_guard_clause(components_table.c.current_version, expected_current_version)
                        )
                    result = sess.execute(archive_update)
                    if result.rowcount == 0 and expected_current_version is not None:
                        still_live = sess.execute(
                            select(components_table.c.component_id).where(
                                components_table.c.component_id == component_id,
                                components_table.c.deleted_at.is_(None),
                            )
                        ).scalar_one_or_none()
                        if still_live is not None:
                            raise ComponentVersionConflictError(
                                f"Component {component_id} current version changed; expected {expected_current_version}"
                            )

                    if require_no_dependents and result.rowcount > 0:
                        # The guard above ran before this transaction opened, so
                        # a parent that pinned this component in the gap is
                        # visible only now. Re-asserting rolls the archive back
                        # instead of leaving a live parent pinning an archived
                        # child.
                        self._refuse_if_dependents(
                            sess,
                            links_table,
                            components_table,
                            configs_table,
                            component_id,
                            active_parents_only=True,
                            parent_user_id=user_id,
                        )

                if result.rowcount > 0 and schedules_table is not None:
                    # A component that is gone cannot serve a run, so the
                    # schedules aimed at it go off in the SAME transaction as
                    # the delete. Left to the caller, the cascade reaches only
                    # the surfaces that remember it (the SDK deletes did not),
                    # and run after the commit it leaves a window where the
                    # target is gone and the poller still fires. A failure here
                    # rolls the delete back rather than parting the two halves.
                    disabled = self._disable_schedules_for_target_in_session(
                        sess,
                        schedules_table,
                        target_type=component_type,
                        target_id=component_id,
                        reason=f"target_archived:{component_type}:{component_id}",
                    )
                    if cascade_stats is not None:
                        cascade_stats["schedules_disabled"] = disabled
                    if disabled:
                        log_debug(f"Disabled {disabled} schedule(s) targeting {component_type} '{component_id}'")

            return result.rowcount > 0

        except Exception as e:
            log_error(f"Error deleting component: {str(e)}")
            raise

    def restore_component(
        self,
        component_id: str,
        user_id: Optional[str] = None,
    ) -> bool:
        """Restore an archived component: clear deleted_at, keep every version."""
        try:
            components_table = self._get_table(table_type="components")
            if components_table is None:
                return False

            if user_id is not None:
                component = self.get_component(component_id, user_id=user_id, include_deleted=True)
                if component is None or component.get("user_id") != user_id:
                    return False

            links_table = self._get_table(table_type="component_links")

            with self.Session() as sess, sess.begin():
                # Locked read: the archive of a pinned child takes the same row
                # lock, so the two sides of this invariant serialize.
                row = sess.execute(
                    select(components_table.c.current_version, components_table.c.user_id)
                    .where(components_table.c.component_id == component_id)
                    .with_for_update()
                ).fetchone()
                if row is None:
                    return False
                # Same reason as delete: the scope read above ran on its own
                # connection, so it re-rides the locked row here.
                if user_id is not None and row.user_id != user_id:
                    return False

                restore_update = (
                    components_table.update()
                    .where(
                        components_table.c.component_id == component_id,
                        components_table.c.deleted_at.is_not(None),
                    )
                    .values(deleted_at=None, updated_at=int(time.time()))
                )
                if user_id is not None:
                    # The scope rides the write here too: the reads above are
                    # check-then-write against a reusable id.
                    restore_update = restore_update.where(components_table.c.user_id == user_id)
                result = sess.execute(restore_update)
                if result.rowcount == 0:
                    return False

                # A restore returns the component to dispatch, so its live
                # version's pinned children must be live too: archiving allowed
                # parent-then-child, and restoring only the parent would publish
                # a component whose members can never rebuild. Restore children
                # first. The check runs after the restore write and locks the
                # children: read before it, the guard is check-then-write and an
                # archive of a child committing in the gap leaves a live parent
                # pinning it - a state this guard is supposed to make
                # unreachable.
                if row.current_version is not None and links_table is not None:
                    link_rows = sess.execute(
                        select(links_table.c.child_component_id).where(
                            links_table.c.parent_component_id == component_id,
                            links_table.c.parent_version == row.current_version,
                            links_table.c.link_kind.in_(PIN_LINK_KINDS),
                        )
                    ).fetchall()
                    child_ids = {link.child_component_id for link in link_rows if link.child_component_id}
                    if child_ids:
                        child_rows = sess.execute(
                            select(components_table.c.component_id, components_table.c.deleted_at)
                            .where(components_table.c.component_id.in_(child_ids))
                            .with_for_update()
                        ).fetchall()
                        archived_children = sorted(
                            str(child.component_id) for child in child_rows if child.deleted_at is not None
                        )
                        if archived_children:
                            raise ComponentDependencyError(
                                f"Cannot restore {component_id}: pinned child(ren) "
                                f"{', '.join(archived_children)} are archived. Restore them first."
                            )

            return True

        except Exception as e:
            log_error(f"Error restoring component: {str(e)}")
            raise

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
            user_id: If set, list the components this user may see: their own,
                unowned (shared) ones, and published ones.
            name: Exact-match filter on the component name; the returned total
                counts the filtered set.

        Returns:
            Tuple of (list of component dicts, total count).
        """
        try:
            table = self._get_table(table_type="components")
            if table is None:
                return [], 0

            with self.Session() as sess:
                # Build base where clause
                where_clauses = []
                if component_type is not None:
                    where_clauses.append(table.c.component_type == component_type.value)
                if user_id is not None:
                    # Same catalog visibility rule as get_component: own rows,
                    # unowned (shared) rows, and anything published.
                    where_clauses.append(
                        or_(
                            table.c.user_id == user_id,
                            table.c.user_id.is_(None),
                            # Live published rows only. Archiving is the off-switch:
                            # it withdraws a component from every other user even
                            # under include_deleted, which relaxes the tombstone
                            # filter for the OWNER's own history, never across owners.
                            and_(
                                table.c.current_version.isnot(None),
                                table.c.deleted_at.is_(None),
                            ),
                        )
                    )
                if not include_deleted:
                    where_clauses.append(table.c.deleted_at.is_(None))
                if exclude_component_ids:
                    where_clauses.append(table.c.component_id.notin_(exclude_component_ids))
                if name is not None:
                    where_clauses.append(table.c.name == name)

                # Get total count
                count_stmt = select(func.count()).select_from(table)
                for clause in where_clauses:
                    count_stmt = count_stmt.where(clause)
                total_count = sess.execute(count_stmt).scalar() or 0

                # Get paginated results
                stmt = select(table).order_by(
                    table.c.created_at.desc(),
                    table.c.component_id,
                )
                for clause in where_clauses:
                    stmt = stmt.where(clause)
                stmt = stmt.limit(limit).offset(offset)

                rows = sess.execute(stmt).mappings().all()
                return [dict(r) for r in rows], total_count

        except Exception as e:
            log_error(f"Error listing components: {str(e)}")
            raise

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
        if stage not in {"draft", "published"}:
            raise ValueError(f"Invalid stage: {stage}")

        # Validate links have child_version
        if links:
            for link in links:
                if link.get("child_version") is None:
                    raise ValueError(f"child_version is required for link to {link['child_component_id']}")

        metadata = component_config_without_credentials(metadata)
        config = component_config_without_credentials(config)
        try:
            components_table = self._get_table(table_type="components", create_table_if_not_found=True)
            configs_table = self._get_table(table_type="component_configs", create_table_if_not_found=True)
            links_table = self._get_table(table_type="component_links", create_table_if_not_found=True)

            if components_table is None:
                raise ValueError("Components table not found")
            if configs_table is None:
                raise ValueError("Component configs table not found")

            with self.Session() as sess, sess.begin():
                # Check if component already exists
                existing = sess.execute(
                    select(components_table.c.component_id).where(components_table.c.component_id == component_id)
                ).scalar_one_or_none()

                if existing is not None:
                    # Deliberately vague: the message must not confirm another user's component exists
                    raise ValueError(f"Component ID {component_id} is not available")

                if links:
                    self._validate_links_in_session(sess, component_id, links, components_table, links_table)

                if stage == "published" and links:
                    # A published component pins published children (PIN_LINK_KINDS);
                    # a draft child can change in place under the pin. The versioned
                    # edit paths bind children with require_published, but a direct
                    # create_component_with_config (and versions=False creates) reach
                    # here without that check.
                    for link in links:
                        if link.get("link_kind") not in PIN_LINK_KINDS:
                            continue
                        child_stage = sess.execute(
                            select(configs_table.c.stage).where(
                                configs_table.c.component_id == link["child_component_id"],
                                configs_table.c.version == link["child_version"],
                            )
                        ).scalar()
                        if child_stage != "published":
                            raise ComponentDependencyError(
                                f"Cannot create {component_id} as published: pinned "
                                f"{link['link_kind']} '{link['child_component_id']}' "
                                f"v{link['child_version']} is {child_stage or 'missing'}; "
                                "publish the child first."
                            )

                # Check label uniqueness
                if label is not None:
                    existing_label = sess.execute(
                        select(configs_table.c.version).where(
                            configs_table.c.component_id == component_id,
                            configs_table.c.label == label,
                        )
                    ).first()
                    if existing_label:
                        raise ValueError(f"Label '{label}' already exists for {component_id}")

                now = int(time.time())
                version = 1

                # Create component
                sess.execute(
                    components_table.insert().values(
                        component_id=component_id,
                        component_type=component_type.value,
                        name=name,
                        user_id=user_id,
                        description=description,
                        metadata=metadata,
                        current_version=version if stage == "published" else None,
                        created_at=now,
                    )
                )

                # Create initial config
                sess.execute(
                    configs_table.insert().values(
                        component_id=component_id,
                        version=version,
                        label=label,
                        stage=stage,
                        config=config,
                        notes=notes,
                        created_at=now,
                    )
                )

                # Create links if provided
                if links and links_table is not None:
                    for link in links:
                        sess.execute(
                            links_table.insert().values(
                                parent_component_id=component_id,
                                parent_version=version,
                                link_kind=link["link_kind"],
                                link_key=link["link_key"],
                                child_component_id=link["child_component_id"],
                                child_version=link["child_version"],
                                position=link["position"],
                                meta=link.get("meta"),
                                created_at=now,
                            )
                        )

                if stage == "published" and links and links_table is not None:
                    # The pin checks above are check-then-write: they run before
                    # any row is written, take no lock, and a child archived in
                    # the gap would leave a brand-new PUBLISHED parent pinning
                    # an archived child - the state upsert_config's publish gate
                    # raises to prevent. Re-assert the liveness half here, where
                    # the write lock is held, so a lost race rolls the creation
                    # back rather than committing that state.
                    for link in links:
                        if link.get("link_kind") not in PIN_LINK_KINDS:
                            continue
                        child_deleted_at = sess.execute(
                            select(components_table.c.deleted_at)
                            .where(components_table.c.component_id == link["child_component_id"])
                            .with_for_update()
                        ).scalar()
                        if child_deleted_at is not None:
                            raise ComponentDependencyError(
                                f"Cannot publish {component_id} v{version}: pinned "
                                f"{link['link_kind']} '{link['child_component_id']}' is archived; "
                                "restore it first."
                            )

                # Both halves of the answer are read inside the transaction that
                # wrote them, and without the archived filter. A read taken after
                # the commit can be overtaken by an archive on another connection
                # - on Postgres that archiver is queued on the row lock this
                # transaction just released - and reporting a committed creation
                # as a failure hands the caller a 4xx for a write that landed.
                component_row = sess.execute(
                    select(components_table).where(components_table.c.component_id == component_id)
                ).fetchone()
                config_row = sess.execute(
                    select(configs_table).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.version == version,
                    )
                ).fetchone()

                if component_row is None:
                    raise ValueError(f"Failed to get component {component_id} after creation")
                if config_row is None:
                    raise ValueError(f"Failed to get config for {component_id} after creation")

                component = dict(component_row._mapping)
                config_result = dict(config_row._mapping)

            return component, config_result

        except Exception as e:
            log_error(f"Error creating component with config: {str(e)}")
            raise

    # --- Component Configs ---
    def get_config(
        self,
        component_id: str,
        version: Optional[int] = None,
        label: Optional[str] = None,
        include_deleted: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """Get a config by component ID and version or label.

        Args:
            component_id: The component ID.
            version: Specific version number. If None, uses current or latest draft.
            label: Config label to lookup. Ignored if version is provided.
            include_deleted: Also return a tombstoned version (explicit version only).

        Returns:
            Config dictionary or None if not found.
        """
        try:
            configs_table = self._get_table(table_type="component_configs")
            components_table = self._get_table(table_type="components")

            if configs_table is None or components_table is None:
                return None

            with self.Session() as sess:
                # Verify component exists and get current_version
                component_row = (
                    sess.execute(
                        select(components_table.c.component_id, components_table.c.current_version).where(
                            components_table.c.component_id == component_id,
                            components_table.c.deleted_at.is_(None),
                        )
                    )
                    .mappings()
                    .one_or_none()
                )

                if component_row is None:
                    return None

                current_version = component_row["current_version"]

                if version is not None:
                    stmt = select(configs_table).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.version == version,
                    )
                    if not include_deleted:
                        stmt = stmt.where(configs_table.c.stage != DELETED_CONFIG_STAGE)
                elif label is not None:
                    stmt = select(configs_table).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.label == label,
                        configs_table.c.stage != DELETED_CONFIG_STAGE,
                    )
                elif current_version is not None:
                    # Use the current published version. The stage filter keeps
                    # a corrupted pointer (naming a tombstoned version) from
                    # serving the dead payload; the read returns None instead,
                    # matching get_current_config.
                    stmt = select(configs_table).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.version == current_version,
                        configs_table.c.stage != DELETED_CONFIG_STAGE,
                    )
                else:
                    # No current_version set (draft only) - get the latest visible version
                    stmt = (
                        select(configs_table)
                        .where(
                            configs_table.c.component_id == component_id,
                            configs_table.c.stage != DELETED_CONFIG_STAGE,
                        )
                        .order_by(configs_table.c.version.desc())
                        .limit(1)
                    )

                row = sess.execute(stmt).mappings().one_or_none()
                return dict(row) if row else None

        except Exception as e:
            log_error(f"Error getting config: {str(e)}")
            raise

    def get_current_config(self, component_id: str) -> Optional[Dict[str, Any]]:
        """The current published config, or None when nothing is published."""
        component = self.get_component(component_id)
        if component is None or component.get("current_version") is None:
            return None
        return self.get_config(component_id, version=component["current_version"])

    def get_latest_config(self, component_id: str) -> Optional[Dict[str, Any]]:
        """The latest visible (non-tombstoned) config version, draft or published."""
        try:
            configs_table = self._get_table(table_type="component_configs")
            components_table = self._get_table(table_type="components")
            if configs_table is None or components_table is None:
                return None
            with self.Session() as sess:
                exists = sess.execute(
                    select(components_table.c.component_id).where(
                        components_table.c.component_id == component_id,
                        components_table.c.deleted_at.is_(None),
                    )
                ).fetchone()
                if exists is None:
                    return None
                result = sess.execute(
                    select(configs_table)
                    .where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.stage != DELETED_CONFIG_STAGE,
                    )
                    .order_by(configs_table.c.version.desc())
                    .limit(1)
                ).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_error(f"Error getting latest config: {str(e)}")
            raise

    def get_latest_configs(self, component_ids: Set[str]) -> Dict[str, Optional[Dict[str, Any]]]:
        """Bulk get_latest_config in one query: DISTINCT ON keeps the newest
        non-tombstoned config row per component; the join drops archived
        components. Ids with no visible row map to None."""
        results: Dict[str, Optional[Dict[str, Any]]] = {component_id: None for component_id in component_ids}
        if not component_ids:
            return results
        try:
            configs_table = self._get_table(table_type="component_configs")
            components_table = self._get_table(table_type="components")
            if configs_table is None or components_table is None:
                return results

            with self.Session() as sess:
                stmt = (
                    select(configs_table)
                    .distinct(configs_table.c.component_id)
                    .join(
                        components_table,
                        components_table.c.component_id == configs_table.c.component_id,
                    )
                    .where(
                        configs_table.c.component_id.in_(component_ids),
                        configs_table.c.stage != DELETED_CONFIG_STAGE,
                        components_table.c.deleted_at.is_(None),
                    )
                    .order_by(configs_table.c.component_id, configs_table.c.version.desc())
                )
                for row in sess.execute(stmt).mappings().all():
                    results[row["component_id"]] = dict(row)
            return results

        except Exception as e:
            log_error(f"Error getting latest configs: {str(e)}")
            raise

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
            - Draft configs can be edited freely
            - Published configs are immutable
            - Publishing a config automatically sets it as current_version

        Args:
            component_id: The component ID.
            config: The config data. Required for create, optional for update.
            version: If None, creates new version. If provided, updates that version.
            label: Optional human-readable label.
            stage: "draft" or "published". Defaults to "draft" for new configs.
            notes: Optional notes.
            links: Optional list of links. Each link must have child_version set.
            expected_latest_version: Optional CAS guard against the latest
                visible version; None skips the check.
            user_id: When set, the write applies only if this user owns the
                component; checked on the locked component row inside the
                write transaction.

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
        if stage is not None and stage not in {"draft", "published"}:
            raise ValueError(f"Invalid stage: {stage}")

        config = component_config_without_credentials(config)
        try:
            components_table = self._get_table(table_type="components")
            configs_table = self._get_table(table_type="component_configs", create_table_if_not_found=True)
            links_table = self._get_table(table_type="component_links", create_table_if_not_found=True)

            if components_table is None:
                raise ValueError("Components table not found")
            if configs_table is None:
                raise ValueError("Component configs table not found")

            with self.Session() as sess, sess.begin():
                # Verify component exists and is not archived. FOR UPDATE
                # serializes concurrent writers on this component's row, so
                # the version allocation below is race-free; the primary key
                # on (component_id, version) stays the backstop.
                component = sess.execute(
                    select(components_table.c.component_id, components_table.c.deleted_at, components_table.c.user_id)
                    .where(components_table.c.component_id == component_id)
                    .with_for_update()
                ).fetchone()

                if component is None:
                    raise ValueError(f"Component {component_id} not found")
                # Writes are owner-scoped always. Checked before the archived
                # verdict and answering exactly as a missing component, so a
                # scoped caller learns nothing about a row it does not own.
                if user_id is not None and component.user_id != user_id:
                    raise ValueError(f"Component {component_id} not found")
                if component.deleted_at is not None:
                    raise ComponentArchivedError(
                        f"Component {component_id} is archived; restore it explicitly before writing to it"
                    )

                # Optional compare-and-set against the latest VISIBLE version:
                # a mismatch means someone else wrote since the caller read.
                if expected_latest_version is not None:
                    latest_visible = sess.execute(
                        select(configs_table.c.version)
                        .where(
                            configs_table.c.component_id == component_id,
                            configs_table.c.stage != DELETED_CONFIG_STAGE,
                        )
                        .order_by(configs_table.c.version.desc())
                        .limit(1)
                    ).scalar()
                    if latest_visible != expected_latest_version:
                        raise ComponentVersionConflictError(
                            f"Component {component_id} latest version is {latest_visible}, "
                            f"expected {expected_latest_version}"
                        )

                # Links must point at real, unarchived children and must not
                # close a cycle. The published-parents-pin-published-children
                # rule is enforced below, at the promote transition.
                if links:
                    self._validate_links_in_session(sess, component_id, links, components_table, links_table)

                # Label uniqueness check (a tombstoned version frees its label)
                if label is not None:
                    label_query = select(configs_table.c.version).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.label == label,
                        configs_table.c.stage != DELETED_CONFIG_STAGE,
                    )
                    if version is not None:
                        label_query = label_query.where(configs_table.c.version != version)

                    if sess.execute(label_query).first():
                        raise ValueError(f"Label '{label}' already exists for {component_id}")

                # Validate links have child_version
                if links:
                    for link in links:
                        if link.get("child_version") is None:
                            raise ValueError(f"child_version is required for link to {link['child_component_id']}")

                if version is None:
                    if config is None:
                        raise ValueError("config is required when creating a new version")

                    # Default to draft for new configs
                    if stage is None:
                        stage = "draft"

                    # High-water over EVERY row including tombstones: numbers are
                    # never recycled into a history someone may still cite.
                    max_version = sess.execute(
                        select(configs_table.c.version)
                        .where(configs_table.c.component_id == component_id)
                        .order_by(configs_table.c.version.desc())
                        .limit(1)
                    ).scalar()

                    final_version = (max_version or 0) + 1

                    try:
                        sess.execute(
                            configs_table.insert().values(
                                component_id=component_id,
                                version=final_version,
                                label=label,
                                stage=stage,
                                config=config,
                                notes=notes,
                                created_at=int(time.time()),
                            )
                        )
                    except IntegrityError as exc:
                        # Two appends raced for one number; the (component_id,
                        # version) primary key is the backstop.
                        raise ComponentVersionConflictError(
                            f"Concurrent append on {component_id}: version {final_version} was taken"
                        ) from exc

                    if expected_latest_version is not None:
                        # Re-verify the guard AFTER the insert: the pre-check
                        # and the insert are separate statements, so a raced
                        # append can land between them (both writers reading
                        # the same latest). Exactly one row can be the direct
                        # successor of the expected version; a loser removes
                        # its own row and conflicts.
                        prior = sess.execute(
                            select(configs_table.c.version)
                            .where(
                                configs_table.c.component_id == component_id,
                                configs_table.c.stage != DELETED_CONFIG_STAGE,
                                configs_table.c.version < final_version,
                            )
                            .order_by(configs_table.c.version.desc())
                            .limit(1)
                        ).scalar()
                        if prior != expected_latest_version:
                            sess.execute(
                                configs_table.delete().where(
                                    configs_table.c.component_id == component_id,
                                    configs_table.c.version == final_version,
                                )
                            )
                            raise ComponentVersionConflictError(
                                f"Component {component_id} latest version is {prior}, "
                                f"expected {expected_latest_version}"
                            )
                else:
                    existing = (
                        sess.execute(
                            select(configs_table.c.version, configs_table.c.stage).where(
                                configs_table.c.component_id == component_id,
                                configs_table.c.version == version,
                            )
                        )
                        .mappings()
                        .one_or_none()
                    )

                    if existing is None or existing["stage"] == DELETED_CONFIG_STAGE:
                        raise ValueError(f"Config {component_id} v{version} not found")

                    # Published configs are immutable
                    if existing["stage"] == "published":
                        raise ValueError(f"Cannot update published config {component_id} v{version}")

                    # Build update dict with only provided fields
                    updates: Dict[str, Any] = {"updated_at": int(time.time())}
                    if label is not None:
                        updates["label"] = label
                    if stage is not None:
                        updates["stage"] = stage
                    if config is not None:
                        updates["config"] = config
                    if notes is not None:
                        updates["notes"] = notes

                    sess.execute(
                        configs_table.update()
                        .where(
                            configs_table.c.component_id == component_id,
                            configs_table.c.version == version,
                        )
                        .values(**updates)
                    )
                    final_version = version

                # The archive precondition at the top of this transaction is a
                # read: the FOR UPDATE there blocks a concurrent archiver, and
                # this re-read is the belt over that lock, so an archive that
                # did get in first rolls the whole edit back instead of letting
                # it mutate a row that is already immutable.
                archived_at = sess.execute(
                    select(components_table.c.deleted_at).where(components_table.c.component_id == component_id)
                ).scalar()
                if archived_at is not None:
                    raise ComponentArchivedError(
                        f"Component {component_id} is archived; restore it explicitly before writing to it"
                    )

                if links is not None and links_table is not None:
                    sess.execute(
                        links_table.delete().where(
                            links_table.c.parent_component_id == component_id,
                            links_table.c.parent_version == final_version,
                        )
                    )
                    for link in links:
                        sess.execute(
                            links_table.insert().values(
                                parent_component_id=component_id,
                                parent_version=final_version,
                                link_kind=link["link_kind"],
                                link_key=link["link_key"],
                                child_component_id=link["child_component_id"],
                                child_version=link["child_version"],
                                position=link["position"],
                                meta=link.get("meta"),
                                created_at=int(time.time()),
                            )
                        )

                # Determine final stage (could be from update or create)
                final_stage = stage if stage is not None else (existing["stage"] if version is not None else "draft")

                if final_stage == "published":
                    # A published parent pins published children: a draft child
                    # can change in place under the pin. One gate here covers
                    # every promote surface (Studio publish, edit+publish, REST
                    # PATCH stage). Only member/step links carry rebuild pins;
                    # other link kinds pass through.
                    if links_table is not None:
                        link_rows = sess.execute(
                            select(
                                links_table.c.child_component_id,
                                links_table.c.child_version,
                                links_table.c.link_kind,
                            ).where(
                                links_table.c.parent_component_id == component_id,
                                links_table.c.parent_version == final_version,
                            )
                        ).fetchall()
                        for link_row in link_rows:
                            if link_row.link_kind not in PIN_LINK_KINDS:
                                continue
                            child_stage = sess.execute(
                                select(configs_table.c.stage).where(
                                    configs_table.c.component_id == link_row.child_component_id,
                                    configs_table.c.version == link_row.child_version,
                                )
                            ).scalar()
                            if child_stage != "published":
                                raise ComponentDependencyError(
                                    f"Cannot publish {component_id} v{final_version}: pinned "
                                    f"{link_row.link_kind} '{link_row.child_component_id}' "
                                    f"v{link_row.child_version} is {child_stage or 'missing'}; "
                                    "publish the child first."
                                )
                            # A pinned child must also still be LIVE. A config
                            # keeps its published stage after its component is
                            # archived, so a stage-only gate lets a version go
                            # live pinning an archived child, and the parent
                            # then loads with that member missing. The row lock
                            # serializes this against a concurrent archive of
                            # the child. A child with no catalog row is
                            # code-defined and passes, exactly as the link
                            # validator allows.
                            child_deleted_at = sess.execute(
                                select(components_table.c.deleted_at)
                                .where(components_table.c.component_id == link_row.child_component_id)
                                .with_for_update()
                            ).scalar()
                            if child_deleted_at is not None:
                                raise ComponentDependencyError(
                                    f"Cannot publish {component_id} v{final_version}: pinned "
                                    f"{link_row.link_kind} '{link_row.child_component_id}' is archived; "
                                    "restore it first."
                                )
                    # Publishing moves the pointer and re-projects the config's
                    # denormalized identity onto the row in one transaction, so
                    # listings never show a stale name for the live version.
                    projection: Dict[str, Any] = {"current_version": final_version, "updated_at": int(time.time())}
                    published_config = config
                    if published_config is None and version is not None:
                        stored = sess.execute(
                            select(configs_table.c.config).where(
                                configs_table.c.component_id == component_id,
                                configs_table.c.version == final_version,
                            )
                        ).scalar()
                        published_config = stored if isinstance(stored, dict) else None
                    if isinstance(published_config, dict):
                        projection.update(
                            component_config_without_credentials(project_config_identity(published_config))
                        )
                    projection_update = (
                        components_table.update()
                        .where(
                            components_table.c.component_id == component_id,
                            components_table.c.deleted_at.is_(None),
                        )
                        .values(**projection)
                    )
                    if expected_current_version is not None:
                        # CAS on the pointer being replaced: the guard rides the
                        # UPDATE so two publishers expecting the same current
                        # version cannot both win.
                        projection_update = projection_update.where(
                            current_version_guard_clause(components_table.c.current_version, expected_current_version)
                        )
                    projection_result = sess.execute(projection_update)
                    if projection_result.rowcount == 0:
                        # Zero rows: the row was archived underneath this
                        # publish, or the CAS guard lost. Re-read to answer
                        # which, holding the write transaction.
                        still_live = sess.execute(
                            select(components_table.c.component_id).where(
                                components_table.c.component_id == component_id,
                                components_table.c.deleted_at.is_(None),
                            )
                        ).scalar_one_or_none()
                        if still_live is None:
                            raise ComponentArchivedError(
                                f"Component {component_id} is archived; restore it explicitly before writing to it"
                            )
                        if expected_current_version is not None:
                            raise ComponentVersionConflictError(
                                f"Component {component_id} current version changed; expected {expected_current_version}"
                            )

                # The answer is built inside the transaction that wrote it. A
                # read taken after the commit can be overtaken by an archive on
                # another connection - and on Postgres that archiver is queued
                # on the row lock this transaction just released - so reporting
                # a committed publish as a failure hands the caller a 4xx for a
                # write that landed.
                written = sess.execute(
                    select(configs_table).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.version == final_version,
                    )
                ).fetchone()
                if written is None:
                    raise ValueError(f"Failed to get config {component_id} v{final_version} after upsert")
                result = dict(written._mapping)

            return result

        except Exception as e:
            log_error(f"Error upserting config: {str(e)}")
            raise

    def delete_config(
        self,
        component_id: str,
        version: int,
        user_id: Optional[str] = None,
    ) -> bool:
        """Tombstone a specific config version. Its number is never reused.

        Only draft versions can be deleted, never the current version, never
        the last visible version, and never a version an ACTIVE parent pins -
        a parent that is archived, or whose own version is tombstoned, holds no
        pin.

        Args:
            component_id: The component ID.
            version: The version to delete.
            user_id: When set, the delete applies only if this user owns the
                component; checked on the locked component row inside the
                write transaction. A foreign or shared row answers False,
                the same as a missing version.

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
        try:
            configs_table = self._get_table(table_type="component_configs")
            links_table = self._get_table(table_type="component_links")
            components_table = self._get_table(table_type="components")

            if configs_table is None or components_table is None:
                return False

            with self.Session() as sess, sess.begin():
                # The component row is read first, locked, doing two jobs: the
                # owner scope must answer before ANY stage verdict - a foreign
                # probe learns nothing, not even that a version is published -
                # and the row lock serializes this call against a concurrent
                # publish of the same component.
                component_row = sess.execute(
                    select(
                        components_table.c.current_version,
                        components_table.c.user_id,
                        components_table.c.deleted_at,
                    )
                    .where(components_table.c.component_id == component_id)
                    .with_for_update()
                ).fetchone()

                # Writes are owner-scoped always. A foreign or shared row
                # answers the same False a missing version answers, on the
                # locked row, so the refusal cannot be split from the write.
                if user_id is not None and (component_row is None or component_row.user_id != user_id):
                    return False

                # An archived component's history is frozen: archive reserves
                # the id and keeps every version so restore can bring them
                # back, which a tombstoned draft would silently break. Every
                # other writer refuses an archived row; this one is the last.
                if component_row is not None and component_row.deleted_at is not None:
                    raise ComponentArchivedError(
                        f"Component {component_id} is archived; restore it explicitly before writing to it"
                    )

                # Get config stage and check if it's current
                config_row = sess.execute(
                    select(configs_table.c.stage).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.version == version,
                    )
                ).scalar_one_or_none()

                if config_row is None or config_row == DELETED_CONFIG_STAGE:
                    return False

                if config_row == "published":
                    raise ComponentDraftRequiredError(
                        f"Cannot delete published config {component_id} v{version}; only drafts are deletable"
                    )

                if component_row is not None and component_row.current_version == version:
                    raise ValueError(f"Cannot delete current config {component_id} v{version}")

                # A component keeps at least one visible version
                visible = sess.execute(
                    select(func.count())
                    .select_from(configs_table)
                    .where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.stage != DELETED_CONFIG_STAGE,
                    )
                ).scalar()
                if (visible or 0) <= 1:
                    raise ComponentLastConfigError(f"Cannot delete the last visible config of {component_id}")

                # Another ACTIVE component may pin this exact version. A parent
                # that is archived, or whose own version is tombstoned, has no
                # claim left: it cannot dispatch, so holding a draft hostage
                # would leave the only release destroying the parent's history.
                # The release must be PROVEN, never assumed from an absent row -
                # a link whose parent config row is missing keeps its pin, since
                # nothing there says the parent is gone.
                pinned_stmt = None
                if links_table is not None:
                    archived_parent = (
                        select(components_table.c.component_id)
                        .where(
                            components_table.c.component_id == links_table.c.parent_component_id,
                            components_table.c.deleted_at.is_not(None),
                        )
                        .correlate(links_table)
                        .exists()
                    )
                    tombstoned_parent_version = (
                        select(configs_table.c.version)
                        .where(
                            configs_table.c.component_id == links_table.c.parent_component_id,
                            configs_table.c.version == links_table.c.parent_version,
                            configs_table.c.stage == DELETED_CONFIG_STAGE,
                        )
                        .correlate(links_table)
                        .exists()
                    )
                    pinned_stmt = select(links_table.c.parent_component_id).where(
                        links_table.c.child_component_id == component_id,
                        links_table.c.child_version == version,
                        ~archived_parent,
                        ~tombstoned_parent_version,
                    )
                    pinned_by = sess.execute(pinned_stmt).fetchall()
                    if pinned_by:
                        parents = sorted({r.parent_component_id for r in pinned_by if r.parent_component_id})
                        raise ComponentDependencyError(
                            f"Cannot delete {component_id} v{version}: pinned by {', '.join(parents)}"
                        )

                # Tombstone: keep the row so the version number is never reused
                # and free its label. The draft predicate rides the UPDATE -
                # every read above is check-then-write, and a publish of this
                # very version committing in the gap would otherwise leave the
                # live pointer naming a deleted config.
                result = sess.execute(
                    configs_table.update()
                    .where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.version == version,
                        configs_table.c.stage == "draft",
                    )
                    .values(stage=DELETED_CONFIG_STAGE, label=None, updated_at=int(time.time()))
                )
                if result.rowcount == 0:
                    stage_now = sess.execute(
                        select(configs_table.c.stage).where(
                            configs_table.c.component_id == component_id,
                            configs_table.c.version == version,
                        )
                    ).scalar_one_or_none()
                    if stage_now is None or stage_now == DELETED_CONFIG_STAGE:
                        return False
                    raise ComponentDraftRequiredError(
                        f"Cannot delete published config {component_id} v{version}; only drafts are deletable"
                    )

                # The other three guards ride the same transaction: the write
                # above holds the row, so these re-reads see every committed
                # writer and nothing can move underneath them. A violation rolls
                # the tombstone back.
                current_after = sess.execute(
                    select(components_table.c.current_version).where(components_table.c.component_id == component_id)
                ).scalar_one_or_none()
                if current_after == version:
                    raise ValueError(f"Cannot delete current config {component_id} v{version}")

                visible_after = sess.execute(
                    select(func.count())
                    .select_from(configs_table)
                    .where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.stage != DELETED_CONFIG_STAGE,
                    )
                ).scalar()
                if (visible_after or 0) < 1:
                    raise ComponentLastConfigError(f"Cannot delete the last visible config of {component_id}")

                if pinned_stmt is not None:
                    pinned_after = sess.execute(pinned_stmt).fetchall()
                    if pinned_after:
                        parents = sorted({r.parent_component_id for r in pinned_after if r.parent_component_id})
                        raise ComponentDependencyError(
                            f"Cannot delete {component_id} v{version}: pinned by {', '.join(parents)}"
                        )

                # Drop the version's outgoing links last: nothing below can
                # refuse the delete now.
                if links_table is not None:
                    sess.execute(
                        links_table.delete().where(
                            links_table.c.parent_component_id == component_id,
                            links_table.c.parent_version == version,
                        )
                    )

            return True

        except Exception as e:
            log_error(f"Error deleting config: {str(e)}")
            raise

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
        try:
            configs_table = self._get_table(table_type="component_configs")
            components_table = self._get_table(table_type="components")

            if configs_table is None or components_table is None:
                return []

            with self.Session() as sess:
                # Verify component exists and is not deleted
                exists = sess.execute(
                    select(components_table.c.component_id).where(
                        components_table.c.component_id == component_id,
                        components_table.c.deleted_at.is_(None),
                    )
                ).scalar_one_or_none()

                if exists is None:
                    return []

                # Select columns based on include_config flag
                if include_config:
                    stmt = select(configs_table)
                else:
                    stmt = select(
                        configs_table.c.component_id,
                        configs_table.c.version,
                        configs_table.c.label,
                        configs_table.c.stage,
                        configs_table.c.notes,
                        configs_table.c.created_at,
                        configs_table.c.updated_at,
                    )

                stmt = stmt.where(configs_table.c.component_id == component_id)
                if not include_deleted:
                    stmt = stmt.where(configs_table.c.stage != DELETED_CONFIG_STAGE)
                stmt = stmt.order_by(configs_table.c.version.desc())

                results = sess.execute(stmt).mappings().all()
                return [dict(row) for row in results]

        except Exception as e:
            log_error(f"Error listing configs: {str(e)}")
            raise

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
            expected_current_version: Optional CAS guard on the pointer being
                replaced; None skips the check.
            user_id: When set, the pointer moves only if this user owns the
                component; the predicate rides the UPDATE itself. A foreign
                or shared row answers False, the same as a missing component.

        Returns:
            True if successful, False if component or version not found.

        Raises:
            ValueError: If attempting to set a draft config as current.
            ComponentVersionConflictError: If the guard does not match.
            ComponentDependencyError: If the version pins an archived child.
        """
        try:
            configs_table = self._get_table(table_type="component_configs")
            components_table = self._get_table(table_type="components")
            links_table = self._get_table(table_type="component_links")

            if configs_table is None or components_table is None:
                return False

            with self.Session() as sess, sess.begin():
                # Verify component exists and is not deleted
                component_row = sess.execute(
                    select(components_table.c.component_id, components_table.c.user_id).where(
                        components_table.c.component_id == component_id,
                        components_table.c.deleted_at.is_(None),
                    )
                ).fetchone()

                if component_row is None:
                    return False

                # Writes are owner-scoped always: a foreign or shared row
                # answers the same False a missing component answers.
                if user_id is not None and component_row.user_id != user_id:
                    return False

                # Verify version exists and get stage
                stage = sess.execute(
                    select(configs_table.c.stage).where(
                        configs_table.c.component_id == component_id,
                        configs_table.c.version == version,
                    )
                ).scalar_one_or_none()

                if stage is None:
                    return False

                # Only published configs can be set as current
                if stage != "published":
                    raise ValueError(
                        f"Cannot set draft config {component_id} v{version} as current. "
                        "Only published configs can be current."
                    )

                if expected_current_version is not None:
                    pointer = sess.execute(
                        select(components_table.c.current_version).where(
                            components_table.c.component_id == component_id
                        )
                    ).scalar()
                    if not current_version_matches(pointer, expected_current_version):
                        raise ComponentVersionConflictError(
                            f"Component {component_id} current version is {pointer}, "
                            f"expected {expected_current_version}"
                        )

                # Update pointer. The guards ride the UPDATE itself: the
                # pre-reads give the friendly messages, these predicates give
                # correctness under concurrent writers (check-then-write lets
                # two callers expecting the same pointer both win). deleted_at
                # is re-asserted here because the liveness pre-read above is
                # check-then-write: a concurrent archive committing in the gap
                # must make this a no-op, never a pointer move onto an
                # archived (immutable) row. The owner scope rides the same way,
                # so a delete-and-recreate under a new owner in that gap is a
                # no-op too, never a pointer move on someone else's row.
                pointer_update = (
                    components_table.update()
                    .where(
                        components_table.c.component_id == component_id,
                        components_table.c.deleted_at.is_(None),
                    )
                    .values(current_version=version, updated_at=int(time.time()))
                )
                if user_id is not None:
                    pointer_update = pointer_update.where(components_table.c.user_id == user_id)
                if expected_current_version is not None:
                    pointer_update = pointer_update.where(
                        current_version_guard_clause(components_table.c.current_version, expected_current_version)
                    )
                result = sess.execute(pointer_update)

                if result.rowcount == 0:
                    # Zero rows: the row was archived or changed owner
                    # underneath us, or the CAS guard lost. Re-read to answer
                    # which, under the same scope the UPDATE used.
                    still_live_stmt = select(components_table.c.component_id).where(
                        components_table.c.component_id == component_id,
                        components_table.c.deleted_at.is_(None),
                    )
                    if user_id is not None:
                        still_live_stmt = still_live_stmt.where(components_table.c.user_id == user_id)
                    still_live = sess.execute(still_live_stmt).scalar_one_or_none()
                    if still_live is None:
                        # Concurrent archive won: same verdict as the pre-check.
                        return False
                    raise ComponentVersionConflictError(
                        f"Component {component_id} current version changed; expected {expected_current_version}"
                    )

                # The live version must not pin an archived child: the component
                # would resolve and dispatch with that member missing. Stage
                # alone does not say this - a config keeps its published stage
                # after its component is archived. Checked after the pointer
                # write, and the child rows are locked, so a concurrent archive
                # of a child cannot slip past; a violation rolls the pointer
                # move back. Children with no catalog row are code-defined and
                # pass.
                if links_table is not None:
                    pinned = sess.execute(
                        select(links_table.c.child_component_id).where(
                            links_table.c.parent_component_id == component_id,
                            links_table.c.parent_version == version,
                            links_table.c.link_kind.in_(PIN_LINK_KINDS),
                        )
                    ).fetchall()
                    child_ids = {row.child_component_id for row in pinned if row.child_component_id}
                    if child_ids:
                        child_rows = sess.execute(
                            select(components_table.c.component_id, components_table.c.deleted_at)
                            .where(components_table.c.component_id.in_(child_ids))
                            .with_for_update()
                        ).fetchall()
                        archived_children = sorted(
                            str(row.component_id) for row in child_rows if row.deleted_at is not None
                        )
                        if archived_children:
                            raise ComponentDependencyError(
                                f"Cannot make {component_id} v{version} current: pinned child(ren) "
                                f"{', '.join(archived_children)} are archived. Restore them first."
                            )

            log_debug(f"Set {component_id} current version to {version}")
            return True

        except Exception as e:
            log_error(f"Error setting current version: {str(e)}")
            raise

    # --- Component Links ---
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
        try:
            table = self._get_table(table_type="component_links")
            if table is None:
                return []

            with self.Session() as sess:
                stmt = (
                    select(table)
                    .where(
                        table.c.parent_component_id == component_id,
                        table.c.parent_version == version,
                    )
                    .order_by(table.c.position)
                )
                if link_kind is not None:
                    stmt = stmt.where(table.c.link_kind == link_kind)

                rows = sess.execute(stmt).mappings().all()
                return [dict(r) for r in rows]

        except Exception as e:
            log_error(f"Error getting links: {str(e)}")
            raise

    def get_dependents(
        self,
        component_id: str,
        version: Optional[int] = None,
        active_parents_only: bool = False,
        parent_user_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Find all components that reference this component.

        Args:
            component_id: The component ID to find dependents of.
            version: Optional specific version. If None, finds links to any version.
            active_parents_only: Only count links whose parent component is not
                archived and whose parent version is not tombstoned.
            parent_user_id: When set, count only parents this user owns, plus
                unowned (shared) ones. Used where the answer decides an
                owner-scoped write: a parent the caller can neither see nor
                edit must not veto that caller's own delete.

        Returns:
            List of link dictionaries showing what depends on this component.
        """
        try:
            table = self._get_table(table_type="component_links")
            if table is None:
                return []
            components_table = self._get_table(table_type="components")
            configs_table = self._get_table(table_type="component_configs")

            with self.Session() as sess:
                return self._dependents_in_session(
                    sess,
                    table,
                    components_table,
                    configs_table,
                    component_id,
                    version=version,
                    active_parents_only=active_parents_only,
                    parent_user_id=parent_user_id,
                )

        except Exception as e:
            log_error(f"Error getting dependents: {str(e)}")
            raise

    def _dependents_in_session(
        self,
        sess,
        links_table,
        components_table,
        configs_table,
        component_id: str,
        version: Optional[int] = None,
        active_parents_only: bool = False,
        parent_user_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """The dependents read, run on a session the caller already holds.

        The tables are passed in because the caller may hold an open
        transaction on this scoped session; _get_table would try to begin a
        second one.
        """
        if links_table is None:
            return []
        stmt = select(links_table).where(links_table.c.child_component_id == component_id)
        if version is not None:
            stmt = stmt.where(links_table.c.child_version == version)
        if active_parents_only and components_table is not None and configs_table is not None:
            stmt = (
                stmt.join(
                    components_table,
                    components_table.c.component_id == links_table.c.parent_component_id,
                )
                .join(
                    configs_table,
                    and_(
                        configs_table.c.component_id == links_table.c.parent_component_id,
                        configs_table.c.version == links_table.c.parent_version,
                    ),
                )
                .where(
                    components_table.c.deleted_at.is_(None),
                    configs_table.c.stage != DELETED_CONFIG_STAGE,
                )
            )
            if parent_user_id is not None:
                stmt = stmt.where(
                    or_(
                        components_table.c.user_id == parent_user_id,
                        components_table.c.user_id.is_(None),
                    )
                )
        elif parent_user_id is not None and components_table is not None:
            # The scope needs the parent row even when liveness does not.
            stmt = stmt.join(
                components_table,
                components_table.c.component_id == links_table.c.parent_component_id,
            ).where(
                or_(
                    components_table.c.user_id == parent_user_id,
                    components_table.c.user_id.is_(None),
                )
            )

        results = sess.execute(stmt).fetchall()
        # The join widens the row; keep only the link columns.
        return [{k: v for k, v in row._mapping.items() if k in links_table.c.keys()} for row in results]

    def _refuse_if_dependents(
        self,
        sess,
        links_table,
        components_table,
        configs_table,
        component_id: str,
        active_parents_only: bool,
        parent_user_id: Optional[str] = None,
    ) -> None:
        """Raise ComponentDependencyError when another component pins this one."""
        dependents = self._dependents_in_session(
            sess,
            links_table,
            components_table,
            configs_table,
            component_id,
            active_parents_only=active_parents_only,
            parent_user_id=parent_user_id,
        )
        if dependents:
            parents = sorted({str(d["parent_component_id"]) for d in dependents if d.get("parent_component_id")})
            raise ComponentDependencyError(
                f"Cannot delete {component_id}: referenced by {', '.join(str(x) for x in parents)}"
            )

    def _validate_links_in_session(
        self,
        sess,
        parent_component_id: str,
        links: List[Dict[str, Any]],
        components_table,
        links_table,
    ) -> None:
        """Backstop validation for links being written under one parent.

        Checks that every child exists and is not archived, and that the new
        edges do not close a cycle through the existing active links. Stage
        rules (published parents pin published children) and link-kind typing
        stay at the control plane; unknown link kinds (for example a future
        "prompt" kind) pass through untouched.

        The tables are passed in because the caller holds an open transaction
        on this scoped session; _get_table would try to begin a second one.
        """
        if components_table is None:
            return

        child_ids = {link["child_component_id"] for link in links if link.get("child_component_id")}
        # Self-links are the smallest cycle.
        if parent_component_id in child_ids:
            raise ComponentCycleError(f"Component {parent_component_id} cannot reference itself")

        if child_ids:
            rows = sess.execute(
                select(components_table.c.component_id, components_table.c.deleted_at).where(
                    components_table.c.component_id.in_(child_ids)
                )
            ).fetchall()
            found = {r.component_id: r.deleted_at for r in rows}
            for child_id in sorted(child_ids):
                if child_id not in found:
                    # A code-defined child has no row; the control plane decides
                    # whether that is allowed, so absence is not an error here.
                    continue
                if found[child_id] is not None:
                    raise ComponentArchivedError(f"Cannot link {parent_component_id} to archived component {child_id}")

        # Cycle check: DFS from the new children through the existing links.
        # Only the new edges can introduce a cycle, so the walk starts there
        # instead of loading the whole table.
        if links_table is None or not child_ids:
            return
        visited: set = set()
        frontier = list(child_ids)
        while frontier:
            current = frontier.pop()
            if current in visited:
                continue
            visited.add(current)
            rows = sess.execute(
                select(links_table.c.child_component_id).where(links_table.c.parent_component_id == current)
            ).fetchall()
            for row in rows:
                nxt = row.child_component_id
                if nxt == parent_component_id:
                    raise ComponentCycleError(
                        f"Linking {parent_component_id} -> {current} would close a reference cycle"
                    )
                if nxt not in visited:
                    frontier.append(nxt)

    def _resolve_version(
        self,
        component_id: str,
        version: Optional[int],
    ) -> Optional[int]:
        """Resolve a version number, handling None as 'current'.

        Args:
            component_id: The component ID.
            version: Version number or None for current.

        Returns:
            Resolved version number, or None if component missing/deleted or no current.
        """
        if version is not None:
            return version

        try:
            components_table = self._get_table(table_type="components")
            if components_table is None:
                return None

            with self.Session() as sess:
                return sess.execute(
                    select(components_table.c.current_version).where(
                        components_table.c.component_id == component_id,
                        components_table.c.deleted_at.is_(None),
                    )
                ).scalar_one_or_none()

        except Exception as e:
            log_error(f"Error resolving version: {str(e)}")
            raise

    def load_component_graph(
        self,
        component_id: str,
        version: Optional[int] = None,
        label: Optional[str] = None,
        *,
        _visited: Optional[Set[str]] = None,
        _max_depth: int = 50,
    ) -> Optional[Dict[str, Any]]:
        """Load a component with its full resolved graph.

        Tracks the ACTIVE recursion path, not every node seen, so a shared
        child in a valid DAG loads normally while a true cycle returns a stub
        with cycle_detected=True instead of recursing forever.
        Has a max depth guard to prevent stack overflow.

        Args:
            component_id: The component ID.
            version: Specific version or None for current.
            label: Optional label of the component.
            _visited: Internal cycle tracking (do not pass).
            _max_depth: Internal depth limit (do not pass).

        Returns:
            Dictionary with component, config, children, and resolved_versions.
            Returns None if component not found or depth exceeded.
        """
        try:
            if _max_depth <= 0:
                return None

            if _visited is None:
                _visited = set()
            if component_id in _visited:
                return {
                    "component": {"component_id": component_id},
                    "config": None,
                    "children": [],
                    "resolved_versions": {},
                    "cycle_detected": True,
                }
            # A new set per recursion branch keeps siblings out of each
            # other's path: only ancestors count for cycle detection.
            _visited = _visited | {component_id}

            component = self.get_component(component_id)
            if component is None:
                return None

            resolved_version = self._resolve_version(component_id, version)
            if resolved_version is None:
                return None

            config = self.get_config(component_id, version=resolved_version)
            if config is None:
                return None

            links = self.get_links(component_id, resolved_version)

            children: List[Dict[str, Any]] = []
            resolved_versions: Dict[str, Optional[int]] = {component_id: resolved_version}

            for link in links:
                child_id = link["child_component_id"]
                child_ver = link.get("child_version")

                resolved_child_ver = self._resolve_version(child_id, child_ver)
                resolved_versions[child_id] = resolved_child_ver

                if resolved_child_ver is None:
                    children.append(
                        {
                            "link": link,
                            "graph": None,
                            "error": "child_version_unresolvable",
                        }
                    )
                    continue

                child_graph = self.load_component_graph(
                    child_id,
                    version=resolved_child_ver,
                    _visited=_visited,
                    _max_depth=_max_depth - 1,
                )

                if child_graph:
                    resolved_versions.update(child_graph.get("resolved_versions", {}))

                children.append({"link": link, "graph": child_graph})

            return {
                "component": component,
                "config": config,
                "children": children,
                "resolved_versions": resolved_versions,
            }

        except Exception as e:
            log_error(f"Error loading component graph: {str(e)}")
            raise

    # -- Learning methods --
    def get_learning(
        self,
        learning_type: str,
        user_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        team_id: Optional[str] = None,
        workflow_id: Optional[str] = None,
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
            workflow_id: Filter by workflow ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID (for entity-specific learnings).
            entity_type: Filter by entity type ('person', 'company', etc.).

        Returns:
            Dict with 'content' key containing the learning data, or None.
        """
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return None

            with self.Session() as sess:
                stmt = select(table).where(table.c.learning_type == learning_type)

                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                if workflow_id is not None:
                    stmt = stmt.where(table.c.workflow_id == workflow_id)
                if session_id is not None:
                    stmt = stmt.where(table.c.session_id == session_id)
                if namespace is not None:
                    stmt = stmt.where(table.c.namespace == namespace)
                if entity_id is not None:
                    stmt = stmt.where(table.c.entity_id == entity_id)
                if entity_type is not None:
                    stmt = stmt.where(table.c.entity_type == entity_type)

                result = sess.execute(stmt).fetchone()
                if result is None:
                    return None

                row = dict(result._mapping)
                return {"content": row.get("content")}

        except Exception as e:
            log_debug(f"Error retrieving learning: {e}")
            return None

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
        try:
            table = self._get_table(table_type="learnings", create_table_if_not_found=True)
            if table is None:
                return

            current_time = int(time.time())

            with self.Session() as sess, sess.begin():
                stmt = postgresql.insert(table).values(
                    learning_id=id,
                    learning_type=learning_type,
                    namespace=namespace,
                    user_id=user_id,
                    agent_id=agent_id,
                    team_id=team_id,
                    session_id=session_id,
                    entity_id=entity_id,
                    entity_type=entity_type,
                    content=content,
                    metadata=metadata,
                    created_at=current_time,
                    updated_at=current_time,
                )
                stmt = stmt.on_conflict_do_update(
                    index_elements=["learning_id"],
                    set_=dict(
                        content=content,
                        metadata=metadata,
                        updated_at=current_time,
                    ),
                )
                sess.execute(stmt)

            log_debug(f"Upserted learning: {id}")

        except Exception as e:
            log_debug(f"Error upserting learning: {e}")

    def delete_learning(self, id: str) -> bool:
        """Delete a learning record.

        Args:
            id: The learning ID to delete.

        Returns:
            True if deleted, False otherwise.
        """
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return False

            with self.Session() as sess, sess.begin():
                stmt = table.delete().where(table.c.learning_id == id)
                result = sess.execute(stmt)
                return result.rowcount > 0

        except Exception as e:
            log_debug(f"Error deleting learning: {e}")
            return False

    def update_learning(self, id: str, content: Dict[str, Any], metadata: Optional[Dict[str, Any]] = None) -> bool:
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return False

            with self.Session() as sess, sess.begin():
                stmt = (
                    table.update()
                    .where(table.c.learning_id == id)
                    .values(content=content, metadata=metadata, updated_at=int(time.time()))
                )
                result = sess.execute(stmt)
                return (result.rowcount or 0) > 0

        except Exception as e:
            log_error(f"Error updating learning: {e}")
            raise e

    def delete_user_learnings(self, user_id: str, learning_type: Optional[str] = None) -> int:
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return 0

            with self.Session() as sess, sess.begin():
                stmt = table.delete().where(table.c.user_id == user_id)
                if learning_type is not None:
                    stmt = stmt.where(table.c.learning_type == learning_type)
                result = sess.execute(stmt)
                return result.rowcount or 0

        except Exception as e:
            log_error(f"Error deleting user learnings: {e}")
            raise e

    def get_learnings(
        self,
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
        """Get multiple learning records.

        Args:
            learning_type: Filter by learning type.
            user_id: Filter by user ID.
            agent_id: Filter by agent ID.
            team_id: Filter by team ID.
            workflow_id: Filter by workflow ID.
            session_id: Filter by session ID.
            namespace: Filter by namespace ('user', 'global', or custom).
            entity_id: Filter by entity ID (for entity-specific learnings).
            entity_type: Filter by entity type ('person', 'company', etc.).
            limit: Maximum number of records to return.

        Returns:
            List of learning records.
        """
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return []

            with self.Session() as sess:
                stmt = select(table)

                if learning_type is not None:
                    stmt = stmt.where(table.c.learning_type == learning_type)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                if workflow_id is not None:
                    stmt = stmt.where(table.c.workflow_id == workflow_id)
                if session_id is not None:
                    stmt = stmt.where(table.c.session_id == session_id)
                if namespace is not None:
                    stmt = stmt.where(table.c.namespace == namespace)
                if entity_id is not None:
                    stmt = stmt.where(table.c.entity_id == entity_id)
                if entity_type is not None:
                    stmt = stmt.where(table.c.entity_type == entity_type)

                stmt = stmt.order_by(table.c.updated_at.desc())

                if limit is not None:
                    stmt = stmt.limit(limit)

                result = sess.execute(stmt).fetchall()
                return [dict(row._mapping) for row in result]

        except Exception as e:
            log_debug(f"Error getting learnings: {e}")
            return []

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
        """Search learning records by text query. See BaseDb.search_learnings.

        The content column is JSONB, which has no ILIKE operator - it is cast
        to TEXT first (the same shape get_user_memories uses for
        search_content). The query matches in both its space and underscore
        forms. Errors are raised, never swallowed.
        """
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return []

            patterns = learning_search_patterns(query)
            if not patterns:
                return []

            with self.Session() as sess:
                stmt = select(table)

                if learning_type is not None:
                    stmt = stmt.where(table.c.learning_type == learning_type)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                if workflow_id is not None:
                    stmt = stmt.where(table.c.workflow_id == workflow_id)
                if session_id is not None:
                    stmt = stmt.where(table.c.session_id == session_id)
                if namespace is not None:
                    stmt = stmt.where(table.c.namespace == namespace)
                if entity_id is not None:
                    stmt = stmt.where(table.c.entity_id == entity_id)
                if entity_type is not None:
                    stmt = stmt.where(table.c.entity_type == entity_type)

                content_text = func.cast(table.c.content, postgresql.TEXT)
                stmt = stmt.where(or_(*[content_text.ilike(pattern, escape="\\") for pattern in patterns]))

                stmt = stmt.order_by(table.c.updated_at.desc().nulls_last())
                if limit is not None:
                    stmt = stmt.limit(limit)

                result = sess.execute(stmt).fetchall()
                return [dict(row._mapping) for row in result]

        except Exception as e:
            log_error(f"Error searching learnings: {e}")
            raise e

    def get_learning_by_id(self, id: str) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return None
            with self.Session() as sess:
                result = sess.execute(select(table).where(table.c.learning_id == id)).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_error(f"Error getting learning by id: {e}")
            raise e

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
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return [], 0

            with self.Session() as sess:
                stmt = select(table)
                if learning_type is not None:
                    stmt = stmt.where(table.c.learning_type == learning_type)
                if user_id is not None:
                    if include_global:
                        stmt = stmt.where((table.c.user_id == user_id) | (table.c.user_id.is_(None)))
                    else:
                        stmt = stmt.where(table.c.user_id == user_id)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                if session_id is not None:
                    stmt = stmt.where(table.c.session_id == session_id)
                if namespace is not None:
                    stmt = stmt.where(table.c.namespace == namespace)
                if entity_id is not None:
                    stmt = stmt.where(table.c.entity_id == entity_id)
                if entity_type is not None:
                    stmt = stmt.where(table.c.entity_type == entity_type)

                count_stmt = select(func.count()).select_from(stmt.subquery())
                total_count = sess.execute(count_stmt).scalar() or 0

                stmt = apply_sorting(stmt, table, sort_by or "updated_at", sort_order or "desc")
                stmt = stmt.limit(limit).offset((page - 1) * limit)
                result = sess.execute(stmt).fetchall()
                return [dict(row._mapping) for row in result], int(total_count)

        except Exception as e:
            log_error(f"Error listing learnings: {e}")
            raise e

    def get_learnings_user_stats(
        self,
        learning_type: Optional[str] = None,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        user_id: Optional[str] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        validate_pagination(limit, page)
        try:
            table = self._get_table(table_type="learnings")
            if table is None:
                return [], 0

            with self.Session() as sess:
                last_updated_col = func.max(table.c.updated_at)
                stmt = select(
                    table.c.user_id,
                    last_updated_col.label("last_learning_updated_at"),
                )
                if learning_type is not None:
                    stmt = stmt.where(table.c.learning_type == learning_type)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                else:
                    stmt = stmt.where(table.c.user_id.is_not(None))
                stmt = stmt.group_by(table.c.user_id)

                sort_columns = {
                    "user_id": table.c.user_id,
                    "last_learning_updated_at": last_updated_col,
                }
                sort_col = sort_columns.get(sort_by or "last_learning_updated_at", last_updated_col)
                stmt = stmt.order_by(sort_col.asc() if sort_order == "asc" else sort_col.desc())

                count_stmt = select(func.count()).select_from(stmt.subquery())
                total_count = sess.execute(count_stmt).scalar() or 0

                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = sess.execute(stmt).fetchall()
                return [
                    {
                        "user_id": row.user_id,
                        "last_learning_updated_at": row.last_learning_updated_at,
                    }
                    for row in result
                ], int(total_count)

        except Exception as e:
            log_error(f"Error getting learning user stats: {e}")
            raise e

    # -- Schedule methods --
    # User-facing methods take an optional ``user_id`` filter. ``claim_due_schedule`` and
    # ``release_schedule`` intentionally don't: the poller fires schedules for every user.
    def get_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return None
            with self.Session() as sess:
                stmt = select(table).where(table.c.id == schedule_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = sess.execute(stmt).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_debug(f"Error getting schedule: {e}")
            return None

    def get_schedule_by_name(self, name: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return None
            with self.Session() as sess:
                stmt = select(table).where(table.c.name == name)
                # Names are unique per owner: ``None`` addresses the unowned bucket,
                # never another owner's schedule of the same name.
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                else:
                    stmt = stmt.where(table.c.user_id.is_(None))
                result = sess.execute(stmt).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_debug(f"Error getting schedule by name: {e}")
            return None

    def get_schedules(
        self,
        enabled: Optional[bool] = None,
        limit: int = 100,
        page: int = 1,
        user_id: Optional[str] = None,
        raise_on_error: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                # _get_table also returns None on connection errors (is_table_available
                # swallows them), so strict callers must not see this as an empty catalog
                if raise_on_error:
                    raise RuntimeError("schedules table unavailable (database error or table never created)")
                return [], 0
            with self.Session() as sess:
                # Build base query with filters
                base_query = select(table)
                if enabled is not None:
                    base_query = base_query.where(table.c.enabled == enabled)
                if user_id is not None:
                    base_query = base_query.where(table.c.user_id == user_id)

                # Get total count
                count_stmt = select(func.count()).select_from(base_query.alias())
                total_count = sess.execute(count_stmt).scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                # Get paginated results (id is a unique tiebreaker so offset pages do not overlap
                # or skip rows when many schedules share a created_at second)
                stmt = base_query.order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit).offset(offset)
                results = sess.execute(stmt).fetchall()
                return [dict(row._mapping) for row in results], total_count
        except Exception as e:
            log_debug(f"Error listing schedules: {e}")
            if raise_on_error:
                raise
            return [], 0

    def create_schedule(self, schedule_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            table = self._get_table(table_type="schedules", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create schedules table")
            with self.Session() as sess, sess.begin():
                sess.execute(table.insert().values(**schedule_data))
            return schedule_data
        except Exception as e:
            log_error(f"Error creating schedule: {str(e)}")
            raise

    def update_schedule(
        self,
        schedule_id: str,
        user_id: Optional[str] = None,
        *,
        preserve_updated_at: bool = False,
        expected_routine: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> Optional[Dict[str, Any]]:
        from agno.db.schemas.scheduler import validate_schedule_update

        validate_schedule_update(kwargs)
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return None
            if kwargs.get("enabled") is True:
                # A system-set disabled_reason describes why the row was off;
                # turning it on retires the explanation.
                kwargs.setdefault("disabled_reason", None)
            if not preserve_updated_at:
                kwargs["updated_at"] = int(time.time())
            with self.Session() as sess, sess.begin():
                stmt = table.update().where(table.c.id == schedule_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                if expected_routine is not None:
                    for key, value in expected_routine.items():
                        stmt = stmt.where(table.c[key] == value)
                result = sess.execute(stmt.values(**kwargs))
                if expected_routine is not None and result.rowcount == 0:
                    return None
            return self.get_schedule(schedule_id, user_id=user_id)
        except Exception as e:
            # Let a unique-violation (rename onto a name taken in the same owner bucket)
            # propagate so the router maps it to 409
            from agno.db.utils import is_unique_violation

            if is_unique_violation(e):
                raise
            log_debug(f"Error updating schedule: {e}")
            return None

    def delete_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> bool:
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return False
            runs_table = self._get_table(table_type="schedule_runs")
            with self.Session() as sess, sess.begin():
                if runs_table is not None:
                    # Mirror the owner guard on the cascade so another user's runs aren't deleted
                    runs_delete = runs_table.delete().where(runs_table.c.schedule_id == schedule_id)
                    if user_id is not None:
                        runs_delete = runs_delete.where(runs_table.c.user_id == user_id)
                    sess.execute(runs_delete)
                delete_stmt = table.delete().where(table.c.id == schedule_id)
                if user_id is not None:
                    delete_stmt = delete_stmt.where(table.c.user_id == user_id)
                result = sess.execute(delete_stmt)
                return result.rowcount > 0
        except Exception as e:
            log_debug(f"Error deleting schedule: {e}")
            return False

    def disable_schedules_for_target(
        self,
        target_type: str,
        target_id: str,
        reason: Optional[str] = None,
    ) -> int:
        """Disable every enabled schedule aimed at one component; returns the count.

        Matches provenance-tagged rows (target_type/target_id) AND generic rows
        whose endpoint is that component's run endpoint - a schedule that can
        only 404 against an archived target is not a schedule. A system reason
        lands in disabled_reason so the owner's next read explains the flip;
        enable clears it. Crosses owners deliberately: archiving the target is
        a system action.

        delete_component runs this same cascade inside the transaction that
        removes the target, so archiving through the catalog needs no second
        call; this stays public for targets that have no catalog row.
        """
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return 0
            with self.Session() as sess, sess.begin():
                return self._disable_schedules_for_target_in_session(sess, table, target_type, target_id, reason)
        except Exception as e:
            log_error(f"Error disabling schedules for target: {e}")
            raise

    def _disable_schedules_for_target_in_session(
        self,
        sess,
        table,
        target_type: str,
        target_id: str,
        reason: Optional[str] = None,
    ) -> int:
        """The cascade write, run on a session the caller already holds.

        The table is passed in because the caller may hold an open transaction
        on this scoped session; _get_table would try to begin a second one.
        """
        from sqlalchemy import literal

        from agno.db.schemas.scheduler import build_run_endpoint

        endpoint = build_run_endpoint(target_type, target_id)
        # RUN_ENDPOINT_RE accepts an optional trailing slash, so a stored
        # "/agents/x/runs/" is a valid run endpoint that plain equality would
        # miss - matching both spellings keeps the cascade from leaking rows.
        #
        # The match stays TYPED. Keying on the id alone would look tempting
        # (the id is unique inside the catalog) but a schedule's target need
        # not be in the catalog at all: a code-defined component of another
        # type can hold the same id, and disabling its schedules from an
        # unrelated tenant's archive is not a cascade, it is collateral. The
        # type is kept honest at the other end instead - upsert_component
        # refuses to rewrite it.
        endpoints = [endpoint, endpoint + "/"]
        result = sess.execute(
            table.update()
            .where(
                or_(
                    and_(table.c.target_type == target_type, table.c.target_id == target_id),
                    table.c.endpoint.in_(endpoints),
                ),
                table.c.enabled.is_(True),
            )
            # An archive cascade is not a user edit, so a Company routine keeps its last-edit time.
            .values(
                enabled=False,
                disabled_reason=reason,
                updated_at=case(
                    (table.c.managed_by == "company", table.c.updated_at),
                    else_=literal(int(time.time()), table.c.updated_at.type),
                ),
            )
        )
        return int(result.rowcount or 0)

    def stamp_schedule_provenance(self, schedule_id: str, **provenance: Any) -> bool:
        """Write provenance columns the generic update_schedule refuses.

        The trusted path for control planes: managed_by, target_type,
        target_id, created_by_*/updated_by_*. Never touches ownership or the
        mutable surface.
        """
        allowed = {
            "managed_by",
            "target_type",
            "target_id",
            "created_by_run_id",
            "created_by_session_id",
            "updated_by_run_id",
            "updated_by_session_id",
        }
        rejected = sorted(set(provenance) - allowed)
        if rejected:
            raise ValueError(f"stamp_schedule_provenance cannot write {rejected}")
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return False
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    table.update().where(table.c.id == schedule_id).values(updated_at=int(time.time()), **provenance)
                )
            return result.rowcount > 0
        except Exception as e:
            log_error(f"Error stamping schedule provenance: {e}")
            raise

    def claim_due_schedule(
        self,
        worker_id: str,
        lock_grace_seconds: int = 300,
        *,
        exclude_managed_by: Optional[str] = None,
        exclude_schedule_id: Optional[str] = None,
        allowed_endpoints_by_owner: Optional[Dict[str, List[str]]] = None,
    ) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return None
            from agno.db.sql.scheduler import schedule_claim_filters

            claim_filters = schedule_claim_filters(
                table, exclude_managed_by, exclude_schedule_id, allowed_endpoints_by_owner
            )
            now = int(time.time())
            stale_lock_threshold = now - lock_grace_seconds

            with self.Session() as sess, sess.begin():
                # Atomic UPDATE...RETURNING with subquery for TOCTOU safety
                subq = (
                    select(table.c.id)
                    .where(
                        table.c.enabled == True,  # noqa: E712
                        table.c.next_run_at <= now,
                        *claim_filters,
                        or_(
                            table.c.locked_by.is_(None),
                            table.c.locked_at <= stale_lock_threshold,
                        ),
                    )
                    .order_by(table.c.next_run_at.asc())
                    .limit(1)
                    .with_for_update(skip_locked=True)
                    .scalar_subquery()
                )
                stmt = (
                    update(table)
                    .where(table.c.id == subq)
                    .values(locked_by=worker_id, locked_at=now)
                    .returning(*table.c)
                )
                result = sess.execute(stmt).fetchone()
                if result is None:
                    return None
                return dict(result._mapping)
        except Exception as e:
            log_debug(f"Error claiming schedule: {e}")
            return None

    def release_schedule(
        self,
        schedule_id: str,
        next_run_at: Optional[int] = None,
        *,
        worker_id: Optional[str] = None,
        locked_at: Optional[int] = None,
        preserve_updated_at: bool = False,
    ) -> bool:
        try:
            table = self._get_table(table_type="schedules")
            if table is None:
                return False
            updates: Dict[str, Any] = {"locked_by": None, "locked_at": None}
            if not preserve_updated_at:
                updates["updated_at"] = int(time.time())
            # A cron may be cleared while this claim is running. Never re-arm
            # an on-demand schedule using the executor's older schedule snapshot.
            updates["next_run_at"] = case(
                (table.c.cron_expr == "", None),
                # The claim took a due row. A later deadline was set after the claim, e.g. by a cadence edit.
                (table.c.next_run_at > table.c.locked_at, table.c.next_run_at),
                else_=next_run_at if next_run_at is not None else table.c.next_run_at,
            )
            statement = table.update().where(table.c.id == schedule_id)
            if worker_id is not None:
                statement = statement.where(table.c.locked_by == worker_id)
            if locked_at is not None:
                statement = statement.where(table.c.locked_at == locked_at)
            with self.Session() as sess, sess.begin():
                result = sess.execute(statement.values(**updates))
                return result.rowcount > 0
        except Exception as e:
            log_debug(f"Error releasing schedule: {e}")
            return False

    def delete_schedule_runs(self, schedule_id: str, *, before: int) -> int:
        """Expire only completed history for the selected schedule."""
        table = self._get_table(table_type="schedule_runs")
        if table is None:
            return 0
        statement = (
            table.delete()
            .where(table.c.schedule_id == schedule_id, table.c.completed_at < before)
            .returning(table.c.id)
        )
        with self.Session() as sess, sess.begin():
            result = sess.execute(statement)
            return len(result.scalars().all())

    def create_schedule_run(
        self, run_data: Dict[str, Any], *, expected_endpoint: Optional[str] = None
    ) -> Dict[str, Any]:
        try:
            table = self._get_table(table_type="schedule_runs", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create schedule_runs table")
            schedules = self._get_table(table_type="schedules") if expected_endpoint is not None else None
            with self.Session() as sess, sess.begin():
                if expected_endpoint is not None:
                    from agno.db.sql.declarations import reserve_routine_target

                    reserve_routine_target(sess, schedules, run_data["schedule_id"], expected_endpoint)
                sess.execute(table.insert().values(**run_data))
            return run_data
        except Exception as e:
            log_error(f"Error creating schedule run: {str(e)}")
            raise

    def update_schedule_run(self, schedule_run_id: str, **kwargs: Any) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="schedule_runs")
            if table is None:
                return None
            with self.Session() as sess, sess.begin():
                sess.execute(table.update().where(table.c.id == schedule_run_id).values(**kwargs))
            return self.get_schedule_run(schedule_run_id)
        except Exception as e:
            log_debug(f"Error updating schedule run: {e}")
            return None

    def get_schedule_run(self, run_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="schedule_runs")
            if table is None:
                return None
            with self.Session() as sess:
                stmt = select(table).where(table.c.id == run_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = sess.execute(stmt).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_debug(f"Error getting schedule run: {e}")
            return None

    def get_latest_schedule_runs(self, schedule_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Fetch one most recent run per schedule, without per-schedule queries."""
        if not schedule_ids:
            return {}
        table = self._get_table(table_type="schedule_runs")
        if table is None:
            return {}
        ranked = (
            select(
                table,
                func.row_number()
                .over(
                    partition_by=table.c.schedule_id,
                    order_by=(table.c.triggered_at.desc(), table.c.created_at.desc(), table.c.id.desc()),
                )
                .label("position"),
            )
            .where(table.c.schedule_id.in_(schedule_ids))
            .subquery()
        )
        stmt = select(*(ranked.c[column.name] for column in table.columns)).where(ranked.c.position == 1)
        with self.Session() as sess:
            result = sess.execute(stmt)
            return {row._mapping["schedule_id"]: dict(row._mapping) for row in result.fetchall()}

    def get_schedule_runs(
        self,
        schedule_id: str,
        limit: int = 20,
        page: int = 1,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        try:
            table = self._get_table(table_type="schedule_runs")
            if table is None:
                return [], 0
            with self.Session() as sess:
                base_filter = table.c.schedule_id == schedule_id
                if user_id is not None:
                    base_filter = and_(base_filter, table.c.user_id == user_id)

                # Get total count
                count_stmt = select(func.count()).select_from(table).where(base_filter)
                total_count = sess.execute(count_stmt).scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                # Get paginated results
                stmt = select(table).where(base_filter).order_by(table.c.created_at.desc()).limit(limit).offset(offset)
                results = sess.execute(stmt).fetchall()
                return [dict(row._mapping) for row in results], total_count
        except Exception as e:
            log_debug(f"Error getting schedule runs: {e}")
            return [], 0

    # -- Job queue methods --
    #
    # Durable background job queue: one row per accepted run. Claim/lease with
    # SKIP LOCKED (modeled on claim_due_schedule), stale-lock reclaim gated on
    # the attempt budget, and terminal writes fenced on (locked_by, attempt) so
    # a zombie executor that finishes after reclaim has its write discarded.

    def update_run_in_session(
        self,
        session_id: str,
        run_id: str,
        fields: Dict[str, Any],
        expected_attempt: Optional[int] = None,
        user_id: Optional[str] = None,
        content_if_absent: Optional[str] = None,
        session_data: Optional[Dict[str, Any]] = None,
    ) -> "RunPersistOutcome":
        """Sync twin of AsyncPostgresDb.update_run_in_session - ported to the
        denormalized runs table (v3.0); see that docstring."""
        from agno.db.utils import canonical_run_status
        from agno.run.status_persist import RunPersistOutcome

        if fields.get("status") is not None:
            # Same normalization as the async twin: the indexed column and
            # run_data store the canonical uppercase RunStatus.value
            fields = {**fields, "status": canonical_run_status(fields["status"])}
        try:
            runs_table = self._get_table(table_type="runs")
            if runs_table is None:
                return RunPersistOutcome.MISSING
            sessions_table = None
            if session_data is not None:
                sessions_table = self._get_table(table_type="sessions")
                if sessions_table is None:
                    raise RuntimeError("Cannot persist run metadata without its session table")
            with self.Session() as sess, sess.begin():
                row = sess.execute(
                    select(runs_table.c.run_data, runs_table.c.status, runs_table.c.created_at)
                    .where(runs_table.c.run_id == run_id)
                    .where(runs_table.c.session_id == session_id)
                    .where((runs_table.c.user_id == user_id) | (runs_table.c.user_id.is_(None)))
                    .with_for_update()
                ).fetchone()
                if row is None or row[0] is None:
                    return RunPersistOutcome.MISSING
                run = dict(row[0])
                stored_attempt = run.get("queue_attempt")
                if expected_attempt is not None and stored_attempt is not None and stored_attempt > expected_attempt:
                    return RunPersistOutcome.STALE_ATTEMPT  # zombie writer fenced out
                stored_status = str(run.get("status") or row[1] or "").lower()
                incoming_status = str(fields.get("status") or "").lower()
                if stored_status in ("completed", "cancelled") and incoming_status and incoming_status != stored_status:
                    return RunPersistOutcome.TERMINAL_REFUSED  # terminal row wins
                run.update(fields)
                if content_if_absent is not None and not run.get("content"):
                    run["content"] = content_if_absent
                if expected_attempt is not None:
                    run["queue_attempt"] = expected_attempt
                values: Dict[str, Any] = {
                    "run_data": sanitize_postgres_strings(run),
                    "updated_at": int(time.time()),
                }
                if fields.get("status") is not None:
                    values["status"] = fields["status"]
                sess.execute(update(runs_table).where(runs_table.c.run_id == run_id).values(**values))
                self._reopen_metrics_days(sess, [row[2]])
                if sessions_table is not None:
                    session_write = sess.execute(
                        update(sessions_table)
                        .where(sessions_table.c.session_id == session_id)
                        .where((sessions_table.c.user_id == user_id) | sessions_table.c.user_id.is_(None))
                        .values(session_data=sanitize_postgres_strings(session_data), updated_at=int(time.time()))
                        .returning(sessions_table.c.session_id)
                    )
                    if session_write.scalar_one_or_none() is None:
                        raise RuntimeError("Cannot persist run metadata without its owned session")
                return RunPersistOutcome.UPDATED
        except Exception as e:
            log_warning(f"Error updating run in runs table: {e}")
            raise

    def append_run_to_session_if_absent(
        self,
        session_id: str,
        run_dict: Dict[str, Any],
        user_id: Optional[str] = None,
    ) -> Optional[bool]:
        """Sync twin of AsyncPostgresDb.append_run_to_session_if_absent -
        ported to the denormalized runs table (v3.0); see that docstring."""
        from sqlalchemy.exc import IntegrityError

        from agno.db.utils import build_single_run_row

        try:
            runs_table = self._get_table(table_type="runs", create_table_if_not_found=True)
            if runs_table is None:
                return None
            row = build_single_run_row(run=run_dict, session_id=session_id, user_id=user_id, run_index=None)
            row["run_data"] = sanitize_postgres_strings(row["run_data"])
            try:
                with self.Session() as sess, sess.begin():
                    if row.get("run_index") is None:
                        # Same-session backfill serialization - see upsert_run
                        sess.execute(
                            text("SELECT pg_advisory_xact_lock(hashtext('agno_run_index'), hashtext(:sid))"),
                            {"sid": session_id},
                        )
                        current_max = sess.execute(
                            select(func.max(runs_table.c.run_index)).where(runs_table.c.session_id == session_id)
                        ).scalar()
                        row["run_index"] = (current_max + 1) if current_max is not None else 0
                    stmt = (
                        postgresql.insert(runs_table)
                        .values(**row)
                        .on_conflict_do_nothing(index_elements=["run_id"])
                        .returning(runs_table.c.created_at)
                    )
                    inserted = sess.execute(stmt).fetchone()
                    if inserted is None:
                        return False
                    self._reopen_metrics_days(sess, [inserted.created_at])
                    return True
            except IntegrityError:
                # FK violation: no session row yet - caller creates it and retries
                return None
        except Exception as e:
            log_warning(f"Error appending run to runs table (caller falls back): {e}")
            return None

    def insert_session_if_absent(self, session: Session) -> Optional[bool]:
        """Insert the session row only when no row with this session_id exists
        (INSERT ... ON CONFLICT DO NOTHING).

        The missing half of the atomic queued-run prepare: when the session
        does not exist yet, append_run_to_session_if_absent has no row to
        lock, and the legacy create-and-save fallback re-opened the unlocked
        read-check-save window (a worker completing the run inside it was
        clobbered back to PENDING). Creating the row this way instead makes
        the append primitive always applicable - no whole-session save
        remains on the prepare path.

        Returns True (inserted), False (a row already existed - the
        concurrent writer's row is authoritative), None (error - the caller
        falls back to the legacy path).
        """
        try:
            table = self._get_table(table_type="sessions", create_table_if_not_found=True)
            if table is None:
                return None
            session_dict = session.to_dict()
            for data_field in ("agent_data", "team_data", "workflow_data", "session_data", "summary", "metadata"):
                if session_dict.get(data_field):
                    session_dict[data_field] = sanitize_postgres_strings(session_dict[data_field])
            values: Dict[str, Any] = dict(
                session_id=session_dict.get("session_id"),
                user_id=session_dict.get("user_id"),
                session_data=session_dict.get("session_data"),
                summary=session_dict.get("summary"),
                metadata=session_dict.get("metadata"),
                created_at=session_dict.get("created_at"),
                updated_at=session_dict.get("created_at"),
            )
            if isinstance(session, AgentSession):
                values.update(
                    session_type=SessionType.AGENT.value,
                    agent_id=session_dict.get("agent_id"),
                    agent_data=session_dict.get("agent_data"),
                )
            elif isinstance(session, TeamSession):
                values.update(
                    session_type=SessionType.TEAM.value,
                    team_id=session_dict.get("team_id"),
                    team_data=session_dict.get("team_data"),
                )
            elif isinstance(session, WorkflowSession):
                values.update(
                    session_type=SessionType.WORKFLOW.value,
                    workflow_id=session_dict.get("workflow_id"),
                    workflow_data=session_dict.get("workflow_data"),
                )
            else:
                return None
            with self.Session() as sess, sess.begin():
                # RETURNING yields a row only when the insert landed; rowcount
                # is unreliable here (psycopg3 reports -1 for this statement)
                stmt = (
                    postgresql.insert(table)
                    .values(**values)
                    .on_conflict_do_nothing(index_elements=["session_id"])
                    .returning(table.c.created_at)
                )
                inserted = sess.execute(stmt).fetchone()
                if inserted is None:
                    return False
                self._reopen_metrics_days(sess, [inserted.created_at])
                return True
        except Exception as e:
            log_warning(f"Error inserting session if absent (caller falls back): {e}")
            return None

    def ensure_jobs_table(self) -> None:
        """Prepare durable queue storage before polling or accepting continuations.

        Stores without this optional hook retain lazy initialization. Propagate
        provisioning failures so the worker can report unavailable storage.
        """
        try:
            table = self._get_table(table_type="jobs", create_table_if_not_found=True)
        except Exception as exc:
            # Another replica may have completed the first-time DDL meanwhile.
            cause = getattr(exc, "orig", exc)
            sqlstate = getattr(cause, "sqlstate", getattr(cause, "pgcode", None))
            if sqlstate not in ("42P07", "23505") or not self.table_exists(self.job_table_name):
                raise
            self._invalidate_table_cache(self.job_table_name)
            table = self._get_table(table_type="jobs")
        if table is None:
            raise RuntimeError("Job queue table is unavailable after provisioning")

    def _q_next_session_seq(self, sess: Any, table: Any, job: Dict[str, Any]) -> int:
        """Lock the ticket's session and sequence it after every live ticket there."""
        from agno.job_queue.session import next_session_seq_query, session_claim_lock_key

        lock_key = session_claim_lock_key(table.fullname, job)
        sess.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock_key})
        return (sess.execute(next_session_seq_query(table, job))).scalar_one()

    def enqueue_job(self, job: Dict[str, Any], max_depth: int = 0) -> Dict[str, Any]:
        """Insert an accepted run job.

        Returns {"accepted": bool, "reason": None | "queue_full" | "duplicate",
        "job": row}. On an idempotency-key conflict the existing row is
        returned with reason "duplicate" (client resubmit dedup). The depth
        gate is best-effort (count + insert, not serialized) per the queue's
        portability contract.
        """
        from sqlalchemy.exc import IntegrityError

        from agno.job_queue.session import with_session_seq

        table = self._get_table(table_type="jobs", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Failed to get or create job queue table")
        # Empty-string keys are "no key": the falsy pre-check would skip dedup
        # while the partial-unique index still covered '', turning the second
        # empty-header submit into an IntegrityError -> 500
        if not job.get("idempotency_key"):
            job = {**job, "idempotency_key": None}
        serialized = (job.get("payload") or {}).get("serialize_session") is True
        try:
            with self.Session() as sess, sess.begin():
                if serialized:
                    sess.connection(execution_options={"isolation_level": "READ COMMITTED"})
                # Idempotency FIRST: resubmitting an already-accepted job
                # must return the existing run even when the queue is full
                if job.get("idempotency_key"):
                    row = sess.execute(
                        select(table).where(
                            table.c.idempotency_key == job["idempotency_key"],
                            table.c.user_id.is_not_distinct_from(job.get("user_id")),
                        )
                    ).fetchone()
                    if row is not None:
                        return {"accepted": False, "reason": "duplicate", "job": dict(row._mapping)}
                if max_depth and max_depth > 0:
                    count_stmt = select(func.count()).select_from(table).where(table.c.status == "queued")
                    queued = sess.execute(count_stmt).scalar() or 0
                    if queued >= max_depth:
                        return {"accepted": False, "reason": "queue_full", "job": None}
                if serialized:
                    # Under the session lock a new ticket sorts after every live ticket of its
                    # session, so execution follows store acceptance, not wall-clock seconds.
                    job = with_session_seq(job, self._q_next_session_seq(sess, table, job))
                sess.execute(table.insert().values(**job))
            return {"accepted": True, "reason": None, "job": job}
        except IntegrityError:
            # Without an idempotency key this is a primary-key collision - a
            # programming error, never a client dedup. Swallowing it as
            # "duplicate" would 202 a run that was never enqueued.
            if not job.get("idempotency_key"):
                raise
            # Race on the partial-unique idempotency index: return the winner
            with self.Session() as sess:
                row = sess.execute(
                    select(table).where(
                        table.c.idempotency_key == job["idempotency_key"],
                        table.c.user_id.is_not_distinct_from(job.get("user_id")),
                    )
                ).fetchone()
                if row is not None:
                    return {"accepted": False, "reason": "duplicate", "job": dict(row._mapping)}
            raise

    def claim_job(
        self, worker_id: str, lock_grace_seconds: int = 60, deployment_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Atomically claim the oldest executable job for this worker.

        Executable: queued, or running with a stale lock while the attempt
        budget is not exhausted (crash reclaim). Claiming increments attempt,
        which doubles as the fencing generation. Deployment affinity filters
        BOTH branches (a reclaim executes too): NULL rides anywhere, stamped
        jobs only on matching workers; deployment_id=None degenerates to
        claiming only unstamped jobs.
        """
        from agno.job_queue.session import session_claim_condition, session_claim_lock_key

        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return None
            now = _db_epoch()
            stale = now - lock_grace_seconds
            with self.Session() as sess, sess.begin():
                # The session predicate and lock recheck rely on per-statement snapshots.
                sess.connection(execution_options={"isolation_level": "READ COMMITTED"})
                candidate_query = (
                    select(table)
                    .where(
                        table.c.available_at <= now,
                        session_claim_condition(table),
                        or_(table.c.deployment_id.is_(None), table.c.deployment_id == deployment_id),
                        or_(
                            table.c.status == "queued",
                            and_(
                                table.c.status == "running",
                                table.c.locked_at <= stale,
                                table.c.attempt < table.c.max_attempts,
                            ),
                        ),
                    )
                    .order_by(table.c.created_at.asc(), table.c.id.asc())
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                candidate_row = (sess.execute(candidate_query)).mappings().first()
                if candidate_row is None:
                    return None
                candidate = candidate_row["id"]
                if (candidate_row["payload"] or {}).get("serialize_session") is True:
                    # A concurrent claim of another ticket in this session may have committed
                    # after the candidate scan; recheck under the session lock.
                    lock_key = session_claim_lock_key(table.fullname, dict(candidate_row))
                    locked = (
                        sess.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": lock_key})
                    ).scalar_one()
                    if not locked:
                        return None
                    eligible = (
                        sess.execute(select(table.c.id).where(table.c.id == candidate, session_claim_condition(table)))
                    ).first()
                    if eligible is None:
                        return None
                stmt = (
                    update(table)
                    .where(table.c.id == candidate)
                    .values(
                        status="running",
                        locked_by=worker_id,
                        locked_at=now,
                        attempt=table.c.attempt + 1,
                        updated_at=now,
                    )
                    .returning(*table.c)
                )
                row = sess.execute(stmt).fetchone()
                return dict(row._mapping) if row is not None else None
        except Exception as e:
            log_error(f"Job queue store: claim failed for worker {worker_id} (deployment={deployment_id}): {e}")
            return None

    def heartbeat_jobs(self, worker_id: str, job_ids: List[str]) -> int:
        """Refresh locked_at for this worker's in-flight jobs (keeps the lock
        grace small without long runs being reclaimed while alive)."""
        if not job_ids:
            return 0
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return 0
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    update(table)
                    .where(
                        table.c.id.in_(job_ids),
                        table.c.locked_by == worker_id,
                        table.c.status == "running",
                    )
                    .values(locked_at=now)
                )
                return result.rowcount or 0
        except Exception as e:
            log_error(
                f"Job queue store: heartbeat failed for worker {worker_id} ({len(job_ids)} jobs, e.g. {job_ids[0]}): {e}"
            )
            return 0

    def complete_job(self, job_id: str, worker_id: str, attempt: int, status: str, error: Optional[str] = None) -> bool:
        """Fenced terminal transition: only the claim holder of this attempt
        may complete the job. A zombie's late write is silently discarded."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return False
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    update(table)
                    .where(
                        table.c.id == job_id,
                        table.c.locked_by == worker_id,
                        table.c.attempt == attempt,
                        table.c.status == "running",
                    )
                    .values(
                        status=status,
                        error=error,
                        locked_by=None,
                        locked_at=None,
                        completed_at=now,
                        updated_at=now,
                    )
                )
                return (result.rowcount or 0) > 0
        except Exception as e:
            log_error(
                f"Job queue store: settle failed for job {job_id} (worker={worker_id}, attempt={attempt}, status={status!r}): {e}"
            )
            return False

    def retry_or_fail_job(
        self, job_id: str, worker_id: str, attempt: int, error: str, retry_delay_seconds: int = 30
    ) -> Optional[str]:
        """Fenced failure handling: requeue with backoff while the attempt
        budget lasts, else fail terminally. Returns the resulting status
        ("queued" | "failed") or None if the fence rejected the write."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return None
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                fence = (
                    select(table)
                    .where(
                        table.c.id == job_id,
                        table.c.locked_by == worker_id,
                        table.c.attempt == attempt,
                        table.c.status == "running",
                    )
                    .with_for_update()
                )
                row = sess.execute(fence).fetchone()
                if row is None:
                    return None
                job = dict(row._mapping)
                if job["attempt"] < job["max_attempts"]:
                    new_status = "queued"
                    values: Dict[str, Any] = {
                        "status": new_status,
                        "error": error,
                        "locked_by": None,
                        "locked_at": None,
                        "available_at": now + retry_delay_seconds,
                        "updated_at": now,
                    }
                else:
                    new_status = "failed"
                    values = {
                        "status": new_status,
                        "error": error,
                        "locked_by": None,
                        "locked_at": None,
                        "completed_at": now,
                        "updated_at": now,
                    }
                sess.execute(update(table).where(table.c.id == job_id).values(**values))
                return new_status
        except Exception as e:
            log_error(
                f"Job queue store: retry-or-fail failed for job {job_id} (worker={worker_id}, attempt={attempt}): {e}"
            )
            return None

    def release_job(self, job_id: str, worker_id: str, attempt: int, delay_seconds: int = 0) -> bool:
        """Put a claimed job back in the queue as if this claim had not happened.

        For a claim that could not start its run, because its agent runs one piece of work at
        a time and had another: the attempt the claim counted is given back, so waiting for
        the agent never spends the job's attempt budget."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return False
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    update(table)
                    .where(
                        table.c.id == job_id,
                        table.c.locked_by == worker_id,
                        table.c.attempt == attempt,
                        table.c.status == "running",
                    )
                    .values(
                        status="queued",
                        attempt=max(attempt - 1, 0),
                        locked_by=None,
                        locked_at=None,
                        available_at=now + delay_seconds,
                        updated_at=now,
                    )
                )
                return (result.rowcount or 0) > 0
        except Exception as e:
            log_error(f"Job queue store: release failed for job {job_id} (worker={worker_id}, attempt={attempt}): {e}")
            return False

    def settle_paused_job(self, job_id: str, status: str, error: Optional[str] = None) -> bool:
        """Terminalize a PAUSED ticket whose continue ran INLINE, outside the
        queue (see InMemoryQueueStore.settle_paused_job). Single conditional
        UPDATE on status='paused'; a queued/claimed continuation owns the
        ticket and is never clobbered."""
        if status not in ("completed", "cancelled", "failed"):
            return False
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return False
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    update(table)
                    .where(table.c.id == job_id, table.c.status == "paused")
                    .values(
                        status=status,
                        error=error,
                        locked_by=None,
                        locked_at=None,
                        completed_at=now,
                        updated_at=now,
                    )
                )
                return (result.rowcount or 0) > 0
        except Exception as e:
            log_error(f"Job queue store: paused-settle failed for job {job_id} (status={status!r}): {e}")
            return False

    def cancel_job(self, job_id: str) -> bool:
        """Tombstone cancellation: only jobs still waiting can be cancelled
        here (contract: 'this job will not execute'). Claimed jobs fall
        through to the running-run cancellation path. Paused tickets count as
        waiting - nothing is executing them, and without this a cancelled
        paused run stayed a paused ticket forever, resurrectable by a later
        continue."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return False
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    update(table)
                    .where(table.c.id == job_id, table.c.status.in_(["queued", "paused"]))
                    .values(status="cancelled", completed_at=now, updated_at=now)
                )
                return (result.rowcount or 0) > 0
        except Exception as e:
            log_error(f"Job queue store: cancel failed for job {job_id}: {e}")
            return False

    def sweep_exhausted_jobs(self, lock_grace_seconds: int = 60, limit: int = 20) -> List[Dict[str, Any]]:
        """Return stale running jobs whose attempt budget is exhausted.

        These are NOT claimable (attempt >= max_attempts): the worker persists
        a terminal error on the run row first, then calls
        settle_swept_job — ordering + idempotence instead of cross-store
        atomicity."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return []
            stale = _db_epoch() - lock_grace_seconds
            with self.Session() as sess:
                result = sess.execute(
                    select(table)
                    .where(
                        table.c.status == "running",
                        table.c.locked_at <= stale,
                        table.c.attempt >= table.c.max_attempts,
                    )
                    .order_by(table.c.locked_at.asc())
                    .limit(limit)
                )
                return [dict(row._mapping) for row in result.fetchall()]
        except Exception as e:
            log_warning(f"Job queue store: sweep scan failed (lock_grace={lock_grace_seconds}s): {e}")
            return []

    def acquire_sweep(self, job_id: str, worker_id: str, lock_grace_seconds: int = 60) -> bool:
        """Take ownership of a stale, budget-exhausted running job BEFORE any
        run-row write (conditional UPDATE = the CAS). A live heartbeat
        between the sweep's select and this acquisition wins here, with the
        run row still untouched. Refreshing locked_at doubles as the retry
        backoff for a failing terminalization."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return False
            now = _db_epoch()
            stale = now - lock_grace_seconds
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    update(table)
                    .where(
                        table.c.id == job_id,
                        table.c.status == "running",
                        table.c.locked_at <= stale,
                        table.c.attempt >= table.c.max_attempts,
                    )
                    .values(locked_by=worker_id, locked_at=now, updated_at=now)
                )
                return (result.rowcount or 0) > 0
        except Exception as e:
            log_error(f"Job queue store: sweep-lock acquisition failed for job {job_id} (worker={worker_id}): {e}")
            return False

    def settle_swept_job(self, job_id: str, worker_id: str, status: str, error: Optional[str] = None) -> bool:
        """Ownership-keyed settle for the sweeper - see the in-memory store's
        docstring: the sweep reconciles the ticket with what the run row
        says (completed/cancelled/paused/failed), never blind-fails it."""
        if status not in ("completed", "cancelled", "paused", "failed"):
            return False
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return False
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    update(table)
                    .where(
                        table.c.id == job_id,
                        table.c.status == "running",
                        table.c.locked_by == worker_id,
                    )
                    .values(
                        status=status,
                        error=error,
                        locked_by=None,
                        locked_at=None,
                        completed_at=now,
                        updated_at=now,
                    )
                )
                return (result.rowcount or 0) > 0
        except Exception as e:
            log_error(f"Job queue store: swept-job settle failed for job {job_id} (worker={worker_id}): {e}")
            return False

    def get_job(self, job_id: str, strict: bool = False) -> Optional[Dict[str, Any]]:
        """Look up a ticket - sync twin of the async adapter's get_job; see
        that docstring for the strict/lenient contract."""
        if strict:
            table = self._get_table(table_type="jobs")
            if table is None:
                raise RuntimeError(f"Job queue store: jobs table unavailable for strict lookup of {job_id}")
            with self.Session() as sess:
                row = sess.execute(select(table).where(table.c.id == job_id)).fetchone()
                return dict(row._mapping) if row is not None else None
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return None
            with self.Session() as sess:
                row = sess.execute(select(table).where(table.c.id == job_id)).fetchone()
                return dict(row._mapping) if row is not None else None
        except Exception as e:
            log_warning(f"Job queue store: get_job failed for job {job_id}: {e}")
            return None

    def session_blocker(self, job_id: str) -> Optional[str]:
        """The id of the ticket a queued serialized job waits behind, or None."""
        from agno.job_queue.session import is_serialized, live_session_jobs_query, session_blocker

        job = self.get_job(job_id)
        if job is None or job["status"] != "queued" or not is_serialized(job):
            return None
        table = self._get_table(table_type="jobs")
        if table is None:
            return None
        with self.Session() as sess:
            rows = sess.execute(live_session_jobs_query(table, job)).mappings().all()
        return session_blocker(job, [dict(row) for row in rows])

    def count_queued_jobs(self) -> int:
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return 0
            with self.Session() as sess:
                result = sess.execute(select(func.count()).select_from(table).where(table.c.status == "queued"))
                return result.scalar() or 0
        except Exception as e:
            log_warning(f"Job queue store: queued-count failed: {e}")
            return 0

    def list_jobs(
        self,
        status: Optional[Union[str, List[str]]] = None,
        limit: int = 20,
        page: int = 1,
        sort_by: Optional[str] = "created_at",
        sort_order: Optional[str] = "desc",
        *,
        session_id: Optional[Union[str, List[str]]] = None,
        user_id: Optional[str] = None,
        raise_on_error: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """List jobs, propagating read errors when raise_on_error is True."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return [], 0
            stmt = select(table)
            if status is not None:
                statuses = [status] if isinstance(status, str) else list(status)
                stmt = stmt.where(table.c.status.in_(statuses))
            if session_id is not None:
                session_ids = [session_id] if isinstance(session_id, str) else list(session_id)
                stmt = stmt.where(table.c.session_id.in_(session_ids))
            if user_id is not None:
                stmt = stmt.where(table.c.user_id == user_id)
            count_stmt = select(func.count()).select_from(stmt.alias())
            stmt = apply_sorting(stmt, table, sort_by, sort_order)
            # Deterministic tiebreaker: timestamps are epoch seconds, so ties
            # are common and would let rows move between pages otherwise
            stmt = stmt.order_by(table.c.id)
            stmt = stmt.limit(limit).offset(max(page - 1, 0) * limit)
            with self.Session() as sess:
                total_count = sess.execute(count_stmt).scalar() or 0
                result = sess.execute(stmt)
                return [dict(row._mapping) for row in result.fetchall()], total_count
        except Exception as e:
            log_warning(
                f"Job queue store: list_jobs failed (status={status!r}, session_id={session_id!r}, "
                f"user_id={user_id!r}): {e}"
            )
            if raise_on_error:
                raise
            return [], 0

    def requeue_job(self, job_id: str) -> bool:
        """Operator requeue for a terminally failed/cancelled job: grants
        exactly one more execution by raising max_attempts to attempt + 1."""
        from agno.job_queue.session import is_serialized, with_session_seq

        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return False
            now = _db_epoch()
            with self.Session() as sess, sess.begin():
                sess.connection(execution_options={"isolation_level": "READ COMMITTED"})
                row = (
                    sess.execute(
                        select(table)
                        .where(table.c.id == job_id, table.c.status.in_(["failed", "cancelled"]))
                        .with_for_update()
                    )
                    .mappings()
                    .first()
                )
                if row is None:
                    return False
                values: Dict[str, Any] = dict(
                    status="queued",
                    max_attempts=row["attempt"] + 1,
                    available_at=now,
                    locked_by=None,
                    locked_at=None,
                    completed_at=None,
                    updated_at=now,
                )
                job = dict(row)
                if is_serialized(job):
                    # A requeued ticket rejoins its session behind every live turn.
                    values["payload"] = with_session_seq(job, self._q_next_session_seq(sess, table, job))["payload"]
                sess.execute(update(table).where(table.c.id == job_id).values(**values))
                return True
        except Exception as e:
            log_error(f"Job queue store: requeue failed for job {job_id}: {e}")
            return False

    def continue_job(self, job_id: str, continue_payload: Dict[str, Any], from_failed: bool = False) -> Dict[str, Any]:
        """Continuation CAS: flip the EXISTING paused ticket back to queued,
        mirroring requeue_job's transition (row-locked read + conditional
        update in one transaction). No new rows, ever - id == run_id is
        load-bearing. Submit-time payload fields are kept; payload["continue"]
        is REPLACED WHOLESALE with this continue's inputs (never accumulated
        across pause cycles). Budget grant: max_attempts = attempt + 1 -
        exactly one more execution, regardless of the configured retry budget.

        With from_failed, a failed ticket is flipped the same way: the continue
        of a run whose worker was lost. Like a requeue, it rejoins its session
        behind every live turn.

        Returns {"outcome": "queued" | "attach" | "conflict", "job": row}:
        queued = CAS won; attach = ticket already queued/running (double-click
        idempotency - the caller attaches, this click's inputs are discarded);
        conflict = terminal ticket or no ticket (job is the row or None).

        Exceptions propagate (like enqueue_job, unlike the ops-surface
        requeue_job): this CAS is the durable acceptance of the continue, and
        a DB failure must surface as a 500, never masquerade as "conflict".
        """
        table = self._get_table(table_type="jobs")
        if table is None:
            raise RuntimeError("Job queue table not found")
        from agno.job_queue.session import is_serialized, with_session_seq

        now = _db_epoch()
        with self.Session() as sess, sess.begin():
            if from_failed:
                # Same isolation as requeue_job, which sequences a ticket the same way.
                sess.connection(execution_options={"isolation_level": "READ COMMITTED"})
            row = sess.execute(select(table).where(table.c.id == job_id).with_for_update()).fetchone()
            if row is None:
                return {"outcome": "conflict", "job": None}
            job = dict(row._mapping)
            flips_failed = from_failed and job["status"] == "failed"
            if job["status"] in ("completed", "failed", "cancelled") and not flips_failed:
                return {"outcome": "conflict", "job": job}
            if job["status"] in ("queued", "running"):
                return {"outcome": "attach", "job": job}
            payload = dict(job.get("payload") or {})
            if flips_failed and is_serialized(job):
                payload = dict(with_session_seq(job, self._q_next_session_seq(sess, table, job))["payload"])
            payload["continue"] = (
                {**continue_payload, "leg_attempt": job["attempt"] + 1} if flips_failed else dict(continue_payload)
            )
            values: Dict[str, Any] = {
                "status": "queued",
                "payload": payload,
                "max_attempts": job["attempt"] + 1,
                "available_at": now,
                "locked_by": None,
                "locked_at": None,
                "completed_at": None,
                "updated_at": now,
            }
            # RETURNING resolves the DB-clock stamps to concrete ints: the
            # timestamp values are SQL expressions (_db_epoch), and copying
            # them into the returned dict verbatim would hand callers
            # unserializable Cast objects where Redis/InMemory return ints.
            stamped = sess.execute(
                update(table)
                .where(table.c.id == job_id)
                .values(**values)
                .returning(table.c.available_at, table.c.updated_at)
            ).fetchone()
            job.update(values)
            if stamped is not None:
                job["available_at"], job["updated_at"] = stamped[0], stamped[1]
            return {"outcome": "queued", "job": job}

    def edit_job(self, job_id: str, input: Any) -> Optional[Dict[str, Any]]:
        """Replace the input of a ticket no worker has claimed (row-locked read
        + update in one transaction). Returns the updated row, or None when the
        ticket is missing or no longer editable. Exceptions propagate: a DB
        failure must never read as "not editable"."""
        from agno.db.schemas.jobs import job_is_editable

        table = self._get_table(table_type="jobs")
        if table is None:
            return None  # no table yet means no ticket
        with self.Session() as sess, sess.begin():
            row = sess.execute(select(table).where(table.c.id == job_id).with_for_update()).fetchone()
            if row is None:
                return None
            job = dict(row._mapping)
            if not job_is_editable(job):
                return None
            payload = {**(job.get("payload") or {}), "input": input}
            stamped = sess.execute(
                update(table)
                .where(table.c.id == job_id)
                .values(payload=payload, updated_at=_db_epoch())
                .returning(table.c.updated_at)
            ).fetchone()
            job["payload"] = payload
            if stamped is not None:
                job["updated_at"] = stamped[0]
            return job

    def queue_stats(self) -> Dict[str, Any]:
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return {"counts": {}, "oldest_queued_age_seconds": None}
            now = int(time.time())
            with self.Session() as sess:
                counts_result = sess.execute(select(table.c.status, func.count()).group_by(table.c.status))
                counts = {row[0]: row[1] for row in counts_result.fetchall()}
                oldest_result = sess.execute(select(func.min(table.c.created_at)).where(table.c.status == "queued"))
                oldest_created = oldest_result.scalar()
                oldest_age = (now - oldest_created) if oldest_created is not None else None
                return {"counts": counts, "oldest_queued_age_seconds": oldest_age}
        except Exception as e:
            log_warning(f"Job queue store: stats failed: {e}")
            return {"counts": {}, "oldest_queued_age_seconds": None}

    def cleanup_jobs(self, older_than_seconds: int = 86400) -> int:
        """Delete terminal jobs whose completed_at is older than the retention
        window. Returns the number of rows removed. Paused tickets are
        deliberately EXEMPT: they must outlive arbitrary human latency to stay
        continuable; cancelling the run is the remedy for abandoned ones."""
        try:
            table = self._get_table(table_type="jobs")
            if table is None:
                return 0
            cutoff = int(time.time()) - older_than_seconds
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    table.delete().where(
                        table.c.status.in_(["completed", "failed", "cancelled"]),
                        table.c.completed_at.is_not(None),
                        table.c.completed_at <= cutoff,
                    )
                )
                return result.rowcount or 0
        except Exception as e:
            log_warning(f"Job queue store: retention cleanup failed: {e}")
            return 0

    # -- Approval methods --

    def create_approval(self, approval_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            table = self._get_table(table_type="approvals", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create approvals table")
            data = {**approval_data}
            now = int(time.time())
            data.setdefault("created_at", now)
            data.setdefault("updated_at", now)
            with self.Session() as sess, sess.begin():
                sess.execute(table.insert().values(**data))
            return data
        except Exception as e:
            log_error(f"Error creating approval: {str(e)}")
            raise

    def get_approval(self, approval_id: str) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="approvals")
            if table is None:
                return None
            with self.Session() as sess:
                result = sess.execute(select(table).where(table.c.id == approval_id)).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_debug(f"Error getting approval: {e}")
            return None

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
        try:
            table = self._get_table(table_type="approvals")
            if table is None:
                return [], 0
            with self.Session() as sess:
                stmt = select(table)
                count_stmt = select(func.count()).select_from(table)
                if status is not None:
                    stmt = stmt.where(table.c.status == status)
                    count_stmt = count_stmt.where(table.c.status == status)
                if source_type is not None:
                    stmt = stmt.where(table.c.source_type == source_type)
                    count_stmt = count_stmt.where(table.c.source_type == source_type)
                if approval_type is not None:
                    stmt = stmt.where(table.c.approval_type == approval_type)
                    count_stmt = count_stmt.where(table.c.approval_type == approval_type)
                if pause_type is not None:
                    stmt = stmt.where(table.c.pause_type == pause_type)
                    count_stmt = count_stmt.where(table.c.pause_type == pause_type)
                if agent_id is not None:
                    stmt = stmt.where(table.c.agent_id == agent_id)
                    count_stmt = count_stmt.where(table.c.agent_id == agent_id)
                if team_id is not None:
                    stmt = stmt.where(table.c.team_id == team_id)
                    count_stmt = count_stmt.where(table.c.team_id == team_id)
                if workflow_id is not None:
                    stmt = stmt.where(table.c.workflow_id == workflow_id)
                    count_stmt = count_stmt.where(table.c.workflow_id == workflow_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                    count_stmt = count_stmt.where(table.c.user_id == user_id)
                if schedule_id is not None:
                    stmt = stmt.where(table.c.schedule_id == schedule_id)
                    count_stmt = count_stmt.where(table.c.schedule_id == schedule_id)
                if run_id is not None:
                    stmt = stmt.where(table.c.run_id == run_id)
                    count_stmt = count_stmt.where(table.c.run_id == run_id)
                total = sess.execute(count_stmt).scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                stmt = stmt.order_by(table.c.created_at.desc()).limit(limit).offset(offset)
                results = sess.execute(stmt).fetchall()
                return [dict(row._mapping) for row in results], total
        except Exception as e:
            # Raise rather than return an empty page: the continue-run approval gate reads
            # "no pending approval" as permission to continue, so a failed read must not
            # look like one.
            log_error(f"Error listing approvals: {e}")
            raise e

    def update_approval(
        self, approval_id: str, expected_status: Optional[str] = None, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="approvals")
            if table is None:
                return None
            kwargs["updated_at"] = int(time.time())
            with self.Session() as sess, sess.begin():
                stmt = table.update().where(table.c.id == approval_id)
                if expected_status is not None:
                    stmt = stmt.where(table.c.status == expected_status)
                result = sess.execute(stmt.values(**kwargs))
                if result.rowcount == 0:
                    return None
            return self.get_approval(approval_id)
        except Exception as e:
            log_debug(f"Error updating approval: {e}")
            return None

    def delete_approval(self, approval_id: str) -> bool:
        try:
            table = self._get_table(table_type="approvals")
            if table is None:
                return False
            with self.Session() as sess, sess.begin():
                result = sess.execute(table.delete().where(table.c.id == approval_id))
                return result.rowcount > 0
        except Exception as e:
            log_debug(f"Error deleting approval: {e}")
            return False

    def get_pending_approval_count(self, user_id: Optional[str] = None) -> int:
        try:
            table = self._get_table(table_type="approvals")
            if table is None:
                return 0
            with self.Session() as sess:
                stmt = select(func.count()).select_from(table).where(table.c.status == "pending")
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                return sess.execute(stmt).scalar() or 0
        except Exception as e:
            log_debug(f"Error counting approvals: {e}")
            return 0

    def update_approval_run_status(self, run_id: str, run_status: RunStatus) -> int:
        """Update run_status on all approvals for a given run_id.

        Args:
            run_id: The run ID to match.
            run_status: The new run status.

        Returns:
            Number of approvals updated.
        """
        try:
            table = self._get_table(table_type="approvals")
            if table is None:
                return 0
            with self.Session() as sess, sess.begin():
                stmt = (
                    table.update()
                    .where(table.c.run_id == run_id)
                    .values(run_status=run_status.value, updated_at=int(time.time()))
                )
                result = sess.execute(stmt)
                return result.rowcount
        except Exception as e:
            log_debug(f"Error updating approval run_status: {e}")
            return 0

    # --- Built-in MCP OAuth server store ---
    # Thin delegations to agno.db.sql.mcp_oauth (shared with SqliteDb); each fetches the
    # table via the normal schema-aware _get_table path, so the store is created on first
    # use like every other agno table.

    def get_mcp_oauth_client(self, client_id: str) -> Optional[str]:
        table = self._get_table(table_type=MCP_OAUTH_CLIENTS, create_table_if_not_found=True)
        return mcp_oauth_sql.get_client(self.db_engine, table, client_id)

    def create_mcp_oauth_client(
        self, *, client_id: str, client_metadata: str, now: int, unconsumed_ttl: int, max_clients: int
    ) -> bool:
        table = self._get_table(table_type=MCP_OAUTH_CLIENTS, create_table_if_not_found=True)
        return mcp_oauth_sql.create_client(
            self.db_engine,
            table,
            client_id=client_id,
            client_metadata=client_metadata,
            now=now,
            unconsumed_ttl=unconsumed_ttl,
            max_clients=max_clients,
        )

    def mark_mcp_oauth_client_consumed(self, client_id: str, now: int) -> None:
        table = self._get_table(table_type=MCP_OAUTH_CLIENTS, create_table_if_not_found=True)
        mcp_oauth_sql.mark_client_consumed(self.db_engine, table, client_id, now)

    def store_mcp_oauth_transaction(
        self, *, txn_id: str, client_id: str, params: str, expires_at: int, now: int, max_pending: int
    ) -> None:
        table = self._get_table(table_type=MCP_OAUTH_TRANSACTIONS, create_table_if_not_found=True)
        mcp_oauth_sql.store_transaction(
            self.db_engine,
            table,
            txn_id=txn_id,
            client_id=client_id,
            params=params,
            expires_at=expires_at,
            now=now,
            max_pending=max_pending,
        )

    def get_mcp_oauth_transaction(self, txn_id: str) -> Optional[tuple]:
        table = self._get_table(table_type=MCP_OAUTH_TRANSACTIONS, create_table_if_not_found=True)
        return mcp_oauth_sql.get_transaction(self.db_engine, table, txn_id)

    def consume_mcp_oauth_transaction(self, txn_id: str, now: int) -> Optional[tuple]:
        table = self._get_table(table_type=MCP_OAUTH_TRANSACTIONS, create_table_if_not_found=True)
        return mcp_oauth_sql.consume_transaction(self.db_engine, table, txn_id, now)

    def store_mcp_oauth_code(self, *, code_hash: str, payload: str, expires_at: int, now: int) -> None:
        table = self._get_table(table_type=MCP_OAUTH_CODES, create_table_if_not_found=True)
        mcp_oauth_sql.store_code(
            self.db_engine, table, code_hash=code_hash, payload=payload, expires_at=expires_at, now=now
        )

    def get_mcp_oauth_code(self, code_hash: str) -> Optional[tuple]:
        table = self._get_table(table_type=MCP_OAUTH_CODES, create_table_if_not_found=True)
        return mcp_oauth_sql.get_code(self.db_engine, table, code_hash)

    def delete_mcp_oauth_code(self, code_hash: str) -> bool:
        table = self._get_table(table_type=MCP_OAUTH_CODES, create_table_if_not_found=True)
        return mcp_oauth_sql.delete_code(self.db_engine, table, code_hash)

    def store_mcp_oauth_refresh(
        self, *, token_hash: str, client_id: str, scopes: str, expires_at: int, now: int, family_id: str
    ) -> None:
        table = self._get_table(table_type=MCP_OAUTH_REFRESH_TOKENS, create_table_if_not_found=True)
        mcp_oauth_sql.store_refresh(
            self.db_engine,
            table,
            token_hash=token_hash,
            client_id=client_id,
            scopes=scopes,
            expires_at=expires_at,
            now=now,
            family_id=family_id,
        )

    def get_mcp_oauth_refresh(self, token_hash: str) -> Optional[tuple]:
        table = self._get_table(table_type=MCP_OAUTH_REFRESH_TOKENS, create_table_if_not_found=True)
        return mcp_oauth_sql.get_refresh(self.db_engine, table, token_hash)

    def delete_mcp_oauth_refresh(self, token_hash: str) -> bool:
        table = self._get_table(table_type=MCP_OAUTH_REFRESH_TOKENS, create_table_if_not_found=True)
        return mcp_oauth_sql.delete_refresh(self.db_engine, table, token_hash)

    def delete_mcp_oauth_refresh_family(self, family_id: str) -> int:
        table = self._get_table(table_type=MCP_OAUTH_REFRESH_TOKENS, create_table_if_not_found=True)
        return mcp_oauth_sql.delete_refresh_family(self.db_engine, table, family_id)

    def get_mcp_oauth_keys(self) -> List[tuple]:
        table = self._get_table(table_type=MCP_OAUTH_KEYS, create_table_if_not_found=True)
        return mcp_oauth_sql.get_keys(self.db_engine, table)

    def insert_mcp_oauth_key(self, *, kid: str, secret: str, created_at: int) -> bool:
        table = self._get_table(table_type=MCP_OAUTH_KEYS, create_table_if_not_found=True)
        return mcp_oauth_sql.insert_key(self.db_engine, table, kid=kid, secret=secret, created_at=created_at)

    # --- Auth Tokens ---

    def get_auth_token(self, provider: str, user_id: Optional[str], service: str) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="auth_tokens")
            if table is None:
                return None
            # Use empty string for NULL user_id to satisfy unique constraint on (provider, user_id, service)
            effective_user_id = user_id if user_id is not None else ""
            with self.Session() as sess:
                result = sess.execute(
                    select(table).where(
                        table.c.provider == provider,
                        table.c.user_id == effective_user_id,
                        table.c.service == service,
                    )
                ).fetchone()
                if not result:
                    return None
                return dict(result._mapping)
        except Exception as e:
            log_debug(f"Error getting auth token: {e}")
            return None

    def upsert_auth_token(self, token: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="auth_tokens", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create auth_tokens table")
            data = {**token}
            data["id"] = str(uuid4())
            # Use empty string for NULL user_id to satisfy NOT NULL + unique constraint
            data["user_id"] = data.get("user_id") or ""
            now = int(time.time())
            data.setdefault("created_at", now)
            data["updated_at"] = now
            with self.Session() as sess, sess.begin():
                stmt = postgresql.insert(table).values(**data)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["provider", "user_id", "service"],
                    set_={
                        "token_data": stmt.excluded.token_data,
                        "granted_scopes": stmt.excluded.granted_scopes,
                        "updated_at": stmt.excluded.updated_at,
                    },
                )
                sess.execute(stmt)
            return data
        except Exception as e:
            log_debug(f"Error upserting auth token: {e}")
            return None

    def delete_auth_token(self, provider: str, user_id: Optional[str], service: str) -> bool:
        try:
            table = self._get_table(table_type="auth_tokens")
            if table is None:
                return False
            effective_user_id = user_id if user_id is not None else ""
            with self.Session() as sess, sess.begin():
                result = sess.execute(
                    table.delete().where(
                        table.c.provider == provider,
                        table.c.user_id == effective_user_id,
                        table.c.service == service,
                    )
                )
                return result.rowcount > 0
        except Exception as e:
            log_debug(f"Error deleting auth token: {e}")
            return False

    # -- Service Accounts methods --

    def create_service_account(self, account_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            table = self._get_table(table_type="service_accounts", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create service accounts table")
            with self.Session() as sess, sess.begin():
                sess.execute(table.insert().values(**account_data))
            return account_data
        except Exception as e:
            log_error(f"Error creating service account: {str(e)}")
            raise

    def get_service_account(self, service_account_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="service_accounts")
            if table is None:
                return None
            with self.Session() as sess:
                stmt = select(table).where(table.c.id == service_account_id)
                if user_id is not None:
                    stmt = stmt.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))
                result = sess.execute(stmt).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_debug(f"Error getting service account: {e}")
            return None

    def get_service_account_by_token_hash(self, token_hash: str) -> Optional[Dict[str, Any]]:
        """Get a service account by token hash.

        Re-raises on database errors (instead of returning None) so callers can
        distinguish an unknown token from an unavailable database.
        """
        table = self._get_table(table_type="service_accounts")
        if table is None:
            # _get_table swallows connectivity errors and returns None, which is
            # indistinguishable from "table not created yet". Probe the connection so
            # a real outage propagates (fail closed) instead of reading as an unknown
            # token; a genuinely absent table returns None.
            with self.Session() as sess:
                sess.execute(text("SELECT 1"))
            return None
        try:
            with self.Session() as sess:
                result = sess.execute(select(table).where(table.c.token_hash == token_hash)).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_error(f"Error getting service account by token hash: {e}")
            raise

    def get_service_account_by_name(self, name: str, include_revoked: bool = False) -> Optional[Dict[str, Any]]:
        try:
            table = self._get_table(table_type="service_accounts")
            if table is None:
                return None
            with self.Session() as sess:
                stmt = select(table).where(table.c.name == name)
                if not include_revoked:
                    stmt = stmt.where(table.c.revoked_at.is_(None))
                stmt = stmt.order_by(table.c.created_at.desc())
                result = sess.execute(stmt).fetchone()
                return dict(result._mapping) if result else None
        except Exception as e:
            log_debug(f"Error getting service account by name: {e}")
            return None

    def get_service_accounts(
        self,
        include_revoked: bool = True,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        try:
            table = self._get_table(table_type="service_accounts")
            if table is None:
                return [], 0
            with self.Session() as sess:
                # Build base query with filters
                base_query = select(table)
                if not include_revoked:
                    from agno.db.sql.service_accounts import _not_revoked_or_retired

                    base_query = base_query.where(_not_revoked_or_retired(table))
                if user_id is not None:
                    base_query = base_query.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))

                # Get total count
                count_stmt = select(func.count()).select_from(base_query.alias())
                total_count = sess.execute(count_stmt).scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                # Validate sorting parameters
                sort_col = table.c[resolve_service_account_sort_column(sort_by)]
                order_by = sort_col.asc() if sort_order == "asc" else sort_col.desc()

                # Get paginated results
                stmt = base_query.order_by(order_by).limit(limit).offset(offset)
                results = sess.execute(stmt).fetchall()
                return [dict(row._mapping) for row in results], total_count
        except Exception as e:
            log_debug(f"Error listing service accounts: {e}")
            return [], 0

    def _finish_scheduler_account_setup(self, account_id: str) -> None:
        from agno.db.sql.service_accounts import finish_scheduler_setup

        table = self._get_table(table_type="service_accounts")
        if table is None:
            raise RuntimeError("Service account table is unavailable")
        with self.Session() as sess, sess.begin():
            sess.execute(finish_scheduler_setup(table, account_id))

    def update_service_account(
        self, service_account_id: str, return_record: bool = True, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        validate_service_account_update(kwargs)
        try:
            table = self._get_table(table_type="service_accounts")
            if table is None:
                return None
            with self.Session() as sess, sess.begin():
                sess.execute(table.update().where(table.c.id == service_account_id).values(**kwargs))
            if not return_record:
                return None
            return self.get_service_account(service_account_id)
        except Exception as e:
            log_debug(f"Error updating service account: {e}")
            return None

    def delete_service_account(self, service_account_id: str) -> bool:
        try:
            table = self._get_table(table_type="service_accounts")
            if table is None:
                return False
            with self.Session() as sess, sess.begin():
                result = sess.execute(table.delete().where(table.c.id == service_account_id))
                return result.rowcount > 0
        except Exception as e:
            log_debug(f"Error deleting service account: {e}")
            return False

    # --- Authorization ---
    # Thin delegations to agno.db.sql.authz (shared with the other SQLAlchemy backend);
    # each fetches its table via the normal schema-aware _get_table path, so authorization
    # tables are created on first use like every other agno table -- honouring this
    # backend's configured schema and any table-name override.

    def get_authz_policies(self, roles: List[str]) -> List[Tuple[str, str, str, str]]:
        table = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        return authz_sql.get_policies(self.db_engine, table, roles)

    def get_authz_policies_for_resources(self, resources: List[str]) -> List[Tuple[str, str, str, str]]:
        table = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        return authz_sql.get_policies_for_resources(self.db_engine, table, resources)

    def get_authz_role_policies(self, role: str) -> List[Tuple[str, str, str]]:
        table = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        return authz_sql.get_role_policies(self.db_engine, table, role)

    def set_authz_role_policies(self, role: str, rows: List[Tuple[str, str, str]]) -> None:
        table = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        authz_sql.set_role_policies(self.db_engine, table, role, rows)

    def upsert_authz_policy(self, *, role: str, resource: str, action: str, effect: str) -> None:
        table = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        authz_sql.upsert_policy(self.db_engine, table, role=role, resource=resource, action=action, effect=effect)

    def delete_authz_policy(self, *, role: str, resource: Optional[str] = None, action: Optional[str] = None) -> None:
        table = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        authz_sql.delete_policy(self.db_engine, table, role=role, resource=resource, action=action)

    def get_authz_direct_roles(self, subject: str) -> List[str]:
        table = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return authz_sql.get_direct_roles(self.db_engine, table, subject)

    def get_authz_direct_roles_many(self, subjects: List[str]) -> Dict[str, List[str]]:
        table = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return authz_sql.get_direct_roles_many(self.db_engine, table, subjects)

    def list_authz_role_subjects(self, role: str) -> List[str]:
        table = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return authz_sql.get_role_subjects(self.db_engine, table, role)

    def authz_name_is_role(self, name: str) -> bool:
        policy = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        grouping = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return authz_sql.name_is_role(self.db_engine, policy, grouping, name)

    def assign_authz_role(self, subject: str, role: str) -> None:
        table = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        authz_sql.assign_role(self.db_engine, table, subject, role)

    def unassign_authz_role(self, subject: str, role: str) -> None:
        table = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        authz_sql.unassign_role(self.db_engine, table, subject, role)

    def replace_authz_subject_roles(self, subject: str, role: str) -> None:
        table = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        authz_sql.replace_subject_roles(self.db_engine, table, subject, role)

    def list_authz_roles(self) -> List[str]:
        policy = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        grouping = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return authz_sql.list_roles(self.db_engine, policy, grouping)

    def delete_authz_role(self, role: str) -> None:
        policy = self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        grouping = self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        meta = self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        authz_sql.delete_role(self.db_engine, policy, grouping, meta, role)

    def get_authz_role_meta(self, slug: str) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        return authz_sql.get_role_meta(self.db_engine, table, slug)

    def list_authz_role_meta(self) -> List[Dict[str, Any]]:
        table = self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        return authz_sql.list_role_meta(self.db_engine, table)

    def upsert_authz_role_meta(self, slug: str, values: Dict[str, Any]) -> None:
        table = self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        authz_sql.upsert_role_meta(self.db_engine, table, slug, values)

    def delete_authz_role_meta(self, slug: str) -> None:
        table = self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        authz_sql.delete_role_meta(self.db_engine, table, slug)

    def get_authz_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return authz_sql.get_user(self.db_engine, table, user_id)

    def list_authz_users(
        self,
        limit: int = 1000,
        offset: int = 0,
        include_disabled: bool = True,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        order: str = "desc",
    ) -> List[Dict[str, Any]]:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return authz_sql.list_users(self.db_engine, table, limit, offset, include_disabled, search, sort_by, order)

    def count_authz_users(self, include_disabled: bool = True, search: Optional[str] = None) -> int:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return authz_sql.count_users(self.db_engine, table, include_disabled, search)

    def count_authz_users_by_status(self) -> Dict[str, int]:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return authz_sql.count_users_by_status(self.db_engine, table)

    def list_authz_user_ids(self, include_disabled: bool = True) -> List[str]:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return authz_sql.list_user_ids(self.db_engine, table, include_disabled)

    def count_authz_users_by_day(
        self, starting_at: Optional[int] = None, ending_before: Optional[int] = None
    ) -> List[Dict[str, int]]:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return authz_sql.count_users_by_day(self.db_engine, table, starting_at, ending_before)

    def upsert_authz_user(self, user_id: str, values: Dict[str, Any]) -> None:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        authz_sql.upsert_user(self.db_engine, table, user_id, values)

    def set_authz_user_disabled(self, user_id: str, disabled: bool) -> None:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        authz_sql.set_user_disabled(self.db_engine, table, user_id, disabled)

    def delete_authz_user(self, user_id: str) -> None:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        authz_sql.delete_user(self.db_engine, table, user_id)

    def is_authz_user_disabled(self, user_id: str) -> bool:
        table = self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return authz_sql.is_user_disabled(self.db_engine, table, user_id)

    def record_authz_audit_event(self, values: Dict[str, Any]) -> None:
        table = self._get_table(table_type=AUTHZ_AUDIT, create_table_if_not_found=True)
        authz_sql.record_event(self.db_engine, table, values)

    def record_authz_decision(self, values: Dict[str, Any]) -> None:
        table = self._get_table(table_type=AUTHZ_DECISIONS, create_table_if_not_found=True)
        authz_sql.record_event(self.db_engine, table, values)

    def read_authz_audit_events(
        self,
        limit: int = 100,
        offset: int = 0,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        order: str = "desc",
        decisions: bool = False,
    ) -> List[Dict[str, Any]]:
        table_type = AUTHZ_DECISIONS if decisions else AUTHZ_AUDIT
        columns = ["actor", "action", "target"]
        table = self._get_table(table_type=table_type, create_table_if_not_found=True)
        return authz_sql.read_events(
            self.db_engine, table, limit, offset, search, sort_by, order, search_columns=columns
        )

    def count_authz_audit_events(self, search: Optional[str] = None, decisions: bool = False) -> int:
        table_type = AUTHZ_DECISIONS if decisions else AUTHZ_AUDIT
        columns = ["actor", "action", "target"]
        table = self._get_table(table_type=table_type, create_table_if_not_found=True)
        return authz_sql.count_events(self.db_engine, table, search, search_columns=columns)

    # --- External agent transcripts ---

    def append_transcript_entries(
        self,
        framework: str,
        project_key: str,
        session_id: str,
        entries: List[Dict[str, Any]],
        agno_session_id: str,
        subpath: Optional[str] = None,
    ) -> None:
        if not entries:
            return
        from sqlalchemy.dialects.postgresql import insert as transcript_insert

        from agno.db.transcripts import transcript_lock_id, transcript_rows

        table = self._get_table("transcripts", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Could not create transcript table")
        stmt = transcript_insert(table).on_conflict_do_nothing(
            index_elements=["framework", "project_key", "session_id", "subpath", "entry_uuid"]
        )
        with self.Session() as sess, sess.begin():
            sess.execute(
                select(func.pg_advisory_xact_lock(transcript_lock_id(framework, project_key, session_id, subpath)))
            )
            previous = sess.execute(
                select(func.max(table.c.position)).where(
                    table.c.framework == framework,
                    table.c.project_key == project_key,
                    table.c.session_id == session_id,
                    table.c.subpath == (subpath or ""),
                )
            )
            rows = transcript_rows(
                framework, project_key, session_id, subpath, agno_session_id, entries, previous.scalar() or 0
            )
            sess.execute(stmt, rows)

    def get_transcript_entries(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        import json

        table = self._get_table("transcripts")
        if table is None:
            return []
        stmt = (
            select(table.c.entry)
            .where(
                table.c.framework == framework,
                table.c.project_key == project_key,
                table.c.session_id == session_id,
                table.c.subpath == (subpath or ""),
            )
            .order_by(table.c.position)
        )
        with self.Session() as sess:
            result = sess.execute(stmt)
            return [json.loads(row[0]) for row in result.fetchall()]

    def list_transcript_sessions(self, framework: str, project_key: str) -> List[Dict[str, Any]]:
        table = self._get_table("transcripts")
        if table is None:
            return []
        stmt = (
            select(table.c.session_id, func.max(table.c.created_at).label("mtime"))
            .where(table.c.framework == framework, table.c.project_key == project_key, table.c.subpath == "")
            .group_by(table.c.session_id)
        )
        with self.Session() as sess:
            result = sess.execute(stmt)
            return [dict(row._mapping) for row in result.fetchall()]

    def list_transcript_subpaths(self, framework: str, project_key: str, session_id: str) -> List[str]:
        table = self._get_table("transcripts")
        if table is None:
            return []
        stmt = (
            select(table.c.subpath)
            .where(
                table.c.framework == framework,
                table.c.project_key == project_key,
                table.c.session_id == session_id,
                table.c.subpath != "",
            )
            .distinct()
            .order_by(table.c.subpath)
        )
        with self.Session() as sess:
            result = sess.execute(stmt)
            return [row[0] for row in result.fetchall()]

    def delete_transcript(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> None:
        table = self._get_table("transcripts")
        if table is None:
            return
        stmt = table.delete().where(
            table.c.framework == framework, table.c.project_key == project_key, table.c.session_id == session_id
        )
        if subpath is not None:
            stmt = stmt.where(table.c.subpath == subpath)
        with self.Session() as sess, sess.begin():
            sess.execute(stmt)

    # --- Findings ---

    def create_finding(self, data: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], bool]:
        from agno.db.sql.findings import insert_finding

        table = self._get_table_on_first_use("findings", self.findings_table_name)
        sources = self._get_table("sources") if data.get("evidence") else None
        goals = self._get_table("goals")
        if table is None:
            raise ValueError("Findings table unavailable")
        with self.Session() as sess, sess.begin():
            return insert_finding(sess, goals, table, sources, data)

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
        from agno.db.sql.findings import list_findings

        table = self._get_table("findings")
        goals = self._get_table("goals")
        if table is None:
            return [], 0
        with self.Session() as sess:
            return list_findings(
                sess, goals, table, goal_id, acknowledged, pending_only, limit, page, company_only, routine_id
            )

    def get_finding(self, finding_id: str) -> Optional[Dict[str, Any]]:
        from agno.db.sql.findings import read_finding

        table = self._get_table("findings")
        goals = self._get_table("goals")
        if table is None:
            return None
        with self.Session() as sess:
            return read_finding(sess, goals, table, finding_id)

    def acknowledge_finding(self, finding_id: str, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
        from agno.db.sql.findings import acknowledge_finding

        table = self._get_table("findings")
        goals = self._get_table("goals")
        if table is None:
            return None
        with self.Session() as sess, sess.begin():
            return acknowledge_finding(sess, goals, table, finding_id, user_id)

    def acknowledge_goal_findings(
        self, goal_id: Optional[str], user_id: Optional[str], *, finding_id: Optional[str] = None
    ) -> int:
        from agno.db.sql.findings import acknowledge_goal_findings

        table = self._get_table("findings")
        goals = self._get_table("goals")
        if table is None:
            return 0
        with self.Session() as sess, sess.begin():
            return acknowledge_goal_findings(sess, goals, table, goal_id, user_id, finding_id)

    def record_finding_delivery(self, finding_id: str, delivery: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        from agno.db.sql.findings import record_finding_delivery

        table = self._get_table("findings")
        goals = self._get_table("goals")
        if table is None:
            return None
        with self.Session() as sess, sess.begin():
            return record_finding_delivery(sess, goals, table, finding_id, delivery)

    # --- Sources ---

    def create_source(self, source_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        from agno.db.sql.company import create_company_source

        table = self._get_table(table_type="sources", create_table_if_not_found=True)
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        if table is None or goals is None:
            raise RuntimeError("Failed to get or create Company tables")
        with self.Session() as sess, sess.begin():
            return create_company_source(sess, goals, table, source_data, reuse)

    def get_source(
        self, source_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="sources")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == source_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            result = sess.execute(stmt).fetchone()
            return source_record(result._mapping) if result else None

    def get_sources(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        if limit < 1 or page < 1:
            raise ValueError("limit and page must be positive")
        table = self._get_table(table_type="sources")
        if table is None:
            return [], 0
        from agno.db.sql.company import active_parents

        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        stmt = active_parents(select(table), table, goals)
        if goal_id is not None:
            stmt = stmt.where(table.c.goal_id == goal_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            total = sess.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
            stmt = stmt.order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit).offset((page - 1) * limit)
            rows = sess.execute(stmt).fetchall()
            return [source_record(row._mapping) for row in rows], total

    def record_source_read(self, source: Dict[str, Any], read_at: int) -> None:
        from agno.db.sql.company import record_source_read

        goals = self._get_table(table_type="goals")
        table = self._get_table(table_type="sources")
        if table is None or goals is None:
            return
        with self.Session() as sess, sess.begin():
            record_source_read(sess, goals, table, source, read_at)

    def edit_source(
        self, original: Dict[str, Any], reference: str, config: Optional[Dict[str, Any]], *, binding: bool = False
    ) -> Dict[str, Any]:
        """Edit a Source only while its original configuration still holds."""
        from agno.db.sql.company import edit_company_source

        goals = self._get_table(table_type="goals")
        table = self._get_table(table_type="sources")
        if table is None or goals is None:
            raise LookupError("Source not found")
        with self.Session() as sess, sess.begin():
            return edit_company_source(sess, goals, table, original, reference, config, binding)

    def update_source(self, source_id: str, user_id: Optional[str] = None, **fields: Any) -> Optional[Dict[str, Any]]:
        from agno.db.schemas.sources import source_update_fields

        table = self._get_table(table_type="sources")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == source_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        with self.Session() as sess, sess.begin():
            condition = stmt.whereclause
            assert condition is not None
            existing = (sess.execute(select(table).where(condition).with_for_update())).mappings().first()
            if existing is None:
                return None
            fields = source_update_fields(existing, fields)
            result = sess.execute(stmt.values(**fields, updated_at=int(time.time())).returning(table)).fetchone()
            return source_record(result._mapping) if result else None

    def delete_source(self, source_id: str, user_id: Optional[str] = None) -> bool:
        table = self._get_table(table_type="sources")
        if table is None:
            return False
        stmt = table.update().where(table.c.id == source_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        now = int(time.time())
        with self.Session() as sess, sess.begin():
            result = sess.execute(stmt.values(deleted_at=now, updated_at=now).returning(table.c.id)).fetchone()
            return result is not None

    def restore_source(self, source_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="sources")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == source_id, table.c.deleted_at.is_not(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        with self.Session() as sess, sess.begin():
            result = sess.execute(stmt.values(deleted_at=None, updated_at=int(time.time())).returning(table)).fetchone()
            return source_record(result._mapping) if result else None

    # --- Company details ---

    def get_company(self) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="company")
        if table is None:
            return None
        with self.Session() as sess:
            row = sess.execute(select(table).where(table.c.id == "company")).first()
            return dict(row._mapping) if row is not None else None

    def initialize_company(
        self, name: str = "Company", description: Optional[str] = None, *, update_existing: bool = True
    ) -> Dict[str, Any]:
        from agno.db.sql.company import initialize_company_details

        table = self._get_table(table_type="company", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Company details table is unavailable after provisioning")
        with self.Session() as sess, sess.begin():
            return initialize_company_details(sess, table, name, description, update_existing=update_existing)

    def update_company(self, expected_updated_at: int, **fields: Any) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import update_company_details

        table = self._get_table(table_type="company")
        if table is None:
            return None
        with self.Session() as sess, sess.begin():
            return update_company_details(sess, table, expected_updated_at, fields)

    # --- Goals ---

    def sync_goal_declaration(
        self,
        seed: Dict[str, Any],
        declared_fields: set[str],
        sources: Optional[Dict[str, Any]] = None,
        *,
        routine_names: Optional[List[str]] = None,
    ) -> Tuple[Dict[str, Any], List[str], List[str]]:
        from agno.db.sql.declarations import sync_goal_declaration

        goals = self._get_table_on_first_use("goals", self.goals_table_name)
        declarations = self._get_table_on_first_use("goal_declarations", self.goal_declarations_table_name)
        table = self._get_table_on_first_use("sources", self.sources_table_name) if sources else None
        with self.Session() as sess, sess.begin():
            return sync_goal_declaration(
                sess, goals, declarations, seed, declared_fields, table, sources, routine_names
            )

    def sync_routine_declarations(self, goal_id: str, routines: Dict[str, Any]) -> List[str]:
        from agno.db.sql.declarations import sync_routine_declarations

        table = self._get_table_on_first_use("schedules", self.schedules_table_name) if routines else None
        runs = self._get_table_on_first_use("schedule_runs", self.schedule_runs_table_name) if routines else None
        declarations = (
            self._get_table_on_first_use("goal_declarations", self.goal_declarations_table_name)
            if routines
            else self._get_table(table_type="goal_declarations")
        )
        if declarations is None:
            return []
        with self.Session() as sess, sess.begin():
            return sync_routine_declarations(sess, table, runs, declarations, goal_id, routines)

    def create_goal(self, goal_data: Dict[str, Any]) -> Dict[str, Any]:
        from agno.db.schemas.goals import goal_metadata

        goal_data = {**goal_data, "metadata": goal_metadata(goal_data.get("metadata"))}
        table = self._get_table(table_type="goals", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Failed to get or create goals table")
        with self.Session() as sess, sess.begin():
            result = sess.execute(table.insert().values(**goal_data).returning(table)).one()
            return dict(result._mapping)

    def get_goal(
        self, goal_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="goals")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == goal_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            result = sess.execute(stmt).fetchone()
            return dict(result._mapping) if result else None

    def get_goals(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        from agno.db.schemas.goals import company_sort

        sort_by, sort_order = company_sort(sort_by, sort_order)
        if limit < 1 or page < 1:
            raise ValueError("limit and page must be positive")
        table = self._get_table(table_type="goals")
        if table is None:
            return [], 0
        stmt = select(table)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            total = sess.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
            column = (
                func.coalesce(table.c.updated_at, table.c.created_at) if sort_by == "updated_at" else table.c.created_at
            )
            order = column.asc() if sort_order == "asc" else column.desc()
            tie = table.c.id.asc() if sort_order == "asc" else table.c.id.desc()
            stmt = stmt.order_by(order, tie).limit(limit).offset((page - 1) * limit)
            rows = sess.execute(stmt).fetchall()
            return [dict(row._mapping) for row in rows], total

    def update_goal(
        self,
        goal_id: str,
        user_id: Optional[str] = None,
        expected_objective: Optional[str] = _UNSET_OBJECTIVE,
        **fields: Any,
    ) -> Optional[Dict[str, Any]]:
        from agno.db.schemas.goals import goal_metadata, validate_goal_fields
        from agno.db.sql.company import update_goal_row

        validate_goal_fields(fields)
        if "metadata" in fields:
            fields["metadata"] = goal_metadata(fields["metadata"])
        table = self._get_table(table_type="goals")
        if table is None:
            return None
        with self.Session() as sess, sess.begin():
            return update_goal_row(sess, table, goal_id, user_id, fields, expected_objective)

    def get_goal_counts(self, goal_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        from agno.db.sql.company import goal_counts

        if not goal_ids:
            return {}
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = self._get_table(table_type="tasks", create_table_if_not_found=True)
        # Counting never creates these tables: with none there are no Sources or Findings.
        sources = self._table_if_created("sources")
        findings = self._table_if_created("findings")
        with self.Session() as sess:
            return goal_counts(sess, goals, projects, tasks, sources, findings, goal_ids)

    def delete_goal(self, goal_id: str, user_id: Optional[str] = None, *, schedule_db: Any = None) -> bool:
        from agno.db.sql.company import archive_goal
        from agno.db.sql.goal_routines import archive_external_goal_schedules, shares_goal_transaction

        table = self._get_table(table_type="goals")
        if table is None:
            return False
        goals = table
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = self._get_table(table_type="tasks", create_table_if_not_found=True)
        scheduler = self if schedule_db is None else schedule_db
        local = shares_goal_transaction(self, scheduler)
        with self.Session() as sess, sess.begin():
            archived = archive_goal(sess, goals, projects, tasks, goal_id, user_id, scheduler if local else None)
            if archived and not local:
                from agno.agents.base import run_coroutine_sync

                run_coroutine_sync(archive_external_goal_schedules(scheduler, goal_id))
            return archived

    def restore_goal(self, goal_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import restore_goal

        table = self._get_table(table_type="goals")
        if table is None:
            return None
        goals = table
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = self._get_table(table_type="tasks", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            return restore_goal(sess, goals, projects, tasks, goal_id, user_id)

    # --- Projects ---

    def create_project(self, project_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        from agno.db.sql.company import lock_parent

        table = self._get_table(table_type="projects", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Failed to get or create projects table")
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            lock_parent(sess, goals, table, project_data["goal_id"])
            if reuse:
                existing = sess.execute(select(table).where(table.c.id == project_data["id"])).first()
                if existing is not None:
                    if existing._mapping["goal_id"] != project_data["goal_id"]:
                        raise ValueError("Project identity belongs to another Goal")
                    return dict(existing._mapping)
            result = sess.execute(table.insert().values(**project_data).returning(table)).one()
            return dict(result._mapping)

    def get_project(
        self, project_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="projects")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == project_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            result = sess.execute(stmt).fetchone()
            return dict(result._mapping) if result else None

    def get_attention_candidates(
        self, *, projects: bool, tasks: bool, goal_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Read pending Company records and their parent status without initializing Company tables."""
        from agno.db.sql.company import attention_candidates

        project_table = self._get_table(table_type="projects")
        task_table = self._get_table(table_type="tasks") if tasks else None
        goals = self._get_table(table_type="goals")
        with self.Session() as sess:
            return attention_candidates(sess, project_table, task_table, goals, projects, goal_id)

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
        from agno.db.schemas.goals import company_sort
        from agno.db.sql.company import active_parents

        sort_by, sort_order = company_sort(sort_by, sort_order)
        if limit < 1 or page < 1:
            raise ValueError("limit and page must be positive")
        table = self._get_table(table_type="projects")
        if table is None:
            return [], 0
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        stmt = active_parents(select(table), table, goals)
        if goal_id is not None:
            stmt = stmt.where(table.c.goal_id == goal_id)
        if has_goal is not None:
            stmt = stmt.where(table.c.goal_id.is_not(None) if has_goal else table.c.goal_id.is_(None))
        if status is not None:
            stmt = stmt.where(table.c.status == status)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            total = sess.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
            column = (
                func.coalesce(table.c.updated_at, table.c.created_at) if sort_by == "updated_at" else table.c.created_at
            )
            order = column.asc() if sort_order == "asc" else column.desc()
            tie = table.c.id.asc() if sort_order == "asc" else table.c.id.desc()
            stmt = stmt.order_by(order, tie).limit(limit).offset((page - 1) * limit)
            rows = sess.execute(stmt).fetchall()
            return [dict(row._mapping) for row in rows], total

    def update_project(
        self, project_id: str, user_id: Optional[str] = None, expected_status: Optional[str] = None, **fields: Any
    ) -> Optional[Dict[str, Any]]:
        from agno.db.schemas.projects import validate_project_fields
        from agno.db.sql.company import lock_child

        validate_project_fields(fields)
        table = self._get_table(table_type="projects")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == project_id, table.c.deleted_at.is_(None))
        if expected_status is not None:
            stmt = stmt.where(table.c.status == expected_status)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            lock_child(sess, goals, projects, table, project_id)
            result = sess.execute(stmt.values(**fields, updated_at=int(time.time())).returning(table)).fetchone()
            return dict(result._mapping) if result else None

    def get_project_counts(self, project_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        from agno.db.sql.company import project_counts

        if not project_ids:
            return {}
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = self._get_table(table_type="tasks", create_table_if_not_found=True)
        with self.Session() as sess:
            return project_counts(sess, goals, projects, tasks, project_ids)

    def delete_project(
        self, project_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None
    ) -> bool:
        from agno.db.sql.company import archive_project

        table = self._get_table(table_type="projects")
        if table is None:
            return False
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = table
        tasks = self._get_table(table_type="tasks", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            return archive_project(sess, goals, projects, tasks, project_id, user_id, updated_before)

    def restore_project(self, project_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import restore_project

        table = self._get_table(table_type="projects")
        if table is None:
            return None
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = table
        tasks = self._get_table(table_type="tasks", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            return restore_project(sess, goals, projects, tasks, project_id, user_id)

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
        """Apply a lifecycle transition only if the observed state still matches."""
        from agno.db.schemas.projects import project_transition_fields
        from agno.db.schemas.tasks import _acceptance_count
        from agno.db.sql.company import lock_child, open_project_tasks

        table = self._get_table(table_type="projects")
        if table is None:
            return None
        tasks_table = self._get_table(table_type="tasks") if target == "done" else None
        tasks = self._get_table(table_type="tasks") if auto_accept else None
        stmt = select(table).where(table.c.id == project_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            lock_child(sess, goals, projects, table, project_id)
            if auto_accept is not None:
                if (
                    target not in {"active", "done"}
                    or expected_updated_at is _UNSET_UPDATED_AT
                    or goals is None
                    or tasks is None
                ):
                    raise ValueError("An automatic Project decision requires expected_updated_at and a Goal")
                # A policy with no lifetime count has nothing to compare, so no history is read for it.
                if "max_acceptances" in auto_accept:
                    task_histories = (
                        (
                            sess.execute(
                                select(tasks.c.transitions).where(tasks.c.routine_id == auto_accept["routine_id"])
                            )
                        )
                        .scalars()
                        .all()
                    )
                    project_histories = (
                        (sess.execute(select(table.c.transitions).where(table.c.id != project_id))).scalars().all()
                    )
                    if (
                        _acceptance_count(
                            list(task_histories) + list(project_histories),
                            auto_accept["routine_id"],
                            auto_accept["policy"],
                        )
                        >= auto_accept["max_acceptances"]
                    ):
                        raise ValueError("Routine acceptance limit reached")
            row = sess.execute(stmt).fetchone()
            if row is None:
                return None
            existing = dict(row._mapping)
            open_tasks = []
            if tasks_table is not None:
                open_query = open_project_tasks(tasks_table, project_id)
                open_tasks = [dict(task._mapping) for task in sess.execute(open_query).fetchall()]
            fields = project_transition_fields(existing, target, reason, accepted_by, tasks=open_tasks)
            if auto_accept is not None:
                fields["transitions"][-1]["auto_accept"] = auto_accept
            update = table.update().where(
                table.c.id == project_id,
                table.c.deleted_at.is_(None),
                table.c.status == existing["status"],
                table.c.transitions == existing["transitions"],
            )
            if tasks_table is not None:
                update = update.where(~open_query.exists())
            if expected_updated_at is not _UNSET_UPDATED_AT:
                update = update.where(table.c.updated_at == expected_updated_at)
            if user_id is not None:
                update = update.where(table.c.user_id == user_id)
            result = sess.execute(update.values(**fields).returning(table)).fetchone()
            return dict(result._mapping) if result else None

    def add_goal_routine(self, goal_id: str, schedule_id: str) -> Dict[str, Any]:
        """Append a schedule id under the existing hierarchy write lock."""
        from agno.db.sql.company import link_goal_routine

        table = self._get_table(table_type="goals", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Goals table unavailable")
        with self.Session() as sess, sess.begin():
            return link_goal_routine(sess, table, goal_id, schedule_id)

    # --- Tasks ---

    def create_task(
        self, task_data: Dict[str, Any], *, proposal_source: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        from agno.db.sql.company import existing_task_proposal, lock_parent, require_project, require_proposal_source

        table = self._get_table(table_type="tasks", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Failed to get or create tasks table")
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        sources = self._get_table(table_type="sources") if proposal_source is not None else None
        with self.Session() as sess, sess.begin():
            lock_parent(sess, goals, projects, task_data["goal_id"], task_data.get("project_id"))
            require_project(sess, projects, task_data.get("project_id"), task_data["goal_id"])
            if proposal_source is not None:
                require_proposal_source(sess, sources, task_data["goal_id"], proposal_source)
            proposal = existing_task_proposal(sess, table, task_data, proposal_source)
            if proposal is not None:
                return proposal
            require_project(
                sess,
                projects,
                task_data.get("project_id"),
                task_data["goal_id"],
                task_data.get("status", "backlog"),
                reject_proposed=task_data.get("status", "backlog") != "backlog",
            )
            if task_data.get("dedupe_key") is not None:
                from sqlalchemy.dialects.postgresql import insert

                stmt = (
                    insert(table)
                    .values(**task_data)
                    .on_conflict_do_nothing(index_elements=[table.c.goal_id, table.c.dedupe_key])
                    .returning(table)
                )
                result = sess.execute(stmt).fetchone()
                if result is None:
                    existing = select(table).where(
                        table.c.goal_id == task_data["goal_id"],
                        table.c.dedupe_key == task_data["dedupe_key"],
                    )
                    result = sess.execute(existing).one()
                return dict(result._mapping)
            result = sess.execute(table.insert().values(**task_data).returning(table)).one()
            return dict(result._mapping)

    def get_task(
        self, task_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = self._get_table(table_type="tasks")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == task_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            result = sess.execute(stmt).fetchone()
            return dict(result._mapping) if result else None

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
        from agno.db.schemas.goals import company_sort
        from agno.db.schemas.tasks import FAILED_RUN_TASK_STATUSES
        from agno.db.sql.company import active_parents, needs_input_filter

        sort_by, sort_order = company_sort(sort_by, sort_order)
        if limit < 1 or page < 1:
            raise ValueError("limit and page must be positive")
        table = self._get_table(table_type="tasks")
        if table is None:
            return [], 0
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        stmt = active_parents(select(table), table, goals, projects)
        if failed is not None:
            result_status = table.c.result["status"].as_string()
            stmt = stmt.where(
                and_(table.c.status.in_(FAILED_RUN_TASK_STATUSES), result_status.in_(["ERROR", "CANCELLED"]))
                if failed
                else or_(
                    table.c.status.not_in(FAILED_RUN_TASK_STATUSES),
                    result_status.is_(None),
                    result_status.not_in(["ERROR", "CANCELLED"]),
                )
            )
        if needs_input is not None:
            stmt = stmt.where(needs_input_filter(table, needs_input))
        if session_id is not None:
            stmt = stmt.where(table.c.session_id == session_id)
        if routine_id is not None:
            stmt = stmt.where(table.c.routine_id == routine_id)
        if goal_id is not None:
            stmt = stmt.where(table.c.goal_id == goal_id)
        if has_goal is not None:
            stmt = stmt.where(table.c.goal_id.is_not(None) if has_goal else table.c.goal_id.is_(None))
        if status is not None:
            stmt = stmt.where(table.c.status == status)
        if project_id is not None:
            stmt = stmt.where(table.c.project_id == project_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        with self.Session() as sess:
            total = sess.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
            column = (
                func.coalesce(table.c.updated_at, table.c.created_at) if sort_by == "updated_at" else table.c.created_at
            )
            order = column.asc() if sort_order == "asc" else column.desc()
            tie = table.c.id.asc() if sort_order == "asc" else table.c.id.desc()
            stmt = stmt.order_by(order, tie).limit(limit).offset((page - 1) * limit)
            rows = sess.execute(stmt).fetchall()
            return [dict(row._mapping) for row in rows], total

    def update_task(
        self,
        task_id: str,
        user_id: Optional[str] = None,
        expected_status: Optional[str] = None,
        moved_by: Optional[str] = None,
        goal_id: Optional[str] = None,
        **fields: Any,
    ) -> Optional[Dict[str, Any]]:
        from agno.db.schemas.tasks import MOVABLE_TASK_STATUSES, validate_task_fields
        from agno.db.sql.company import lock_child, require_move

        validate_task_fields(fields, goal_id=goal_id)
        table = self._get_table(table_type="tasks")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == task_id, table.c.deleted_at.is_(None))
        # A change of Project is allowed in more stages than the rest of a Task's scope.
        if set(fields) - {"title", "brief", "project_id"}:
            stmt = stmt.where(table.c.status == "backlog")
        elif "project_id" in fields:
            stmt = stmt.where(table.c.status.in_(MOVABLE_TASK_STATUSES))
        if expected_status is not None:
            stmt = stmt.where(table.c.status == expected_status)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            lock_child(sess, goals, projects, table, task_id, moving_to=fields.get("project_id"))
            current = (
                sess.execute(
                    select(table.c.goal_id, table.c.status, table.c.project_id, table.c.transitions).where(
                        table.c.id == task_id
                    )
                )
                .mappings()
                .first()
            )
            if current is not None and fields.get("project_id") is not None:
                fields.update(require_move(sess, goals, projects, current, fields["project_id"], moved_by, goal_id))
            result = sess.execute(stmt.values(**fields, updated_at=int(time.time())).returning(table)).fetchone()
            return dict(result._mapping) if result else None

    def delete_task(self, task_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None) -> bool:
        from agno.db.sql.company import lock_child

        table = self._get_table(table_type="tasks")
        if table is None:
            return False
        stmt = table.update().where(table.c.id == task_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if updated_before is not None:
            stmt = stmt.where(
                table.c.status.in_(["done", "cancelled"]),
                func.coalesce(table.c.updated_at, table.c.created_at) < updated_before,
            )
        now = int(time.time())
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            lock_child(sess, goals, projects, table, task_id)
            result = sess.execute(stmt.values(deleted_at=now, updated_at=now).returning(table.c.id)).fetchone()
            return result is not None

    def restore_task(self, task_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import lock_child, task_restore_fields

        table = self._get_table(table_type="tasks")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == task_id, table.c.deleted_at.is_not(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            lock_child(sess, goals, projects, table, task_id, restoring=True)
            existing = sess.execute(select(table).where(table.c.id == task_id)).mappings().first()
            if existing is None:
                return None
            result = sess.execute(stmt.values(**task_restore_fields(dict(existing))).returning(table)).fetchone()
            return dict(result._mapping) if result else None

    def change_task_context(
        self,
        task_id: str,
        add: Optional[List[Dict[str, Any]]] = None,
        remove: Optional[List[str]] = None,
        expected_status: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import change_task_context

        table = self._get_table(table_type="tasks")
        if table is None:
            return None
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            return change_task_context(sess, goals, projects, table, task_id, add, remove, expected_status)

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
        from agno.db.schemas.tasks import task_run_fields
        from agno.db.sql.company import lock_child

        table = self._get_table(table_type="tasks")
        if table is None:
            return None
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            try:
                lock_child(sess, goals, projects, table, task_id, reject_cancelled=True)
            except ValueError:
                return None
            row = (sess.execute(select(table).where(table.c.id == task_id, table.c.deleted_at.is_(None)))).fetchone()
            if row is None:
                return None
            existing = dict(row._mapping)
            if existing["transitions"] != expected_transitions:
                return None
            fields = task_run_fields(
                existing, attempt, user_id, run_db_id, session_user_id, requested_from, context_sent, automatic_dispatch
            )
            stmt = (
                table.update()
                .where(
                    table.c.id == task_id,
                    table.c.deleted_at.is_(None),
                    table.c.transitions == expected_transitions,
                    table.c.status == existing["status"],
                )
                .values(**fields)
                .returning(table)
            )
            row = (sess.execute(stmt)).fetchone()
            return dict(row._mapping) if row else None

    def complete_task_run(
        self,
        task_id: str,
        job_id: str,
        result: Dict[str, Any],
        expected_transitions: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[Dict[str, Any]]:
        from sqlalchemy import JSON, or_

        from agno.db.schemas.tasks import task_run_end_fields

        table = self._get_table(table_type="tasks")
        if table is None:
            return None
        with self.Session() as sess, sess.begin():
            row = (
                sess.execute(
                    select(table).where(
                        table.c.id == task_id,
                        table.c.job_id == job_id,
                        table.c.deleted_at.is_(None),
                        table.c.status == "in_progress",
                        or_(table.c.result.is_(None), table.c.result == JSON.NULL),
                    )
                )
            ).fetchone()
            if row is None:
                return None
            existing = dict(row._mapping)
            if expected_transitions is not None and existing["transitions"] != expected_transitions:
                return None
            fields: Dict[str, Any] = task_run_end_fields(existing, result)
            stmt = (
                table.update()
                .where(
                    table.c.id == task_id,
                    table.c.job_id == job_id,
                    table.c.deleted_at.is_(None),
                    table.c.status == "in_progress",
                    or_(table.c.result.is_(None), table.c.result == JSON.NULL),
                    table.c.transitions == existing["transitions"],
                )
                .values(**fields, result=result)
                .returning(table)
            )
            row = (sess.execute(stmt)).fetchone()
            return dict(row._mapping) if row else None

    def count_company_acceptances(
        self, routine_id: str, policy: str, exclude_task_id: str, user_id: Optional[str] = None
    ) -> int:
        """Count accepted Tasks and completed Projects, including archived records."""
        from agno.db.schemas.tasks import _acceptance_count

        table = self._get_table(table_type="tasks")
        projects = self._get_table(table_type="projects")
        if table is None:
            return 0
        stmt = select(table.c.transitions).where(table.c.routine_id == routine_id, table.c.id != exclude_task_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        with self.Session() as sess:
            histories = (sess.execute(stmt)).scalars().all()
            if projects is not None:
                project_stmt = select(projects.c.transitions)
                if user_id is not None:
                    project_stmt = project_stmt.where(projects.c.user_id == user_id)
                histories = list(histories) + list((sess.execute(project_stmt)).scalars().all())
        return _acceptance_count(histories, routine_id, policy)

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
        """Apply a lifecycle transition only if the observed state still matches."""
        from agno.db.schemas.tasks import _acceptance_count, task_transition_fields
        from agno.db.sql.company import (
            checked_task_transition,
            lock_adopted_goal,
            lock_child,
            lock_parent,
            require_open_room,
            require_project,
        )

        table = self._get_table(table_type="tasks")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == task_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = self._get_table(table_type="projects", create_table_if_not_found=True)
        with self.Session() as sess, sess.begin():
            if auto_accept is not None:
                lock_child(sess, goals, projects, table, task_id)
                if expected_updated_at is _UNSET_UPDATED_AT or goals is None:
                    raise ValueError("Automatic acceptance requires expected_updated_at and a Goal")
                if target == "ready":
                    require_open_room(sess, table, task_id, auto_accept)
                # A policy with no lifetime count has nothing to compare, so no history is read for it.
                if "max_acceptances" in auto_accept:
                    prior = (
                        sess.execute(
                            select(table.c.transitions).where(
                                table.c.routine_id == auto_accept["routine_id"], table.c.id != task_id
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if projects is not None:
                        prior = list(prior) + list((sess.execute(select(projects.c.transitions))).scalars().all())
                    if (
                        _acceptance_count(prior, auto_accept["routine_id"], auto_accept["policy"])
                        >= auto_accept["max_acceptances"]
                    ):
                        raise ValueError("Routine acceptance limit reached")
            else:
                visible = sess.execute(stmt).fetchone()
                if visible is None:
                    return None
                locked_goal_id = visible._mapping["goal_id"]
                lock_parent(sess, goals, projects, locked_goal_id, visible._mapping["project_id"])
            row = sess.execute(stmt).fetchone()
            if row is None:
                return None
            existing = dict(row._mapping)
            if auto_accept is None:
                lock_adopted_goal(sess, goals, locked_goal_id, existing["goal_id"])
            if expected_status is not None and existing["status"] != expected_status:
                return None
            if expected_job_id is not None and existing["job_id"] != expected_job_id:
                return None
            if expected_transitions is not None and existing["transitions"] != expected_transitions:
                return None
            fields = task_transition_fields(
                existing, target, reason, accepted_by, executor_type, executor_id, start_on_request=start_on_request
            )
            if auto_accept is not None:
                fields["transitions"][-1]["auto_accept"] = auto_accept
            require_project(
                sess,
                projects,
                existing["project_id"],
                existing["goal_id"],
                target if target == "ready" or existing["status"] in {"done", "cancelled"} else None,
                reject_proposed=target == "ready",
                reject_cancelled=target != "cancelled",
            )
            update = table.update().where(
                table.c.id == task_id,
                table.c.deleted_at.is_(None),
                table.c.status == existing["status"],
                table.c.transitions == existing["transitions"],
            )
            if expected_updated_at is not _UNSET_UPDATED_AT:
                update = update.where(table.c.updated_at == expected_updated_at)
            if user_id is not None:
                update = update.where(table.c.user_id == user_id)
            result = sess.execute(update.values(**fields).returning(table)).fetchone()
            return checked_task_transition(result, expected_revision)
