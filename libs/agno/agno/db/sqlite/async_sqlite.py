import asyncio
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Literal, Optional, Sequence, Set, Tuple, Union, cast
from uuid import uuid4

from packaging import version as packaging_version
from sqlalchemy import and_, or_

if TYPE_CHECKING:
    from agno.tracing.schemas import Span, Trace

from agno.db.base import _UNSET_UPDATED_AT, AsyncBaseDb, SessionType
from agno.db.migrations.manager import MigrationManager
from agno.db.schemas.authz import (
    AUTHZ_AUDIT,
    AUTHZ_DECISIONS,
    AUTHZ_GROUPING,
    AUTHZ_POLICY,
    AUTHZ_ROLES,
    AUTHZ_TABLE_NAME_ATTRS,
    AUTHZ_USERS,
)
from agno.db.schemas.evals import EvalFilterType, EvalRunRecord, EvalType
from agno.db.schemas.goals import _UNSET_OBJECTIVE
from agno.db.schemas.knowledge import KnowledgeRow
from agno.db.schemas.memory import UserMemory
from agno.db.schemas.service_accounts import (
    resolve_service_account_sort_column,
    validate_service_account_update,
)
from agno.db.schemas.sources import source_record
from agno.db.sql import authz as authz_sql
from agno.db.sqlite.schemas import get_table_schema_definition
from agno.db.sqlite.utils import (
    METRICS_IN_LIST_LIMIT,
    METRICS_STALE_KEYS_LIMIT,
    abulk_upsert_aggregate_metrics_rows,
    agent_session_metadata_on_conflict,
    abulk_upsert_component_metrics,
    ais_table_available,
    ais_valid_table,
    apply_sorting,
    areopen_metrics_day,
    areopen_metrics_days_from,
    areopen_metrics_month,
    aupsert_aggregate_metrics_row,
    build_component_metrics_legacy_runs_table,
    build_component_metrics_run,
    build_component_metrics_runs_query,
    build_component_metrics_totals_queries,
    build_metrics_by_owner_queries,
    is_lock_not_available,
    is_missing_json_functions,
)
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
    build_aggregate_metrics_month_rows,
    build_aggregate_metrics_rows,
    build_component_metrics_totals,
    build_metrics_by_owner,
    build_metrics_from_aggregate_metrics,
    build_single_run_row,
    calculate_date_component_metrics,
    component_metrics_rows_to_write,
    database_error_message,
    deserialize_run,
    deserialize_session,
    deserialize_session_json_fields,
    deserialize_sessions,
    filter_context_runs,
    get_months_to_calculate_metrics_for,
    goals_table_argument,
    goals_table_from_dict,
    json_serializer,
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
    owner_key,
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
from agno.utils.string import generate_id

try:
    from sqlalchemy import (
        Column,
        ForeignKey,
        MetaData,
        String,
        Table,
        case,
        func,
        literal,
        null,
        select,
        text,
        tuple_,
        union,
        update,
    )
    from sqlalchemy.dialects import sqlite
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine
    from sqlalchemy.schema import Index, UniqueConstraint
except ImportError:
    raise ImportError("`sqlalchemy` not installed. Please install it using `pip install sqlalchemy`")


class AsyncSqliteDb(AsyncBaseDb):
    def __init__(
        self,
        db_file: Optional[str] = None,
        db_engine: Optional[AsyncEngine] = None,
        db_url: Optional[str] = None,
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
        approvals_table: Optional[str] = None,
        auth_tokens_table: Optional[str] = None,
        service_accounts_table: Optional[str] = None,
        id: Optional[str] = None,
        products_table: Optional[str] = None,
    ):
        """
        Async interface for interacting with a SQLite database.

        The following order is used to determine the database connection:
            1. Use the db_engine
            2. Use the db_url
            3. Use the db_file
            4. Create a new database in the current directory

        Args:
            db_file (Optional[str]): The database file to connect to.
            db_engine (Optional[AsyncEngine]): The SQLAlchemy async database engine to use.
            db_url (Optional[str]): The database URL to connect to.
            session_table (Optional[str]): Name of the table to store Agent, Team and Workflow sessions.
            runs_table (Optional[str]): Name of the table to store the runs of each session.
            memory_table (Optional[str]): Name of the table to store user memories.
            metrics_table (Optional[str]): Name of the table to store metrics.
            component_metrics_table (Optional[str]): Name of the table to store the metrics of each agent, team and
                workflow.
            aggregate_metrics_table (Optional[str]): Name of the table to store the metrics of each user.
            metrics_refreshes_table (Optional[str]): Name of the table to store the metrics refreshes.
            eval_table (Optional[str]): Name of the table to store evaluation runs data.
            knowledge_table (Optional[str]): Name of the table to store knowledge documents data.
            traces_table (Optional[str]): Name of the table to store run traces.
            spans_table (Optional[str]): Name of the table to store span events.
            versions_table (Optional[str]): Name of the table to store schema versions.
            components_table (Optional[str]): Name of the table to store components.
            learnings_table (Optional[str]): Name of the table to store learning records.
            schedules_table (Optional[str]): Name of the table to store cron schedules.
            goals_table (Optional[str]): Name of the table to store Company Goals.
            products_table (Optional[str]): The agno 3.2.0 name of goals_table.
            projects_table (Optional[str]): Name of the table to store Company Projects.
            tasks_table (Optional[str]): Name of the table to store Company Tasks.
            schedule_runs_table (Optional[str]): Name of the table to store schedule run history.
            id (Optional[str]): ID of the database.

        Raises:
            ValueError: If none of the tables are provided.
        """
        if id is None:
            # Parenthesized on purpose; see SqliteDb: unparenthesized, db_url and
            # db_file are dead without an engine and every instance shares one id.
            seed = db_url or db_file or (str(db_engine.url) if db_engine else "sqlite+aiosqlite:///agno.db")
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
            learnings_table=learnings_table,
            schedules_table=schedules_table,
            goals_table=goals_table_argument(goals_table, products_table),
            sources_table=sources_table,
            projects_table=projects_table,
            tasks_table=tasks_table,
            schedule_runs_table=schedule_runs_table,
            approvals_table=approvals_table,
            auth_tokens_table=auth_tokens_table,
            service_accounts_table=service_accounts_table,
        )
        if metrics_table is not None:
            log_warning("metrics_table is deprecated; use component_metrics_table and aggregate_metrics_table.")

        _engine: Optional[AsyncEngine] = db_engine
        if _engine is None:
            if db_url is not None:
                _engine = create_async_engine(db_url, json_serializer=json_serializer)
            elif db_file is not None:
                db_path = Path(db_file).resolve()
                db_path.parent.mkdir(parents=True, exist_ok=True)
                db_file = str(db_path)
                _engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", json_serializer=json_serializer)
            else:
                # If none of db_engine, db_url, or db_file are provided, create a db in the current directory
                default_db_path = Path("./agno.db").resolve()
                _engine = create_async_engine(f"sqlite+aiosqlite:///{default_db_path}", json_serializer=json_serializer)
                db_file = str(default_db_path)
                log_debug(f"Created SQLite database: {default_db_path}")

        self.db_engine: AsyncEngine = _engine
        self.db_url: Optional[str] = db_url
        self.db_file: Optional[str] = db_file
        self.metadata: MetaData = MetaData()

        # SQLite ignores FOREIGN KEY constraints by default — enable them on
        # every new connection so agno_runs.session_id CASCADE actually fires.
        # For async engines the hook is on the sync sub-engine.
        from sqlalchemy import event as _sa_event

        @_sa_event.listens_for(self.db_engine.sync_engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, connection_record):  # type: ignore[no-redef]
            try:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys = ON")
                # WAL replaces the default DELETE journal, which creates, fsyncs
                # and deletes a journal file on every commit. The mode persists
                # in the database file, so re-issuing it per connection is an
                # idempotent no-op. synchronous is left at its default (FULL):
                # commits still fsync, durability is unchanged. Where SQLite
                # cannot switch (in-memory databases, filesystems without
                # shared-memory support such as some network mounts) the pragma
                # reports the mode actually in effect — keep whatever it gives
                # back.
                cursor.execute("PRAGMA journal_mode=WAL")
                row = cursor.fetchone()
                mode = row[0] if row else None
                if isinstance(mode, str) and mode.lower() != "wal":
                    log_debug(f"SQLite journal_mode=WAL unavailable, running with journal_mode={mode}")
                cursor.close()
            except Exception:
                pass

        # Initialize database session factory
        self.async_session_factory = async_sessionmaker(bind=self.db_engine, expire_on_commit=False)

        # Deserialized history-run objects, keyed per run by the raw row text;
        # see SessionRunObjectCache for the invalidation and immutability
        # contract. Per adapter instance, so it can never serve runs across
        # databases.
        self._run_object_cache = SessionRunObjectCache()

        # SingletonThreadPool (SQLite's pool for in-memory databases, any URL
        # spelling) gives every thread its own private database, so "this
        # table exists" is not a process-wide fact there. StaticPool (the
        # async in-memory arrangement) shares one connection and caches fine.
        from sqlalchemy.pool import SingletonThreadPool

        if isinstance(self.db_engine.sync_engine.pool, SingletonThreadPool):
            self._table_cache.enabled = False
            log_debug("Table cache: disabled for in-memory SQLite (per-thread private databases)")
        # Zero means never refreshed; get_metrics uses this to refresh lazily, at most once per minute.
        # stop_metrics_refresh_on_read sets it to infinity, so reads never calculate
        self._metrics_refreshed_at: float = 0.0
        # Reads warn once that the deprecated metrics table is served until a first calculate_metrics has finished
        self._deprecated_metrics_logged: bool = False
        # The days whose metrics a write could not reopen, retried by the next write
        self._metrics_days_not_reopened: Set[date] = set()

    def to_dict(self) -> Dict[str, Any]:
        """Serialize the database connection and table-name overrides."""
        data = super().to_dict()
        data.update(
            {
                "type": "async_sqlite",
                "db_url": self.db_url,
                "db_file": self.db_file,
            }
        )
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AsyncSqliteDb":
        """Reconstruct a native async database with its table-name overrides."""
        return cls(
            id=data.get("id"),
            db_url=data.get("db_url"),
            db_file=data.get("db_file"),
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
            approvals_table=data.get("approvals_table"),
            auth_tokens_table=data.get("auth_tokens_table"),
            service_accounts_table=data.get("service_accounts_table"),
        )

    async def close(self) -> None:
        """Close database connections and dispose of the connection pool.

        Should be called during application shutdown to properly release
        all database connections.
        """
        if self.db_engine is not None:
            await self.db_engine.dispose()

    # -- DB methods --
    async def table_exists(self, table_name: str) -> bool:
        """Check if a table with the given name exists in the SQLite database.

        Args:
            table_name: Name of the table to check

        Returns:
            bool: True if the table exists in the database, False otherwise
        """
        async with self.async_session_factory() as sess:
            return await ais_table_available(session=sess, table_name=table_name)

    async def _create_all_tables(self):
        """Create all tables for the database."""
        tables_to_create = [
            (self.session_table_name, "sessions"),
            (self.runs_table_name, "runs"),
            (self.memory_table_name, "memories"),
            (self.component_metrics_table_name, "component_metrics"),
            (self.aggregate_metrics_table_name, "aggregate_metrics"),
            (self.metrics_refreshes_table_name, "metrics_refreshes"),
            (self.eval_table_name, "evals"),
            (self.knowledge_table_name, "knowledge"),
            (self.versions_table_name, "versions"),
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
            if not await self.table_exists(table_name):
                self._invalidate_table_cache(table_name)
            await self._get_or_create_table(
                table_name=table_name, table_type=table_type, create_table_if_not_found=True
            )

    async def _create_table(self, table_name: str, table_type: str) -> Table:
        """
        Create a table with the appropriate schema based on the table type.

        Args:
            table_name (str): Name of the table to create
            table_type (str): Type of table (used to get schema definition)

        Returns:
            Table: SQLAlchemy Table object
        """
        # Ensure sessions Table is registered on metadata so the runs FK can resolve.
        try:
            # Pass table names for foreign key resolution
            table_schema = get_table_schema_definition(
                table_type,
                traces_table_name=self.trace_table_name,
                schedules_table_name=self.schedules_table_name,
                session_table_name=self.session_table_name,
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
                        await self._resolve_table(
                            table_name=ref_name,
                            table_type=ref_type,
                            create_table_if_not_found=True,
                        )

            columns: List[Column] = []
            indexes: List[str] = []
            unique_constraints: List[str] = []
            schema_unique_constraints = table_schema.pop("_unique_constraints", [])
            schema_composite_indexes = table_schema.pop("__composite_indexes__", [])
            schema_partial_unique_indexes = table_schema.pop("_partial_unique_indexes", [])

            # Get the columns, indexes, and unique constraints from the table schema
            for col_name, col_config in table_schema.items():
                column_args = [col_name, col_config["type"]()]
                column_kwargs = {}

                if col_config.get("primary_key", False):
                    column_kwargs["primary_key"] = True
                if "nullable" in col_config:
                    column_kwargs["nullable"] = col_config["nullable"]
                if col_config.get("index", False):
                    indexes.append(col_name)
                if col_config.get("unique", False):
                    column_kwargs["unique"] = True
                    unique_constraints.append(col_name)

                # Handle foreign key constraint
                if "foreign_key" in col_config:
                    fk_kwargs = {}
                    if "ondelete" in col_config:
                        fk_kwargs["ondelete"] = col_config["ondelete"]
                    column_args.append(ForeignKey(col_config["foreign_key"], **fk_kwargs))

                columns.append(Column(*column_args, **column_kwargs))  # type: ignore

            # Create the table object
            # In-memory SQLite (cache disabled): every thread has a private
            # database, so re-creation of an already-registered table is
            # legitimate; allow redefinition instead of "already defined"
            already_registered = any(t.name == table_name for t in self.metadata.tables.values())
            table = Table(table_name, self.metadata, *columns, extend_existing=not self._table_cache.enabled)

            # A pre-registered Table (extend_existing path) already carries its
            # constraints and indexes; re-appending duplicates them unboundedly
            attach_constraints = not already_registered

            # Add multi-column unique constraints with table-specific names
            for constraint in schema_unique_constraints if attach_constraints else []:
                constraint_name = f"{table_name}_{constraint['name']}"
                constraint_columns = constraint["columns"]
                table.append_constraint(UniqueConstraint(*constraint_columns, name=constraint_name))

            # Add indexes to the table definition
            for idx_col in indexes if attach_constraints else []:
                idx_name = f"idx_{table_name}_{idx_col}"
                where = table_schema[idx_col].get("index_where")
                Index(idx_name, table.c[idx_col], sqlite_where=text(where) if where else None)

            # Composite indexes
            for idx_config in schema_composite_indexes if attach_constraints else []:
                idx_name = f"idx_{table_name}_{'_'.join(idx_config['columns'])}"
                table.append_constraint(Index(idx_name, *idx_config["columns"]))

            # Partial unique indexes (unique only for rows matching the where clause).
            # Fail loudly on missing columns like every other backend: silently
            # skipping would drop a uniqueness guarantee (e.g. unique active
            # service-account names) on this backend only.
            for idx_config in schema_partial_unique_indexes if attach_constraints else []:
                missing_columns = [col for col in idx_config["columns"] if col not in table.c]
                if missing_columns:
                    raise ValueError(
                        f"Partial unique index references missing columns in {table_name}: {missing_columns}"
                    )
                idx_name = f"{table_name}_{idx_config['name']}"
                Index(
                    idx_name,
                    *[table.c[col] for col in idx_config["columns"]],
                    unique=True,
                    sqlite_where=text(idx_config["where"]),
                )

            # Create table
            table_created = False
            if not await self.table_exists(table_name):
                async with self.db_engine.begin() as conn:
                    await conn.run_sync(table.create, checkfirst=True)
                log_debug(f"Successfully created table '{table_name}'")
                table_created = True
            else:
                log_debug(f"Table {table_name} already exists, skipping creation")

            # Create indexes
            for idx in table.indexes:
                try:
                    # Check if index already exists
                    async with self.async_session_factory() as sess:
                        exists_query = text("SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = :index_name")
                        result = await sess.execute(exists_query, {"index_name": idx.name})
                        exists = result.scalar() is not None
                        if exists:
                            continue

                    async with self.db_engine.begin() as conn:
                        await conn.run_sync(idx.create)
                    log_debug(f"Created index: {idx.name} for table {table_name}")

                except Exception as e:
                    log_warning(f"Error creating index {idx.name}: {str(e)}")

            # Store the schema version for the created table
            if table_name != self.versions_table_name and table_created:
                latest_schema_version = MigrationManager(self).latest_schema_version
                await self.upsert_schema_version(table_name=table_name, version=latest_schema_version.public)

            return table

        except Exception as e:
            # Unregister the failed Table so a retry isn't rejected as "already defined".
            self._invalidate_table_cache(table_name)
            log_error(f"Could not create table '{table_name}': {str(e)}")
            raise e
        except BaseException:
            # Cancellation bypasses `except Exception`; unregister the Table here too.
            self._invalidate_table_cache(table_name)
            raise

    async def _get_table(self, table_type: str, create_table_if_not_found: Optional[bool] = False) -> Optional[Table]:
        if table_type == "transcripts":
            return await self._get_or_create_table(
                table_name=self.transcripts_table_name,
                table_type="transcripts",
                create_table_if_not_found=create_table_if_not_found,
            )

        if table_type == "sessions":
            self.session_table = await self._get_or_create_table(
                table_name=self.session_table_name,
                table_type=table_type,
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.session_table

        elif table_type == "runs":
            self.runs_table = await self._get_or_create_table(
                table_name=self.runs_table_name,
                table_type="runs",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.runs_table

        elif table_type == "memories":
            self.memory_table = await self._get_or_create_table(
                table_name=self.memory_table_name,
                table_type="memories",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.memory_table

        elif table_type == "metrics":
            self.metrics_table = await self._get_or_create_table(
                table_name=self.metrics_table_name,
                table_type="metrics",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.metrics_table

        elif table_type == "component_metrics":
            self.component_metrics_table = await self._get_or_create_table(
                table_name=self.component_metrics_table_name,
                table_type="component_metrics",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.component_metrics_table

        elif table_type == "aggregate_metrics":
            self.aggregate_metrics_table = await self._get_or_create_table(
                table_name=self.aggregate_metrics_table_name,
                table_type="aggregate_metrics",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.aggregate_metrics_table

        elif table_type == "metrics_refreshes":
            self.metrics_refreshes_table = await self._get_or_create_table(
                table_name=self.metrics_refreshes_table_name,
                table_type="metrics_refreshes",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.metrics_refreshes_table

        elif table_type == "evals":
            self.eval_table = await self._get_or_create_table(
                table_name=self.eval_table_name,
                table_type="evals",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.eval_table

        elif table_type == "knowledge":
            self.knowledge_table = await self._get_or_create_table(
                table_name=self.knowledge_table_name,
                table_type="knowledge",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.knowledge_table

        elif table_type == "versions":
            self.versions_table = await self._get_or_create_table(
                table_name=self.versions_table_name,
                table_type="versions",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.versions_table

        elif table_type == "traces":
            self.traces_table = await self._get_or_create_table(
                table_name=self.trace_table_name,
                table_type="traces",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.traces_table

        elif table_type == "spans":
            # Ensure traces table exists first (spans has FK to traces)
            if create_table_if_not_found:
                await self._get_table(table_type="traces", create_table_if_not_found=True)
            self.spans_table = await self._get_or_create_table(
                table_name=self.span_table_name,
                table_type="spans",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.spans_table

        elif table_type == "learnings":
            self.learnings_table = await self._get_or_create_table(
                table_name=self.learnings_table_name,
                table_type="learnings",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.learnings_table

        elif table_type == "findings":
            return await self._get_or_create_table(
                table_name=self.findings_table_name,
                table_type="findings",
                create_table_if_not_found=create_table_if_not_found,
            )

        elif table_type == "sources":
            return await self._get_or_create_table(
                table_name=self.sources_table_name,
                table_type="sources",
                create_table_if_not_found=create_table_if_not_found,
            )

        elif table_type == "company":
            return await self._get_or_create_table(
                table_name=self.company_table_name,
                table_type="company",
                create_table_if_not_found=create_table_if_not_found,
            )

        elif table_type == "goal_declarations":
            return await self._get_or_create_table(
                table_name=self.goal_declarations_table_name,
                table_type=table_type,
                create_table_if_not_found=create_table_if_not_found,
            )

        elif table_type == "goals":
            return await self._get_or_create_table(
                table_name=self.goals_table_name,
                table_type="goals",
                create_table_if_not_found=create_table_if_not_found,
            )

        elif table_type == "projects":
            return await self._get_or_create_table(
                table_name=self.projects_table_name,
                table_type="projects",
                create_table_if_not_found=create_table_if_not_found,
            )

        elif table_type == "tasks":
            return await self._get_or_create_table(
                table_name=self.tasks_table_name,
                table_type="tasks",
                create_table_if_not_found=create_table_if_not_found,
            )

        elif table_type == "schedules":
            self.schedules_table = await self._get_or_create_table(
                table_name=self.schedules_table_name,
                table_type="schedules",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.schedules_table

        elif table_type == "schedule_runs":
            self.schedule_runs_table = await self._get_or_create_table(
                table_name=self.schedule_runs_table_name,
                table_type="schedule_runs",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.schedule_runs_table

        elif table_type == "tool_results":
            self.tool_results_table = await self._get_or_create_table(
                table_name=self.tool_results_table_name,
                table_type="tool_results",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.tool_results_table

        elif table_type == "approvals":
            self.approvals_table = await self._get_or_create_table(
                table_name=self.approvals_table_name,
                table_type="approvals",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.approvals_table

        elif table_type == "auth_tokens":
            self.auth_tokens_table = await self._get_or_create_table(
                table_name=self.auth_tokens_table_name,
                table_type="auth_tokens",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.auth_tokens_table

        elif table_type == "service_accounts":
            self.service_accounts_table = await self._get_or_create_table(
                table_name=self.service_accounts_table_name,
                table_type="service_accounts",
                create_table_if_not_found=create_table_if_not_found,
            )
            return self.service_accounts_table

        elif table_type in AUTHZ_TABLE_NAME_ATTRS:
            return await self._get_or_create_table(
                table_name=getattr(self, AUTHZ_TABLE_NAME_ATTRS[table_type]),
                table_type=table_type,
                create_table_if_not_found=create_table_if_not_found,
            )

        else:
            raise ValueError(f"Unknown table type: '{table_type}'")

    async def _resolve_table(
        self,
        table_name: str,
        table_type: str,
        create_table_if_not_found: Optional[bool] = False,
    ) -> Optional[Table]:
        """
        Check if the table exists and is valid, else create it.

        Args:
            table_name (str): Name of the table to get or create
            table_type (str): Type of table (used to get schema definition)

        Returns:
            Table: SQLAlchemy Table object
        """
        async with self.async_session_factory() as sess, sess.begin():
            table_is_available = await ais_table_available(session=sess, table_name=table_name)

        if not table_is_available:
            if not create_table_if_not_found:
                return None
            table = await self._create_table(table_name=table_name, table_type=table_type)
            self._store_resolved_table(table_type, table_name, table)
            return table

        # SQLite version of table validation (no schema)
        if not await ais_valid_table(db_engine=self.db_engine, table_name=table_name, table_type=table_type):
            raise table_schema_mismatch_error(table_name, table_type=table_type)

        try:
            async with self.db_engine.connect() as conn:

                def load_table(connection):
                    return Table(table_name, self.metadata, autoload_with=connection)

                table = await conn.run_sync(load_table)
                self._store_resolved_table(table_type, table_name, table)
                return table

        except Exception as e:
            log_error(f"Error loading existing table {table_name}: {str(e)}")
            raise e

    async def get_latest_schema_version(self, table_name: str) -> str:
        """Get the latest version of the database schema."""
        table = await self._get_table(table_type="versions", create_table_if_not_found=True)
        if table is None:
            return "2.0.0"
        async with self.async_session_factory() as sess:
            stmt = select(table)
            # Latest version for the given table
            stmt = stmt.where(table.c.table_name == table_name)
            stmt = stmt.order_by(table.c.version.desc()).limit(1)
            result = await sess.execute(stmt)
            row = result.fetchone()
            if row is None:
                return "2.0.0"
            version_dict = dict(row._mapping)
            return version_dict.get("version") or "2.0.0"

    async def upsert_schema_version(self, table_name: str, version: str) -> None:
        """Upsert the schema version into the database."""
        table = await self._get_table(table_type="versions", create_table_if_not_found=True)
        if table is None:
            return
        current_datetime = datetime.now().isoformat()
        async with self.async_session_factory() as sess, sess.begin():
            stmt = sqlite.insert(table).values(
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
            await sess.execute(stmt)

    async def cleanup_legacy_runs_column(self, force: bool = False) -> bool:
        """Drop the legacy ``runs`` column from the sessions table.

        The v3.0.0 migration intentionally leaves the legacy ``runs`` column on
        the sessions table as a backup. Once you have verified the migration
        and taken a backup, call this to reclaim the storage.

        Args:
            force: If True, drop the column even if some sessions still hold
                non-null ``runs`` content (a sign that they were not migrated).
                Defaults to False.

        Returns:
            True if the column was dropped (or its content cleared on older
            SQLite versions that don't support DROP COLUMN), False if there
            was no legacy column to act on.
        """
        async with self.async_session_factory() as sess, sess.begin():
            columns_info = (await sess.execute(text(f"PRAGMA table_info({self.session_table_name})"))).fetchall()
            existing_columns = {col[1] for col in columns_info}
            if "runs" not in existing_columns:
                log_info(f"{self.session_table_name}.runs column does not exist, nothing to clean up")
                return False

            if not force:
                pending = (
                    await sess.execute(text(f"SELECT COUNT(*) FROM {self.session_table_name} WHERE runs IS NOT NULL"))
                ).scalar() or 0
                if pending > 0:
                    raise RuntimeError(
                        f"Refusing to drop {self.session_table_name}.runs: {pending} session(s) still have "
                        "non-null `runs` content. Run MigrationManager(db).up() first, or pass force=True."
                    )

            try:
                await sess.execute(text(f"ALTER TABLE {self.session_table_name} DROP COLUMN runs"))
                log_info(f"Dropped legacy runs column from {self.session_table_name}")
            except Exception:
                # SQLite < 3.35 does not support DROP COLUMN; clear the column instead.
                await sess.execute(text(f"UPDATE {self.session_table_name} SET runs = NULL"))
                log_info(
                    f"Could not drop runs column from {self.session_table_name} "
                    "(SQLite < 3.35); cleared its content instead."
                )

        self._invalidate_table_cache(self.session_table_name)
        return True

    # -- Run methods --
    async def _get_session_run_rows(self, sess, runs_table: Table, session_id: str) -> List[Tuple[str, str]]:
        """(run_id, raw run_data text) for the whole session, in insertion order.

        The raw text feeds the run-object cache, which parses and rebuilds a
        run only when its text changed since the last read. The cast keeps the
        JSON column's result processor out of the way -- the whole point is to
        not parse unchanged rows.
        """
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
        result = await sess.execute(stmt)
        return [
            (run_id, run_data if isinstance(run_data, str) else json.dumps(run_data))
            for run_id, run_data in result.fetchall()
        ]

    async def _get_session_runs_data(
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
            result = await sess.execute(stmt)
            rows = [json.loads(row[0]) if isinstance(row[0], str) else row[0] for row in result.fetchall()]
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
        result = await sess.execute(stmt)
        return [json.loads(row[0]) if isinstance(row[0], str) else row[0] for row in result.fetchall()]

    async def _get_sessions_runs_data(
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
        result = await sess.execute(stmt)
        runs_by_session: Dict[str, List[Dict[str, Any]]] = {}
        for session_id, run_data in result.fetchall():
            if isinstance(run_data, str):
                run_data = json.loads(run_data)
            runs_by_session.setdefault(session_id, []).append(run_data)
        return runs_by_session

    async def get_run(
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
            table = await self._get_table(table_type="runs")
            if table is None:
                return None

            async with self.async_session_factory() as sess:
                result = await sess.execute(select(table).where(table.c.run_id == run_id))
                row = result.fetchone()
                if row is None:
                    return None

                run_row = dict(row._mapping)
                if isinstance(run_row.get("run_data"), str):
                    run_row["run_data"] = json.loads(run_row["run_data"])

            if not deserialize:
                return run_row

            return deserialize_run(run_row.get("run_type"), run_row["run_data"])

        except Exception as e:
            log_error(f"Exception reading from runs table: {str(e)}")
            raise e

    async def cancel_pending_run(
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

        table = await self._get_table(table_type="runs")
        if table is None:
            return False
        # The stored created_at, which dates the run
        statement = cancel_pending_run_statement(
            table, "sqlite", run_id, session_id, reason, user_id, expected_status
        ).returning(table.c.created_at)
        async with self.async_session_factory() as sess, sess.begin():
            cancelled_run = (await sess.execute(statement)).first()
            if cancelled_run is None:
                return False
            await self._reopen_metrics_days(sess, [cancelled_run.created_at])
            return True

    async def update_run_if_matches(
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
        from sqlalchemy import update

        from agno.db.sql.runs import apply_run_fields, run_matches

        try:
            table = await self._get_table(table_type="runs")
            if table is None:
                return False
            async with self.async_session_factory() as sess, sess.begin():
                # Take SQLite's write lock before reading, so the check and the write are one atomic step,
                # even for another process using the same file.
                await sess.execute(update(table).where(table.c.run_id == run_id).values(run_id=table.c.run_id))
                result = await sess.execute(
                    select(table.c.run_data, table.c.status, table.c.created_at)
                    .where(table.c.run_id == run_id, table.c.session_id == session_id)
                    .where((table.c.user_id == user_id) | table.c.user_id.is_(None))
                )
                row = result.fetchone()
                if row is None or row[0] is None:
                    return False
                stored = json.loads(row[0]) if isinstance(row[0], str) else dict(row[0])
                if not run_matches(stored, row[1], expected):
                    return False
                run, status = apply_run_fields(stored, fields)
                values: Dict[str, Any] = {"run_data": run, "updated_at": int(time.time())}
                if status is not None:
                    values["status"] = status
                await sess.execute(update(table).where(table.c.run_id == run_id).values(**values))
                await self._reopen_metrics_days(sess, [row[2]])
                return True
        except Exception as e:
            log_warning(f"Error conditionally updating run {run_id}: {e}")
            raise

    async def upsert_run(
        self,
        run: Union[RunOutput, TeamRunOutput, WorkflowRunOutput, Dict[str, Any]],
        session_id: str,
        user_id: Optional[str] = None,
        run_index: Optional[int] = None,
    ) -> None:
        """Upsert a single run to the runs table (O(1) operation).

        Optimized for updating existing runs (e.g., status changes in HITL or
        background mode) without re-upserting all runs in the session.

        For new runs, ``run_index`` should be provided or will be read from
        ``run_data``. For updates to existing runs, ``run_index`` is preserved
        from the original insert.

        Args:
            run: The run object or dictionary to upsert.
            session_id: The session ID this run belongs to.
            user_id: Optional user ID to associate with the run.
            run_index: Optional run index for new runs.

        Raises:
            ValueError: If the run has no run_id.
            Exception: If an error occurs during upsert.
        """
        try:
            runs_table = await self._get_table(table_type="runs", create_table_if_not_found=True)
            if runs_table is None:
                return

            row = build_single_run_row(
                run=run,
                session_id=session_id,
                user_id=user_id,
                run_index=run_index,
            )

            async with self.async_session_factory() as sess, sess.begin():
                # A new run always lands after the session's existing rows. Compute
                # MAX+1 inside the insert so concurrent SQLite writers serialize it.
                next_index = (
                    select(func.coalesce(func.max(runs_table.c.run_index) + 1, 0))
                    .where(runs_table.c.session_id == session_id)
                    .scalar_subquery()
                )
                provided_index = row.get("run_index")
                row["run_index"] = next_index if provided_index is None else func.max(provided_index, next_index)

                stmt = sqlite.insert(runs_table).values(**row)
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
                created_at: int = (await sess.execute(stmt)).scalar_one()
                await self._reopen_metrics_days(sess, [created_at])

        except Exception as e:
            log_error(f"Exception upserting run to runs table: {str(e)}")
            raise e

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
            table = await self._get_table(table_type="runs")
            if table is None:
                return [] if deserialize else ([], 0)

            async with self.async_session_factory() as sess:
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
                count_result = await sess.execute(count_stmt)
                total_count = count_result.scalar() or 0

                if sort_by is not None:
                    stmt = apply_sorting(stmt, table, sort_by, sort_order)
                else:
                    stmt = stmt.order_by(table.c.run_index.asc(), table.c.created_at.asc())

                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = await sess.execute(stmt)
                run_rows = []
                for record in result.fetchall():
                    run_row = dict(record._mapping)
                    if isinstance(run_row.get("run_data"), str):
                        run_row["run_data"] = json.loads(run_row["run_data"])
                    run_rows.append(run_row)

            if not deserialize:
                return run_rows, total_count

            return [deserialize_run(row.get("run_type"), row["run_data"]) for row in run_rows]

        except Exception as e:
            log_error(f"Exception reading from runs table: {str(e)}")
            raise e

    async def _ascrub_run_ids_from_legacy_blob(self, run_ids: List[str], sess: Any, sessions_table: Any) -> bool:
        """Async variant of the legacy-blob scrub. See sqlite.py for rationale.

        Read-modify-write in Python because SQLite lacks JSON1 operators for
        set-difference on a JSON array. Runs inside the caller's transaction.

        Returns True if any legacy blob held one of ``run_ids``.
        """
        if not run_ids or sessions_table is None or "runs" not in sessions_table.c:
            return False
        wanted = set(run_ids)
        scrubbed = False
        result = await sess.execute(
            select(sessions_table.c.session_id, sessions_table.c.runs).where(sessions_table.c.runs.isnot(None))
        )
        rows = result.fetchall()
        for sid, runs_raw in rows:
            if isinstance(runs_raw, str):
                try:
                    runs_list = json.loads(runs_raw)
                except (json.JSONDecodeError, TypeError):
                    continue
            else:
                runs_list = runs_raw
            if not isinstance(runs_list, list):
                continue
            kept = [r for r in runs_list if not (isinstance(r, dict) and r.get("run_id") in wanted)]
            if len(kept) == len(runs_list):
                continue
            await sess.execute(
                sessions_table.update().where(sessions_table.c.session_id == sid).values(runs=json.dumps(kept))
            )
            scrubbed = True
        return scrubbed

    async def delete_run(self, run_id: str) -> bool:
        """Delete a single run from the runs table.

        Args:
            run_id (str): The ID of the run to delete.

        Returns:
            bool: True if the run was removed from the runs table or a legacy blob, False otherwise.
        """
        try:
            table = await self._get_table(table_type="runs")
            sessions_table = await self._get_table(table_type="sessions")
            async with self.async_session_factory() as sess, sess.begin():
                deleted = False
                if table is not None:
                    result = await sess.execute(table.delete().where(table.c.run_id == run_id))
                    deleted = result.rowcount > 0  # type: ignore
                scrubbed = await self._ascrub_run_ids_from_legacy_blob([run_id], sess, sessions_table)
            return deleted or scrubbed

        except Exception as e:
            log_error(f"Error deleting run: {str(e)}")
            raise e

    async def delete_runs(self, run_ids: List[str]) -> None:
        """Delete all given runs from the runs table.

        Args:
            run_ids (List[str]): The IDs of the runs to delete.
        """
        try:
            table = await self._get_table(table_type="runs")
            sessions_table = await self._get_table(table_type="sessions")
            async with self.async_session_factory() as sess, sess.begin():
                if table is not None:
                    result = await sess.execute(table.delete().where(table.c.run_id.in_(run_ids)))
                    log_debug(f"Successfully deleted {result.rowcount} runs")  # type: ignore
                await self._ascrub_run_ids_from_legacy_blob(list(run_ids), sess, sessions_table)

        except Exception as e:
            log_error(f"Error deleting runs: {str(e)}")
            raise e

    # -- Session methods --

    async def reassign_session_owner(self, session_id: str, *, previous_user_id: str, user_id: Optional[str]) -> bool:
        """Transfer only an idle session with the observed owner, without rewriting history."""
        table = await self._get_table(table_type="sessions")
        runs = await self._get_table(table_type="runs")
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
        async with self.async_session_factory() as sess, sess.begin():
            reassigned_session = (await sess.execute(statement)).first()
            if reassigned_session is None:
                return False
            await self._reopen_metrics_days(sess, [reassigned_session.created_at])
            return True

    async def delete_session(self, session_id: str, user_id: Optional[str] = None) -> bool:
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
            table = await self._get_table(table_type="sessions")
            if table is None:
                return False
            runs_table = await self._get_table(table_type="runs")
            transcripts_table = await self._get_table(table_type="transcripts")

            async with self.async_session_factory() as sess, sess.begin():
                delete_stmt = table.delete().where(table.c.session_id == session_id)
                if user_id is not None:
                    delete_stmt = delete_stmt.where(table.c.user_id == user_id)
                result = await sess.execute(delete_stmt)
                if result.rowcount == 0:  # type: ignore
                    log_debug(f"No session found to delete with session_id: {session_id}")
                    return False

                # Also delete the runs belonging to the session
                if runs_table is not None:
                    await sess.execute(runs_table.delete().where(runs_table.c.session_id == session_id))
                # And external-agent transcripts, which also hold the conversation verbatim.
                if transcripts_table is not None:
                    await sess.execute(
                        transcripts_table.delete().where(transcripts_table.c.agno_session_id == session_id)
                    )

                log_debug(f"Successfully deleted session with session_id: {session_id}")

            # Cascade offloaded tool results after the session delete commits.
            await self._cascade_tool_results([session_id])
            # A deleted session's deserialized history must not stay resident.
            self._run_object_cache.drop_session(session_id)
            return True

        except Exception as e:
            log_error(f"Error deleting session: {str(e)}")
            return False

    async def delete_sessions(self, session_ids: List[str], user_id: Optional[str] = None) -> None:
        """Delete all given sessions from the database.
        Can handle multiple session types in the same run.

        Args:
            session_ids (List[str]): The IDs of the sessions to delete.
            user_id (Optional[str]): User ID to filter by. Defaults to None.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = await self._get_table(table_type="sessions")
            if table is None:
                return
            runs_table = await self._get_table(table_type="runs")
            transcripts_table = await self._get_table(table_type="transcripts")

            async with self.async_session_factory() as sess, sess.begin():
                # The ids a user_id-scoped delete is allowed to touch. The
                # cascade below removes stored payloads, which no filter on the
                # sessions table would stop it from doing for another user's
                # session id.
                select_stmt = select(table.c.session_id).where(table.c.session_id.in_(session_ids))
                if user_id is not None:
                    select_stmt = select_stmt.where(table.c.user_id == user_id)
                deletable_ids = [row[0] for row in await sess.execute(select_stmt)]
                # Stored payloads are cascaded only for sessions this delete
                # was allowed to remove. An unscoped delete has no other user
                # to protect, so it also cleans up after a session whose row
                # is already gone.
                cascade_ids = session_ids if user_id is None else deletable_ids

                delete_stmt = table.delete().where(table.c.session_id.in_(deletable_ids))
                result = await sess.execute(delete_stmt)

                # Also delete the runs belonging to the sessions
                if runs_table is not None:
                    runs_delete_stmt = runs_table.delete().where(runs_table.c.session_id.in_(session_ids))
                    if user_id is not None:
                        runs_delete_stmt = runs_delete_stmt.where(runs_table.c.user_id == user_id)
                    await sess.execute(runs_delete_stmt)
                # And external-agent transcripts, which also hold the conversation verbatim.
                if transcripts_table is not None:
                    await sess.execute(
                        transcripts_table.delete().where(transcripts_table.c.agno_session_id.in_(cascade_ids))
                    )

            log_debug(f"Successfully deleted {result.rowcount} sessions")  # type: ignore

            # Cascade offloaded tool results after the session delete commits.
            await self._cascade_tool_results(cascade_ids)
            for deleted_id in cascade_ids:
                self._run_object_cache.drop_session(deleted_id)

        except Exception as e:
            log_error(f"Error deleting sessions: {str(e)}")

    async def _cascade_tool_results(self, session_ids: List[str]) -> None:
        """Cascade result offloading on session delete: read the index rows,
        delete their payloads, then the index rows.

        Best-effort and outside the session delete, so a cascade failure can
        never poison or roll back the delete itself. Payloads are removed by
        the exact (namespace, path) of each index row, through the
        filesystems result stores registered on this db, or from the AgentFS
        table at its defaults when no store registered.
        """
        try:
            table = await self._get_table(table_type="tool_results")
            if table is None:
                return
            async with self.async_session_factory() as sess:
                result = await sess.execute(
                    select(table.c.result_id, table.c.namespace, table.c.path).where(
                        table.c.session_id.in_(session_ids)
                    )
                )
                rows = result.fetchall()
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
                            if await FileSystem(backend=fs.backend, namespace=str(namespace)).adelete(str(path)):
                                removed.add((str(namespace), str(path)))
                        except Exception as e:
                            log_warning(f"Tool-result payload delete failed for {namespace}/{path}: {e}")
            async with self.async_session_factory() as sess, sess.begin():
                if await self._adefault_payload_table_exists(sess):
                    for _, namespace, path in rows:
                        if (str(namespace), str(path)) in removed:
                            continue
                        result = await sess.execute(
                            text(f"DELETE FROM {self._default_payload_table()} WHERE namespace = :ns AND path = :p"),
                            {"ns": str(namespace), "p": str(path)},
                        )
                        if getattr(result, "rowcount", 0):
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
                async with self.async_session_factory() as sess, sess.begin():
                    await sess.execute(table.delete().where(table.c.result_id.in_(result_ids[start : start + 500])))
        except Exception as e:
            log_warning(f"Tool-result cascade on session delete failed: {e}")

    @staticmethod
    def _default_payload_table() -> str:
        return "agno_fs"

    @staticmethod
    async def _adefault_payload_table_exists(sess: Any) -> bool:
        result = await sess.execute(text("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'agno_fs'"))
        return result.first() is not None

    # -- Tool Results (result offloading index) --

    async def upsert_tool_result(self, row: Dict[str, Any]) -> None:
        table = await self._get_table(table_type="tool_results", create_table_if_not_found=True)
        if table is None:
            raise ValueError(f"Could not create table: {self.tool_results_table_name}")
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        stmt = sqlite_insert(table).values(**row)
        update_columns = {key: stmt.excluded[key] for key in row.keys() if key != "result_id"}
        stmt = stmt.on_conflict_do_update(index_elements=["result_id"], set_=update_columns)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.execute(stmt)

    async def get_tool_result(self, result_id: str) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type="tool_results")
        if table is None:
            return None
        async with self.async_session_factory() as sess:
            result = await sess.execute(select(table).where(table.c.result_id == result_id))
            row = result.fetchone()
            return dict(row._mapping) if row is not None else None

    async def get_tool_results_for_session(self, session_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        table = await self._get_table(table_type="tool_results")
        if table is None:
            return []
        stmt = (
            select(table).where(table.c.session_id == session_id).order_by(table.c.created_at.desc(), table.c.result_id)
        )
        if limit is not None:
            stmt = stmt.limit(limit)
        async with self.async_session_factory() as sess:
            result = await sess.execute(stmt)
            return [dict(row._mapping) for row in result.fetchall()]

    async def delete_tool_results(self, result_ids: List[str]) -> int:
        if not result_ids:
            return 0
        table = await self._get_table(table_type="tool_results")
        if table is None:
            return 0
        async with self.async_session_factory() as sess, sess.begin():
            result = await sess.execute(table.delete().where(table.c.result_id.in_(result_ids)))
        return result.rowcount or 0  # type: ignore

    async def get_expired_tool_results(self, now: int) -> List[Dict[str, Any]]:
        table = await self._get_table(table_type="tool_results")
        if table is None:
            return []
        stmt = select(table).where(table.c.expires_at.is_not(None)).where(table.c.expires_at <= now)
        async with self.async_session_factory() as sess:
            result = await sess.execute(stmt)
            return [dict(row._mapping) for row in result.fetchall()]

    async def get_session(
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
            Optional[Union[Session, Dict[str, Any]]]:
                - When deserialize=True: Session object
                - When deserialize=False: Session dictionary

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            table = await self._get_table(table_type="sessions")
            if table is None:
                return None
            runs_table = await self._get_table(table_type="runs")

            async with self.async_session_factory() as sess, sess.begin():
                stmt = select(table).where(table.c.session_id == session_id)

                # Filtering
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)

                result = await sess.execute(stmt)
                row = result.fetchone()
                if row is None:
                    return None

                session_raw = deserialize_session_json_fields(dict(row._mapping))

                # Attach the runs stored in the runs table, merged with any runs still
                # sitting in the legacy `runs` column (so partially-migrated sessions
                # don't silently lose history).
                run_rows: Optional[List[Tuple[str, str]]] = None
                if session_raw is not None:
                    legacy_runs = session_raw.get("runs")
                    if runs_table is not None and runs_limit is not None and not legacy_runs:
                        # Fully migrated: push "most recent N" down to the DB (indexed).
                        session_raw["runs"] = await self._get_session_runs_data(
                            sess=sess, runs_table=runs_table, session_id=session_id, limit=runs_limit
                        )
                    elif (
                        runs_table is not None
                        and not legacy_runs
                        and deserialize
                        and session_raw.get("session_type") == SessionType.AGENT.value
                        and (session_type is None or session_type == SessionType.AGENT)
                    ):
                        # Fully-migrated agent session on the per-turn path: fetch
                        # the rows raw and serve run objects from the cache instead
                        # of rebuilding every run on every read.
                        run_rows = await self._get_session_run_rows(
                            sess=sess, runs_table=runs_table, session_id=session_id
                        )
                        session_raw["runs"] = None
                    elif runs_table is not None:
                        # Full load + merge. Also the un-migrated fallback: the legacy blob
                        # holds the whole history in one column, so "last N" can't be pushed
                        # to SQL — load all, merge, then filter+slice to match the migrated path.
                        runs_data = await self._get_session_runs_data(
                            sess=sess, runs_table=runs_table, session_id=session_id
                        )
                        merged = merge_runs_table_with_legacy_blob(runs_data, legacy_runs)
                        if runs_limit is not None:
                            merged = filter_context_runs(merged)[-runs_limit:]
                        session_raw["runs"] = merged
                    elif runs_limit is not None:
                        # No runs table yet (fully un-migrated): filter+slice the legacy blob.
                        merged = merge_runs_table_with_legacy_blob([], legacy_runs)
                        session_raw["runs"] = filter_context_runs(merged)[-runs_limit:]

                if not session_raw or not deserialize:
                    return session_raw

            if run_rows is not None:
                session_obj = deserialize_session(session_type, session_raw)
                session_obj.runs = self._run_object_cache.runs_from_rows(session_id, run_rows)  # type: ignore[union-attr]
                return session_obj
            return deserialize_session(session_type, session_raw)

        except Exception as e:
            log_debug(f"Exception reading from sessions table: {e}")
            raise e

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
        filter_expr: Optional[Dict[str, Any]] = None,
    ) -> Union[List[Session], Tuple[List[Dict[str, Any]], int]]:
        """
        Get all sessions in the given table. Can filter by user_id and entity_id.

        Pass ``include_runs=False`` to skip attaching each session's run history —
        a large, usually-unnecessary read for list views. The runs are untouched
        in storage; a single ``get_session`` still returns them. Defaults to True
        to preserve existing behavior.
        Args:
            session_type (Optional[SessionType]): The type of session to get.
            user_id (Optional[str]): The ID of the user to filter by.
            component_id (Optional[str]): The ID of the agent / workflow to filter by.
            session_name (Optional[str]): The name of the session to filter by.
            start_timestamp (Optional[int]): The start timestamp to filter by.
            end_timestamp (Optional[int]): The end timestamp to filter by.
            limit (Optional[int]): The maximum number of sessions to return. Defaults to None.
            page (Optional[int]): The page number to return. Defaults to None.
            sort_by (Optional[str]): The field to sort by. Defaults to None.
            sort_order (Optional[str]): The sort order. Defaults to None.
            deserialize (Optional[bool]): Whether to deserialize the sessions. Defaults to True.

        Returns:
            List[Session]:
                - When deserialize=True: List of Session objects matching the criteria.
                - When deserialize=False: List of Session dictionaries matching the criteria.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        from agno.db.session_filters import normalize_session_filter, session_filter_to_sqlalchemy

        filter_expr = normalize_session_filter(filter_expr)
        validate_pagination(limit, page)
        try:
            table = await self._get_table(table_type="sessions")
            if table is None:
                return [] if deserialize else ([], 0)
            runs_table = await self._get_table(table_type="runs")

            async with self.async_session_factory() as sess, sess.begin():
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
                    stmt = stmt.where(table.c.session_data.like(f"%{session_name}%"))
                if session_type is not None:
                    stmt = stmt.where(table.c.session_type == session_type.value)

                # Getting total count
                count_stmt = select(func.count()).select_from(stmt.alias())
                count_result = await sess.execute(count_stmt)
                total_count = count_result.scalar() or 0

                # Sorting
                stmt = apply_sorting(stmt, table, sort_by, sort_order)

                # Paginating
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = await sess.execute(stmt)
                records = result.fetchall()
                if records is None:
                    return [] if deserialize else ([], 0)

                sessions_raw = [deserialize_session_json_fields(dict(record._mapping)) for record in records]

                # Attach the runs stored in the runs table. If a session has no rows in the
                # runs table, fall back to its legacy `runs` column content, if any.
                if include_runs and runs_table is not None and sessions_raw:
                    runs_by_session = await self._get_sessions_runs_data(
                        sess=sess, runs_table=runs_table, session_ids=[s["session_id"] for s in sessions_raw]
                    )
                    for s in sessions_raw:
                        runs_data = runs_by_session.get(s["session_id"], [])
                        s["runs"] = merge_runs_table_with_legacy_blob(runs_data, s.get("runs"))
                elif not include_runs:
                    # List views don't need run history; leave it unattached (storage untouched).
                    for s in sessions_raw:
                        s["runs"] = None

                if not deserialize:
                    return sessions_raw, total_count
                if not sessions_raw:
                    return []

            return deserialize_sessions(session_type, sessions_raw)

        except Exception as e:
            log_debug(f"Exception reading from sessions table: {e}")
            raise e

    async def rename_session(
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
            # Get the current session as a deserialized object
            session = await self.get_session(session_id, session_type, user_id=user_id, deserialize=True)
            if session is None:
                return None

            session = cast(Session, session)
            # Update the session name
            if session.session_data is None:
                session.session_data = {}
            session.session_data["session_name"] = session_name

            # Upsert the updated session back to the database
            return await self.upsert_session(session, deserialize=deserialize)

        except Exception as e:
            log_error(f"Exception renaming session: {str(e)}")
            raise e

    async def upsert_session(
        self, session: Session, deserialize: Optional[bool] = True
    ) -> Optional[Union[Session, Dict[str, Any]]]:
        """
        Insert or update a session in the database.

        Args:
            session (Session): The session data to upsert.
            deserialize (Optional[bool]): Whether to deserialize the session. Defaults to True.

        Returns:
            Optional[Session]:
                - When deserialize=True: Session object
                - When deserialize=False: Session dictionary

        Raises:
            Exception: If an error occurs during upserting.
        """
        try:
            table = await self._get_table(table_type="sessions", create_table_if_not_found=True)
            if table is None:
                return None

            # The JSON columns take the dicts as-is; the engine's json_serializer encodes them
            session_dict = session.to_dict(include_runs=False)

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
            else:
                values = dict(
                    session_type=SessionType.WORKFLOW.value,
                    workflow_id=session_dict.get("workflow_id"),
                    user_id=session_dict.get("user_id"),
                    workflow_data=session_dict.get("workflow_data"),
                    session_data=session_dict.get("session_data"),
                    summary=session_dict.get("summary"),
                    metadata=session_dict.get("metadata"),
                )

            update_values = {k: v for k, v in values.items() if k != "session_type"}
            # The legacy `runs` column is intentionally left untouched here. Runs now
            # live in the runs table; the legacy column stays as a frozen backup and is
            # only reclaimed by the explicit cleanup_legacy_runs_column() helper. Nulling
            # it on write would lose history for sessions not yet migrated to the runs table.

            async with self.async_session_factory() as sess, sess.begin():
                reopen_session_ids = await self._get_metrics_reopen_session_ids(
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
                stmt = sqlite.insert(table).values(
                    session_id=session_dict.get("session_id"),
                    created_at=session_dict.get("created_at") or int(time.time()),
                    updated_at=session_dict.get("created_at") or int(time.time()),
                    **values,
                )
                set_ = dict(updated_at=int(time.time()), **update_values)
                if isinstance(session, AgentSession):
                    # Who the session is shared with changes only through set_session_members and
                    # add_session_member: a save, often of an older copy, keeps the stored member list.
                    set_["metadata"] = agent_session_metadata_on_conflict(table, stmt.excluded["metadata"])
                stmt = stmt.on_conflict_do_update(
                    index_elements=["session_id"],
                    set_=set_,
                    where=(table.c.user_id == session_dict.get("user_id")) | (table.c.user_id.is_(None)),
                )
                stmt = stmt.returning(*table.columns)  # type: ignore
                result = await sess.execute(stmt)
                row = result.fetchone()
                if row is None:
                    return None
                session_raw = deserialize_session_json_fields(dict(row._mapping))
                if session_raw["session_id"] in reopen_session_ids:
                    await self._reopen_metrics_days(sess, [session_raw["created_at"]])

            if not deserialize:
                session_raw["runs"] = [run if isinstance(run, dict) else run.to_dict() for run in session.runs or []]
                return session_raw

            session_raw.pop("runs", None)
            upserted_session = deserialize_session(None, session_raw)
            upserted_session.runs = session.runs  # type: ignore[union-attr]
            return upserted_session

        except Exception as e:
            if is_missing_json_functions(e):
                raise RuntimeError(
                    "Saving an agent session needs SQLite's JSON functions (JSON1), which this SQLite build lacks"
                ) from e
            log_warning(f"Exception upserting into table: {str(e)}")
            raise e

    async def _get_agent_session_access(self, sess: Any, table: Table, session_id: str) -> Optional[Dict[str, Any]]:
        """The owner and metadata of an agent session, read inside the caller's transaction."""
        row = (
            await sess.execute(
                select(table.c.session_id, table.c.user_id, table.c.metadata).where(
                    table.c.session_id == session_id, table.c.session_type == SessionType.AGENT.value
                )
            )
        ).fetchone()
        return dict(row._mapping) if row is not None else None

    async def set_session_members(
        self, session_id: str, members: List[str], *, user_id: Optional[str] = None, is_admin: bool = False
    ) -> Optional[Session]:
        """Set who an agent session is shared with, reading and writing the member list as one locked step.

        Raises ValueError for a missing or unowned session and PermissionError for a caller who may not
        share it. Returns the updated session.
        """
        from agno.session.sharing import shared_metadata

        table = await self._get_table(table_type="sessions")
        if table is None:
            raise ValueError(f"Session {session_id} not found")
        async with self.async_session_factory() as sess, sess.begin():
            # Take SQLite's write lock before reading: no other writer lands between the read and the write.
            await sess.execute(text("BEGIN IMMEDIATE"))
            stored = await self._get_agent_session_access(sess, table, session_id)
            if stored is None:
                raise ValueError(f"Session {session_id} not found")
            metadata = shared_metadata(stored, members, user_id, is_admin)
            await sess.execute(
                update(table)
                .where(table.c.session_id == session_id)
                .values(metadata=metadata, updated_at=int(time.time()))
            )
        return cast(Optional[Session], await self.get_session(session_id=session_id, session_type=SessionType.AGENT))

    async def add_session_member(self, session_id: str, user_id: str) -> bool:
        """Add user_id as a member of an owned agent session, reading and writing the member list as one locked step.

        Returns False, writing nothing, for a missing or unowned session, or when user_id owns it or is a member.
        """
        from agno.session.sharing import joined_metadata

        table = await self._get_table(table_type="sessions")
        if table is None:
            return False
        async with self.async_session_factory() as sess, sess.begin():
            await sess.execute(text("BEGIN IMMEDIATE"))
            metadata = joined_metadata(await self._get_agent_session_access(sess, table, session_id), user_id)
            if metadata is None:
                return False
            await sess.execute(
                update(table)
                .where(table.c.session_id == session_id)
                .values(metadata=metadata, updated_at=int(time.time()))
            )
            return True

    async def append_agent_run_if_absent(
        self, session_id: str, run_dict: Dict[str, Any], user_id: Optional[str] = None
    ) -> Optional[bool]:
        """Append a run to an agent session the caller may run in, unless it is already stored, as one locked step.

        Raises SessionAccessError for a caller who may not run in the session, even when the run is already
        stored. Returns True (appended), False (already stored) or None (no session row, or an unowned one an
        identified caller must claim first).
        """
        from agno.session.sharing import SessionAccessError, can_run_in_session

        sessions_table = await self._get_table(table_type="sessions")
        runs_table = await self._get_table(table_type="runs", create_table_if_not_found=True)
        if sessions_table is None or runs_table is None:
            return None
        row = build_single_run_row(run=run_dict, session_id=session_id, user_id=user_id, run_index=None)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.execute(text("BEGIN IMMEDIATE"))
            stored = await self._get_agent_session_access(sess, sessions_table, session_id)
            if stored is None or (stored["user_id"] is None and user_id is not None):
                return None
            if not can_run_in_session(stored, user_id):
                raise SessionAccessError(f"Session {session_id} belongs to another user")
            # The run lands after the session's existing rows, as in upsert_run.
            next_index = (
                select(func.coalesce(func.max(runs_table.c.run_index) + 1, 0))
                .where(runs_table.c.session_id == session_id)
                .scalar_subquery()
            )
            provided_index = row.get("run_index")
            row["run_index"] = next_index if provided_index is None else func.max(provided_index, next_index)
            inserted = (
                await sess.execute(
                    sqlite.insert(runs_table)
                    .values(**row)
                    .on_conflict_do_nothing(index_elements=["run_id"])
                    .returning(runs_table.c.created_at)
                )
            ).fetchone()
            if inserted is None:
                return False
            await self._reopen_metrics_days(sess, [inserted.created_at])
            return True

    async def upsert_sessions(
        self,
        sessions: List[Session],
        deserialize: Optional[bool] = True,
        preserve_updated_at: bool = False,
    ) -> List[Union[Session, Dict[str, Any]]]:
        """
        Bulk upsert multiple sessions for improved performance on large datasets.

        Args:
            sessions (List[Session]): List of sessions to upsert.
            deserialize (Optional[bool]): Whether to deserialize the sessions. Defaults to True.
            preserve_updated_at (bool): If True, preserve the updated_at from the session object.

        Returns:
            List[Union[Session, Dict[str, Any]]]: List of upserted sessions.

        Raises:
            Exception: If an error occurs during bulk upsert.
        """
        if not sessions:
            return []

        try:
            table = await self._get_table(table_type="sessions", create_table_if_not_found=True)
            if table is None:
                log_info("Sessions table not available, falling back to individual upserts")
                return [
                    result
                    for session in sessions
                    if session is not None
                    for result in [await self.upsert_session(session, deserialize=deserialize)]
                    if result is not None
                ]

            # Group sessions by type for batch processing
            agent_sessions = []
            team_sessions = []
            workflow_sessions = []

            for session in sessions:
                if isinstance(session, AgentSession):
                    agent_sessions.append(session)
                elif isinstance(session, TeamSession):
                    team_sessions.append(session)
                elif isinstance(session, WorkflowSession):
                    workflow_sessions.append(session)

            sessions_by_id_and_user: Dict[Tuple[str, Optional[str]], Session] = {
                (s.session_id, owner_key(s.user_id)): s for s in sessions
            }

            def _attach_runs(session_dict: Dict[str, Any]) -> Dict[str, Any]:
                original_session = sessions_by_id_and_user.get(
                    (session_dict.get("session_id"), owner_key(session_dict.get("user_id")))  # type: ignore[arg-type]
                )
                session_dict["runs"] = [
                    run if isinstance(run, dict) else run.to_dict()
                    for run in (original_session.runs if original_session else None) or []
                ]
                return session_dict

            results: List[Union[Session, Dict[str, Any]]] = []

            async with self.async_session_factory() as sess, sess.begin():
                # Bulk upsert agent sessions
                if agent_sessions:
                    agent_data = []
                    for session in agent_sessions:
                        session_dict = session.to_dict(include_runs=False)
                        # Use preserved updated_at if flag is set and value exists, otherwise use current time
                        updated_at = session_dict.get("updated_at") if preserve_updated_at else int(time.time())
                        agent_data.append(
                            {
                                "session_id": session_dict.get("session_id"),
                                "session_type": SessionType.AGENT.value,
                                "agent_id": session_dict.get("agent_id"),
                                "user_id": session_dict.get("user_id"),
                                "agent_data": session_dict.get("agent_data"),
                                "session_data": session_dict.get("session_data"),
                                "metadata": session_dict.get("metadata"),
                                "summary": session_dict.get("summary"),
                                "created_at": session_dict.get("created_at"),
                                "updated_at": updated_at,
                            }
                        )

                    if agent_data:
                        stmt = sqlite.insert(table)
                        stmt = stmt.on_conflict_do_update(
                            index_elements=["session_id"],
                            set_=dict(
                                agent_id=stmt.excluded.agent_id,
                                user_id=stmt.excluded.user_id,
                                agent_data=stmt.excluded.agent_data,
                                session_data=stmt.excluded.session_data,
                                metadata=stmt.excluded.metadata,
                                summary=stmt.excluded.summary,
                                updated_at=stmt.excluded.updated_at,
                            ),
                            where=(table.c.user_id == stmt.excluded.user_id) | (table.c.user_id.is_(None)),
                        )
                        reopen_session_ids = await self._get_metrics_reopen_session_ids(sess, table, agent_data)
                        await sess.execute(stmt, agent_data)

                        # Fetch the results for agent sessions
                        agent_ids = [session.session_id for session in agent_sessions]
                        select_stmt = select(table).where(table.c.session_id.in_(agent_ids))
                        result = (await sess.execute(select_stmt)).fetchall()
                        # The stored created_at, which a session keeps, of the rows the upsert wrote
                        await self._reopen_metrics_days(
                            sess,
                            [
                                row._mapping["created_at"]
                                for row in result
                                if row._mapping["session_id"] in reopen_session_ids
                                and (row._mapping["session_id"], owner_key(row._mapping["user_id"]))
                                in sessions_by_id_and_user
                            ],
                        )

                        for row in result:
                            submitted = sessions_by_id_and_user.get(
                                (row._mapping["session_id"], owner_key(row._mapping["user_id"]))
                            )
                            if submitted is None:
                                # The conflict update was refused: the row belongs to another user
                                continue
                            session_dict = _attach_runs(deserialize_session_json_fields(dict(row._mapping)))
                            if deserialize:
                                deserialized_agent_session = AgentSession.from_dict(session_dict)
                                if deserialized_agent_session is None:
                                    continue
                                results.append(deserialized_agent_session)
                            else:
                                results.append(session_dict)

                # Bulk upsert team sessions
                if team_sessions:
                    team_data = []
                    for session in team_sessions:
                        session_dict = session.to_dict(include_runs=False)
                        # Use preserved updated_at if flag is set and value exists, otherwise use current time
                        updated_at = session_dict.get("updated_at") if preserve_updated_at else int(time.time())
                        team_data.append(
                            {
                                "session_id": session_dict.get("session_id"),
                                "session_type": SessionType.TEAM.value,
                                "team_id": session_dict.get("team_id"),
                                "user_id": session_dict.get("user_id"),
                                "summary": session_dict.get("summary"),
                                "created_at": session_dict.get("created_at"),
                                "updated_at": updated_at,
                                "team_data": session_dict.get("team_data"),
                                "session_data": session_dict.get("session_data"),
                                "metadata": session_dict.get("metadata"),
                            }
                        )

                    if team_data:
                        stmt = sqlite.insert(table)
                        stmt = stmt.on_conflict_do_update(
                            index_elements=["session_id"],
                            set_=dict(
                                team_id=stmt.excluded.team_id,
                                user_id=stmt.excluded.user_id,
                                team_data=stmt.excluded.team_data,
                                session_data=stmt.excluded.session_data,
                                metadata=stmt.excluded.metadata,
                                summary=stmt.excluded.summary,
                                updated_at=stmt.excluded.updated_at,
                            ),
                            where=(table.c.user_id == stmt.excluded.user_id) | (table.c.user_id.is_(None)),
                        )
                        reopen_session_ids = await self._get_metrics_reopen_session_ids(sess, table, team_data)
                        await sess.execute(stmt, team_data)

                        # Fetch the results for team sessions
                        team_ids = [session.session_id for session in team_sessions]
                        select_stmt = select(table).where(table.c.session_id.in_(team_ids))
                        result = (await sess.execute(select_stmt)).fetchall()
                        # The stored created_at, which a session keeps, of the rows the upsert wrote
                        await self._reopen_metrics_days(
                            sess,
                            [
                                row._mapping["created_at"]
                                for row in result
                                if row._mapping["session_id"] in reopen_session_ids
                                and (row._mapping["session_id"], owner_key(row._mapping["user_id"]))
                                in sessions_by_id_and_user
                            ],
                        )

                        for row in result:
                            submitted = sessions_by_id_and_user.get(
                                (row._mapping["session_id"], owner_key(row._mapping["user_id"]))
                            )
                            if submitted is None:
                                # The conflict update was refused: the row belongs to another user
                                continue
                            session_dict = _attach_runs(deserialize_session_json_fields(dict(row._mapping)))
                            if deserialize:
                                deserialized_team_session = TeamSession.from_dict(session_dict)
                                if deserialized_team_session is None:
                                    continue
                                results.append(deserialized_team_session)
                            else:
                                results.append(session_dict)

                # Bulk upsert workflow sessions
                if workflow_sessions:
                    workflow_data = []
                    for session in workflow_sessions:
                        session_dict = session.to_dict(include_runs=False)
                        # Use preserved updated_at if flag is set and value exists, otherwise use current time
                        updated_at = session_dict.get("updated_at") if preserve_updated_at else int(time.time())
                        workflow_data.append(
                            {
                                "session_id": session_dict.get("session_id"),
                                "session_type": SessionType.WORKFLOW.value,
                                "workflow_id": session_dict.get("workflow_id"),
                                "user_id": session_dict.get("user_id"),
                                "summary": session_dict.get("summary"),
                                "created_at": session_dict.get("created_at"),
                                "updated_at": updated_at,
                                "workflow_data": session_dict.get("workflow_data"),
                                "session_data": session_dict.get("session_data"),
                                "metadata": session_dict.get("metadata"),
                            }
                        )

                    if workflow_data:
                        stmt = sqlite.insert(table)
                        stmt = stmt.on_conflict_do_update(
                            index_elements=["session_id"],
                            set_=dict(
                                workflow_id=stmt.excluded.workflow_id,
                                user_id=stmt.excluded.user_id,
                                workflow_data=stmt.excluded.workflow_data,
                                session_data=stmt.excluded.session_data,
                                metadata=stmt.excluded.metadata,
                                summary=stmt.excluded.summary,
                                updated_at=stmt.excluded.updated_at,
                            ),
                            where=(table.c.user_id == stmt.excluded.user_id) | (table.c.user_id.is_(None)),
                        )
                        reopen_session_ids = await self._get_metrics_reopen_session_ids(sess, table, workflow_data)
                        await sess.execute(stmt, workflow_data)

                        # Fetch the results for workflow sessions
                        workflow_ids = [session.session_id for session in workflow_sessions]
                        select_stmt = select(table).where(table.c.session_id.in_(workflow_ids))
                        result = (await sess.execute(select_stmt)).fetchall()
                        # The stored created_at, which a session keeps, of the rows the upsert wrote
                        await self._reopen_metrics_days(
                            sess,
                            [
                                row._mapping["created_at"]
                                for row in result
                                if row._mapping["session_id"] in reopen_session_ids
                                and (row._mapping["session_id"], owner_key(row._mapping["user_id"]))
                                in sessions_by_id_and_user
                            ],
                        )

                        for row in result:
                            submitted = sessions_by_id_and_user.get(
                                (row._mapping["session_id"], owner_key(row._mapping["user_id"]))
                            )
                            if submitted is None:
                                # The conflict update was refused: the row belongs to another user
                                continue
                            session_dict = _attach_runs(deserialize_session_json_fields(dict(row._mapping)))
                            if deserialize:
                                deserialized_workflow_session = WorkflowSession.from_dict(session_dict)
                                if deserialized_workflow_session is None:
                                    continue
                                results.append(deserialized_workflow_session)
                            else:
                                results.append(session_dict)

            return results

        except Exception as e:
            log_error(f"Exception during bulk session upsert, falling back to individual upserts: {str(e)}")
            # Fallback to individual upserts
            return [
                result
                for session in sessions
                if session is not None
                for result in [await self.upsert_session(session, deserialize=deserialize)]
                if result is not None
            ]

    # -- Memory methods --

    async def delete_user_memory(self, memory_id: str, user_id: Optional[str] = None):
        """Delete a user memory from the database.

        Args:
            memory_id (str): The ID of the memory to delete.
            user_id (Optional[str]): The user ID to filter by. Defaults to None.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = await self._get_table(table_type="memories")
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                delete_stmt = table.delete().where(table.c.memory_id == memory_id)
                if user_id is not None:
                    delete_stmt = delete_stmt.where(table.c.user_id == user_id)
                result = await sess.execute(delete_stmt)

                success = result.rowcount > 0  # type: ignore
                if success:
                    log_debug(f"Successfully deleted user memory id: {memory_id}")
                else:
                    log_debug(f"No user memory found with id: {memory_id}")

        except Exception as e:
            log_error(f"Error deleting user memory: {str(e)}")
            raise e

    async def delete_user_memories(self, memory_ids: List[str], user_id: Optional[str] = None) -> None:
        """Delete user memories from the database.

        Args:
            memory_ids (List[str]): The IDs of the memories to delete.
            user_id (Optional[str]): The user ID to filter by. Defaults to None.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = await self._get_table(table_type="memories")
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                delete_stmt = table.delete().where(table.c.memory_id.in_(memory_ids))
                if user_id is not None:
                    delete_stmt = delete_stmt.where(table.c.user_id == user_id)
                result = await sess.execute(delete_stmt)
                if result.rowcount == 0:  # type: ignore
                    log_debug(f"No user memories found with ids: {memory_ids}")

        except Exception as e:
            log_error(f"Error deleting user memories: {str(e)}")
            raise e

    async def get_all_memory_topics(self, user_id: Optional[str] = None) -> List[str]:
        """Get all memory topics from the database.

        Args:
            user_id (Optional[str]): The ID of the user to filter by.

        Returns:
            List[str]: List of memory topics.
        """
        try:
            table = await self._get_table(table_type="memories")
            if table is None:
                return []

            async with self.async_session_factory() as sess, sess.begin():
                stmt = select(table.c.topics).where(table.c.topics.is_not(None))
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                rows = (await sess.execute(stmt)).fetchall()

                topics_set: set = set()
                for row in rows:
                    raw = row[0]
                    if not raw:
                        continue
                    if isinstance(raw, str):
                        try:
                            raw = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                    if isinstance(raw, list):
                        topics_set.update(raw)
                return list(topics_set)

        except Exception as e:
            log_debug(f"Exception reading from memory table: {e}")
            raise e

    async def get_user_memory(
        self,
        memory_id: str,
        deserialize: Optional[bool] = True,
        user_id: Optional[str] = None,
    ) -> Optional[Union[UserMemory, Dict[str, Any]]]:
        """Get a memory from the database.

        Args:
            memory_id (str): The ID of the memory to get.
            deserialize (Optional[bool]): Whether to deserialize the memory. Defaults to True.
            user_id (Optional[str]): The user ID to filter by. Defaults to None.

        Returns:
            Optional[Union[UserMemory, Dict[str, Any]]]:
                - When deserialize=True: UserMemory object
                - When deserialize=False: Memory dictionary

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            table = await self._get_table(table_type="memories")
            if table is None:
                return None

            async with self.async_session_factory() as sess, sess.begin():
                stmt = select(table).where(table.c.memory_id == memory_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = (await sess.execute(stmt)).fetchone()
                if result is None:
                    return None

                memory_raw = dict(result._mapping)
                if not memory_raw or not deserialize:
                    return memory_raw

            return UserMemory.from_dict(memory_raw)

        except Exception as e:
            log_debug(f"Exception reading from memorytable: {e}")
            raise e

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
                - When deserialize=False: List of UserMemory dictionaries and total count

        Raises:
            Exception: If an error occurs during retrieval.
        """
        validate_pagination(limit, page)
        try:
            table = await self._get_table(table_type="memories")
            if table is None:
                return [] if deserialize else ([], 0)

            async with self.async_session_factory() as sess, sess.begin():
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
                    stmt = stmt.where(table.c.memory.ilike(f"%{search_content}%"))

                # Get total count after applying filtering
                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = (await sess.execute(count_stmt)).scalar() or 0

                # Sorting
                stmt = apply_sorting(stmt, table, sort_by, sort_order)
                # Paginating
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = (await sess.execute(stmt)).fetchall()
                if not result:
                    return [] if deserialize else ([], 0)

                memories_raw = [dict(record._mapping) for record in result]

                if not deserialize:
                    return memories_raw, total_count

            return [UserMemory.from_dict(record) for record in memories_raw]

        except Exception as e:
            log_error(f"Error reading from memory table: {str(e)}")
            raise e

    async def get_user_memory_stats(
        self,
        limit: Optional[int] = None,
        page: Optional[int] = None,
        user_id: Optional[str] = None,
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
            table = await self._get_table(table_type="memories")
            if table is None:
                return [], 0

            async with self.async_session_factory() as sess, sess.begin():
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
                total_count = (await sess.execute(count_stmt)).scalar() or 0

                # Pagination
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = (await sess.execute(stmt)).fetchall()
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
            log_error(f"Error getting user memory stats: {str(e)}")
            raise e

    async def upsert_user_memory(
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
            table = await self._get_table(table_type="memories")
            if table is None:
                return None

            if memory.memory_id is None:
                memory.memory_id = str(uuid4())

            current_time = int(time.time())

            async with self.async_session_factory() as sess:
                async with sess.begin():
                    stmt = sqlite.insert(table).values(
                        user_id=memory.user_id,
                        agent_id=memory.agent_id,
                        team_id=memory.team_id,
                        memory_id=memory.memory_id,
                        memory=memory.memory,
                        topics=memory.topics,
                        input=memory.input,
                        feedback=memory.feedback,
                        created_at=memory.created_at,
                        updated_at=memory.created_at,
                    )
                    stmt = stmt.on_conflict_do_update(  # type: ignore
                        index_elements=["memory_id"],
                        set_=dict(
                            memory=memory.memory,
                            topics=memory.topics,
                            input=memory.input,
                            agent_id=memory.agent_id,
                            team_id=memory.team_id,
                            feedback=memory.feedback,
                            updated_at=current_time,
                            # Preserve created_at on update - don't overwrite existing value
                            created_at=table.c.created_at,
                        ),
                    ).returning(table)

                    result = await sess.execute(stmt)
                    row = result.fetchone()

                if row is None:
                    return None

            memory_raw = dict(row._mapping)
            if not memory_raw or not deserialize:
                return memory_raw

            return UserMemory.from_dict(memory_raw)

        except Exception as e:
            log_error(f"Error upserting user memory: {str(e)}")
            raise e

    async def upsert_memories(
        self,
        memories: List[UserMemory],
        deserialize: Optional[bool] = True,
        preserve_updated_at: bool = False,
    ) -> List[Union[UserMemory, Dict[str, Any]]]:
        """
        Bulk upsert multiple user memories for improved performance on large datasets.

        Args:
            memories (List[UserMemory]): List of memories to upsert.
            deserialize (Optional[bool]): Whether to deserialize the memories. Defaults to True.

        Returns:
            List[Union[UserMemory, Dict[str, Any]]]: List of upserted memories.

        Raises:
            Exception: If an error occurs during bulk upsert.
        """
        if not memories:
            return []

        try:
            table = await self._get_table(table_type="memories")
            if table is None:
                log_info("Memories table not available, falling back to individual upserts")
                return [
                    result
                    for memory in memories
                    if memory is not None
                    for result in [await self.upsert_user_memory(memory, deserialize=deserialize)]
                    if result is not None
                ]
            # Prepare bulk data
            bulk_data = []
            current_time = int(time.time())

            for memory in memories:
                if memory.memory_id is None:
                    memory.memory_id = str(uuid4())

                # Use preserved updated_at if flag is set and value exists, otherwise use current time
                updated_at = memory.updated_at if preserve_updated_at else current_time

                bulk_data.append(
                    {
                        "user_id": memory.user_id,
                        "agent_id": memory.agent_id,
                        "team_id": memory.team_id,
                        "memory_id": memory.memory_id,
                        "memory": memory.memory,
                        "topics": memory.topics,
                        "input": memory.input,
                        "feedback": memory.feedback,
                        "created_at": memory.created_at,
                        "updated_at": updated_at,
                    }
                )

            results: List[Union[UserMemory, Dict[str, Any]]] = []

            async with self.async_session_factory() as sess, sess.begin():
                # Bulk upsert memories using SQLite ON CONFLICT DO UPDATE
                stmt = sqlite.insert(table)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["memory_id"],
                    set_=dict(
                        memory=stmt.excluded.memory,
                        topics=stmt.excluded.topics,
                        input=stmt.excluded.input,
                        agent_id=stmt.excluded.agent_id,
                        team_id=stmt.excluded.team_id,
                        feedback=stmt.excluded.feedback,
                        updated_at=stmt.excluded.updated_at,
                        # Preserve created_at on update
                        created_at=table.c.created_at,
                    ),
                )
                await sess.execute(stmt, bulk_data)

                # Fetch results
                memory_ids = [memory.memory_id for memory in memories if memory.memory_id]
                select_stmt = select(table).where(table.c.memory_id.in_(memory_ids))
                result = (await sess.execute(select_stmt)).fetchall()

                for row in result:
                    memory_dict = dict(row._mapping)
                    if deserialize:
                        results.append(UserMemory.from_dict(memory_dict))
                    else:
                        results.append(memory_dict)

            return results

        except Exception as e:
            log_error(f"Exception during bulk memory upsert, falling back to individual upserts: {str(e)}")

            # Fallback to individual upserts
            return [
                result
                for memory in memories
                if memory is not None
                for result in [await self.upsert_user_memory(memory, deserialize=deserialize)]
                if result is not None
            ]

    async def clear_memories(self) -> None:
        """Delete all memories from the database.

        Raises:
            Exception: If an error occurs during deletion.
        """
        try:
            table = await self._get_table(table_type="memories")
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                await sess.execute(table.delete())

        except Exception as e:
            from agno.utils.log import log_warning

            log_warning(f"Exception deleting all memories: {str(e)}")
            raise e

    # -- Metrics methods --
    async def _reopen_metrics_days(self, sess: Any, created_ats: Sequence[Optional[int]]) -> None:
        """Reopen the metrics of each day a write changed, in the write's transaction, so the next calculation
        rebuilds it. A day it could not reopen is retried by the next write.

        Args:
            sess (Any): The session of the write.
            created_ats (Sequence[Optional[int]]): The stored created_at of each run or session the write changed.
        """
        days = {
            day for created_at in created_ats if (day := metrics_day_to_reopen(created_at)) is not None
        } | self._metrics_days_not_reopened
        if not days:
            return
        # No savepoint: SQLite rolls back only the statement that failed, and the write's transaction goes on
        try:
            # Looked up only when a day reopens, the table loaded on the write's own connection: a lookup
            # through another session would not run in the write's transaction. None when no day was calculated yet
            aggregate_metrics_table = self._get_cached_table("aggregate_metrics", self.aggregate_metrics_table_name)
            if aggregate_metrics_table is None:
                if not await ais_table_available(session=sess, table_name=self.aggregate_metrics_table_name):
                    self._metrics_days_not_reopened.clear()
                    return
                if not await ais_valid_table(
                    db_engine=self.db_engine,
                    table_name=self.aggregate_metrics_table_name,
                    table_type="aggregate_metrics",
                ):
                    raise table_schema_mismatch_error(self.aggregate_metrics_table_name, table_type="aggregate_metrics")

                def load_table(sync_session: Any) -> Table:
                    return Table(
                        self.aggregate_metrics_table_name, self.metadata, autoload_with=sync_session.connection()
                    )

                async with self._resolve_lock_async:
                    aggregate_metrics_table = await sess.run_sync(load_table)
                    self._store_resolved_table(
                        "aggregate_metrics", self.aggregate_metrics_table_name, aggregate_metrics_table
                    )
            for day in days:
                await areopen_metrics_day(session=sess, table=aggregate_metrics_table, day=day)
            self._metrics_days_not_reopened.difference_update(days)
        except Exception as e:
            self._metrics_days_not_reopened.update(days)
            log_warning(
                f"Could not reopen the metrics of {', '.join(str(day) for day in days)}: {database_error_message(e)}"
            )

    async def _get_metrics_reopen_session_ids(
        self, sess: Any, table: Table, session_records: List[Dict[str, Any]]
    ) -> Set[str]:
        """Get the id of each session the given rows add, move to another owner or component, or give other
        compaction metrics."""
        written_session_ids = [record["session_id"] for record in session_records]
        stored_stmt = select(
            table.c.session_id,
            table.c.user_id,
            table.c.agent_id,
            table.c.team_id,
            table.c.workflow_id,
            table.c.created_at,
            table.c.session_data["compaction_metrics"].label("compaction_metrics"),
        ).where(table.c.session_id.in_(written_session_ids))
        stored_sessions_result = await sess.execute(stored_stmt)
        stored_sessions: Dict[str, Any] = {row.session_id: row for row in stored_sessions_result.fetchall()}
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

    async def _get_table_on_first_use(self, table_type: str, table_name: str) -> Optional[Table]:
        """Create a table on first use, or resolve it if another process created it concurrently."""
        try:
            return await self._get_table(table_type=table_type, create_table_if_not_found=True)
        except Exception as exc:
            # Another process may have completed the first-time DDL meanwhile.
            if "already exists" not in str(getattr(exc, "orig", exc)) or not await self.table_exists(table_name):
                raise
            self._invalidate_table_cache(table_name)
            return await self._get_table(table_type=table_type)

    async def _get_metrics_refresh_row(self, refreshes_table: Table) -> Tuple[Optional[Dict[str, Any]], int]:
        """Get the row of the metrics refreshes table, and the locked_at at or before which its lock is stale."""
        # Every process using the database file shares this machine's clock
        stale_lock_threshold = int(time.time()) - METRICS_LOCK_SECONDS
        async with self.async_session_factory() as sess:
            result = await sess.execute(select(refreshes_table).where(refreshes_table.c.id == METRICS_REFRESH_ID))
            row = result.mappings().first()
        if row is None:
            # Before the first refresh there is no lock to judge stale
            return None, 0
        return dict(row), stale_lock_threshold

    async def _claim_metrics_refresh(self, refreshes_table: Table, worker_id: str) -> Optional[Dict[str, Any]]:
        """Claim the row of the metrics refreshes table, so one process calculates metrics at a time.

        Args:
            refreshes_table (Table): The metrics refreshes table.
            worker_id (str): The id of this calculation, which heartbeats and releases the claim.

        Returns:
            Optional[Dict[str, Any]]: The claimed row, with when the last calculation finished and its fingerprint.
                None when another process holds it.
        """
        # Every process using the database file shares this machine's clock
        now = int(time.time())
        try:
            async with self.async_session_factory() as sess, sess.begin():
                # One statement, so two processes never both find the row free
                stmt = sqlite.insert(refreshes_table).values(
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
                row = (await sess.execute(stmt)).fetchone()
                return dict(row._mapping) if row is not None else None
        except OperationalError as exc:
            # The holder's calculation keeps the database locked while it writes a day, so this returns once the busy
            # timeout ends instead of raising
            if not is_lock_not_available(exc):
                raise
            return None

    async def _mark_metrics_refresh_rebuild(self, refreshes_table: Table) -> bool:
        """Write a mark no fingerprint equals on the row of the metrics refreshes table, so the next calculation
        rebuilds yesterday and today. False when a calculation kept the database locked through every try."""
        for _ in range(3):
            try:
                async with self.async_session_factory() as sess, sess.begin():
                    # A calculation keeps the database locked while it writes a day, and lets it go between days
                    await sess.execute(
                        update(refreshes_table)
                        .where(refreshes_table.c.id == METRICS_REFRESH_ID)
                        .values(fingerprint=["rebuild", uuid4().hex])
                    )
                return True
            except OperationalError as exc:
                if not is_lock_not_available(exc):
                    raise
        return False

    async def _heartbeat_metrics_refresh(self, sess: Any, refreshes_table: Table, worker_id: str) -> bool:
        """Refresh locked_at for this worker's metrics refresh. False when another process took it over."""
        result = await sess.execute(
            update(refreshes_table)
            .where(refreshes_table.c.id == METRICS_REFRESH_ID, refreshes_table.c.locked_by == worker_id)
            .values(locked_at=int(time.time()))
        )
        return result.rowcount > 0

    async def _release_metrics_refresh(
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
            values.update(status="completed", error=None, finished_at=int(time.time()))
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
            async with self.async_session_factory() as sess, sess.begin():
                if worker_id is None:
                    # Before any refresh there is no row to update
                    await sess.execute(
                        sqlite.insert(refreshes_table)
                        .values(id=METRICS_REFRESH_ID, started_at=int(time.time()), status="failed", error=error)
                        .on_conflict_do_update(
                            index_elements=["id"], set_=values, where=refreshes_table.c.locked_by.is_(None)
                        )
                    )
                else:
                    await sess.execute(
                        update(refreshes_table)
                        .where(refreshes_table.c.id == METRICS_REFRESH_ID, refreshes_table.c.locked_by == worker_id)
                        .values(**values)
                    )
        except Exception as e:
            log_debug(f"Error releasing metrics refresh: {e}")

    async def _get_metrics_fingerprint(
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
            count, total_updated_at, latest_updated_at = (
                await sess.execute(
                    select(
                        func.count(), func.sum(source_table.c.updated_at), func.max(source_table.c.updated_at)
                    ).where(source_table.c.created_at >= start_timestamp)
                )
            ).one()
            if latest_updated_at is not None and latest_updated_at >= current_time:
                return None
            fingerprint.extend([count, int(total_updated_at or 0)])
        return fingerprint

    async def _get_metrics_dates_to_calculate(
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
        async with self.async_session_factory() as sess:
            fingerprint = await self._get_metrics_fingerprint(sess, sessions_table, runs_table, yesterday)
            first_calculation = refresh_row["finished_at"] is None
            # Yesterday and today, when their sessions or runs changed since the last calculation
            if first_calculation or fingerprint is None or fingerprint != refresh_row["fingerprint"]:
                dates_to_process.update([yesterday, today])

            # Every earlier day still open: not yet completed, or reopened by a write since
            open_days_result = await sess.execute(
                select(aggregate_metrics_table.c.date).where(
                    aggregate_metrics_table.c.aggregation_period == "daily",
                    aggregate_metrics_table.c.user_id == "",
                    aggregate_metrics_table.c.completed.is_(False),
                    aggregate_metrics_table.c.date < yesterday,
                )
            )
            dates_to_process.update(open_days_result.scalars().all())
            # Every earlier day from the day before the last calculation finished, whose writes reopened nothing while
            # it was yesterday or today
            if not first_calculation:
                dates_to_process.update(metrics_days_since_last_calculation(refresh_row["finished_at"], yesterday))

            # Until a first calculation has finished, every day with a session or a run not yet completed; with
            # rebuild_from, every day with one from that date on. Only days with data, so one session dated long ago
            # never builds every empty day since
            if first_calculation or rebuild_from is not None:
                # Integer division, since SQLite has floor() only in builds compiled with its math functions
                day_stmts = [
                    select((source_table.c.created_at // 86400).label("day")).distinct()
                    for source_table in [sessions_table, runs_table]
                    if source_table is not None
                ]
                completed_days: Set[date] = set()
                if first_calculation:
                    completed_days_result = await sess.execute(
                        select(aggregate_metrics_table.c.date).where(
                            aggregate_metrics_table.c.aggregation_period == "daily",
                            aggregate_metrics_table.c.user_id == "",
                            aggregate_metrics_table.c.completed.is_(True),
                        )
                    )
                    completed_days = set(completed_days_result.scalars().all())
                for (day,) in (await sess.execute(union(*day_stmts))).fetchall():
                    data_date = date(1970, 1, 1) + timedelta(days=int(cast(Any, day)))
                    # A rebuild takes every day with data from its first day, completed or not
                    rebuilt = rebuild_from is not None and data_date >= rebuild_from
                    if data_date <= today and (rebuilt or (first_calculation and data_date not in completed_days)):
                        dates_to_process.add(data_date)

        return sorted(dates_to_process), fingerprint

    async def _get_open_metrics_months(self, aggregate_metrics_table: Table) -> List[date]:
        """Get the first day of every month before the current one whose month row is still open: not completed yet,
        or reopened by a day a calculation rebuilt before it stopped."""
        current_month = datetime.now(timezone.utc).date().replace(day=1)
        async with self.async_session_factory() as sess:
            result = await sess.execute(
                select(aggregate_metrics_table.c.date).where(
                    aggregate_metrics_table.c.aggregation_period == "monthly",
                    aggregate_metrics_table.c.user_id == "",
                    aggregate_metrics_table.c.completed.is_(False),
                    aggregate_metrics_table.c.date < current_month,
                )
            )
            return list(result.scalars().all())

    async def _get_metrics_parent_runs(
        self, sess: Any, runs_table: Table, parent_run_ids: List[str]
    ) -> List[Dict[str, Any]]:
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
                parents_result = await sess.execute(parents_stmt)
                parent_runs.extend(dict(record._mapping) for record in parents_result.fetchall())
            parent_run_ids = sorted(
                {run["parent_run_id"] for run in parent_runs if run.get("parent_run_id")} - seen_run_ids
            )
        return parent_runs

    async def _write_aggregate_metrics_rows(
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
        # SQLite steps rows as they are fetched, so a period of many users is read a batch at a time and never holds
        # the event loop
        stored_rows_result = await sess.stream(
            select(aggregate_metrics_table).where(
                aggregate_metrics_table.c.aggregation_period == period, aggregate_metrics_table.c.date == period_date
            )
        )
        stored_rows: List[Dict[str, Any]] = []
        while True:
            batch = await stored_rows_result.fetchmany(METRICS_BATCH_SIZE)
            if not batch:
                break
            stored_rows.extend(dict(record._mapping) for record in batch)
        everyone_row, changed_rows, stale_user_ids = aggregate_metrics_rows_to_write(
            aggregate_metrics_rows, stored_rows, rows_changed
        )
        for start in range(0, len(stale_user_ids), METRICS_IN_LIST_LIMIT):
            await sess.execute(
                aggregate_metrics_table.delete().where(
                    aggregate_metrics_table.c.aggregation_period == period,
                    aggregate_metrics_table.c.date == period_date,
                    aggregate_metrics_table.c.user_id.in_(stale_user_ids[start : start + METRICS_IN_LIST_LIMIT]),
                )
            )
        # Written a batch at a time, so binding a period of many users never holds the event loop
        for start in range(0, len(changed_rows), METRICS_BATCH_SIZE):
            await abulk_upsert_aggregate_metrics_rows(
                session=sess,
                table=aggregate_metrics_table,
                aggregate_metrics_rows=changed_rows[start : start + METRICS_BATCH_SIZE],
            )
        if everyone_row is not None:
            await aupsert_aggregate_metrics_row(
                session=sess,
                table=aggregate_metrics_table,
                aggregate_metrics_row=everyone_row,
                read_version=read_version,
            )

    async def _calculate_date_metrics(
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
        async with self.async_session_factory() as sess, sess.begin():
            # Read before the day's runs, so a run written while they are read moves it
            read_version = (
                await sess.execute(
                    select(aggregate_metrics_table.c.version).where(
                        aggregate_metrics_table.c.aggregation_period == "daily",
                        aggregate_metrics_table.c.date == date_to_process,
                        aggregate_metrics_table.c.user_id == "",
                    )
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
                func.json_extract(sessions_table.c.session_data, "$.compaction_metrics").label("compaction_metrics"),
            ).where(sessions_table.c.created_at >= start_timestamp, sessions_table.c.created_at < end_timestamp)
            sessions_result = await sess.execute(sessions_stmt)
            sessions = [dict(record._mapping) for record in sessions_result.fetchall()]

            runs: List[Dict[str, Any]] = []
            stored_run_ids: Set[str] = set()
            if runs_table is not None:
                run_rows = (
                    await sess.execute(build_component_metrics_runs_query(runs_table, start_timestamp, end_timestamp))
                ).fetchall()
                for start in range(0, len(run_rows), METRICS_BATCH_SIZE):
                    # Checked between batches too, so a stop never waits for the whole of a large day
                    if should_stop is not None and should_stop():
                        return False
                    runs.extend(
                        build_component_metrics_run(record) for record in run_rows[start : start + METRICS_BATCH_SIZE]
                    )
                    await asyncio.sleep(0)  # yield control between batches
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
                    stored_ids_result = await sess.execute(stored_stmt)
                    stored_run_ids.update(record.run_id for record in stored_ids_result.fetchall())

                # A remote member's run after midnight is named by its team's run of the day before
                team_session_ids = sorted(metrics_remote_member_team_session_ids(runs))
                for start in range(0, len(team_session_ids), METRICS_IN_LIST_LIMIT):
                    team_runs_stmt = build_component_metrics_runs_query(
                        runs_table, start_timestamp - 86400, start_timestamp
                    ).where(runs_table.c.session_id.in_(team_session_ids[start : start + METRICS_IN_LIST_LIMIT]))
                    # SQLite steps rows as they are fetched, so many team runs are read a batch at a time and never
                    # hold the event loop
                    team_runs_result = await sess.stream(team_runs_stmt)
                    team_runs: List[Dict[str, Any]] = []
                    while True:
                        batch = await team_runs_result.fetchmany(METRICS_BATCH_SIZE)
                        if not batch:
                            break
                        team_runs.extend(build_component_metrics_run(record) for record in batch)
                    parent_runs.extend(team_runs)
                    parent_run_ids.extend(run["parent_run_id"] for run in team_runs if run.get("parent_run_id"))

                parent_runs.extend(await self._get_metrics_parent_runs(sess, runs_table, parent_run_ids))

            # SQLite steps rows as they are fetched, so a day of many rows is read a batch at a time and never holds
            # the event loop
            stored_rows_result = await sess.stream(
                select(table).where(table.c.aggregation_period == "daily", table.c.date == date_to_process)
            )
            stored_rows: List[Dict[str, Any]] = []
            while True:
                batch = await stored_rows_result.fetchmany(METRICS_BATCH_SIZE)
                if not batch:
                    break
                stored_rows.extend(dict(record._mapping) for record in batch)

            def build_day_rows() -> Tuple[
                List[Dict[str, Any]], List[Tuple[str, str, str, str, str]], List[Dict[str, Any]]
            ]:
                records = calculate_date_component_metrics(date_to_process, sessions, runs, stored_run_ids, parent_runs)
                changed_rows, stale_keys = component_metrics_rows_to_write(records, stored_rows)
                aggregate_metrics_rows = build_aggregate_metrics_rows(
                    records, "daily", date_to_process, metrics_day_completed(date_to_process)
                )
                return changed_rows, stale_keys, aggregate_metrics_rows

            # Added up in a thread, so a day of many runs never holds the event loop
            changed_rows, stale_keys, aggregate_metrics_rows = await asyncio.to_thread(build_day_rows)

            # Checked in the transaction of the rows, so a process whose lock went stale never overwrites the rows of
            # the process that took the refresh over
            if not await self._heartbeat_metrics_refresh(sess, refreshes_table, worker_id):
                return False
            for start in range(0, len(stale_keys), METRICS_STALE_KEYS_LIMIT):
                await sess.execute(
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
            # Written a batch at a time, so binding a day of many rows never holds the event loop
            for start in range(0, len(changed_rows), METRICS_BATCH_SIZE):
                await abulk_upsert_component_metrics(
                    session=sess,
                    table=table,
                    component_metrics_records=changed_rows[start : start + METRICS_BATCH_SIZE],
                )

            # Written last, in the day's transaction, so its version never moves without the rows it tells of
            await self._write_aggregate_metrics_rows(
                sess,
                aggregate_metrics_table,
                aggregate_metrics_rows,
                rows_changed=bool(changed_rows or stale_keys),
                read_version=read_version,
            )
            if changed_rows or stale_keys:
                # Reopened with the day, so a calculation that stops before its months leaves the month for the next
                await areopen_metrics_month(
                    session=sess, table=aggregate_metrics_table, month_start=date_to_process.replace(day=1)
                )
            return True

    async def _calculate_month_metrics(
        self, table: Table, aggregate_metrics_table: Table, month_start: date, refreshes_table: Table, worker_id: str
    ) -> bool:
        """Rebuild the month rows of the aggregate metrics table from the component metrics rows of the month's days, in
        one transaction. False when another process took the refresh over, and nothing was written."""
        async with self.async_session_factory() as sess, sess.begin():
            read_version = (
                await sess.execute(
                    select(aggregate_metrics_table.c.version).where(
                        aggregate_metrics_table.c.aggregation_period == "monthly",
                        aggregate_metrics_table.c.date == month_start,
                        aggregate_metrics_table.c.user_id == "",
                    )
                )
            ).scalar()
            # SQLite steps rows as they are fetched, so a month of many rows is added up a batch at a time instead of
            # held whole
            stored_rows_result = await sess.stream(
                select(table).where(
                    table.c.aggregation_period == "daily",
                    table.c.date >= month_start,
                    table.c.date <= metrics_month_end(month_start),
                )
            )
            per_owner: Dict[Tuple[str, str, str, str, str], Dict[str, Any]] = {}
            while True:
                batch = await stored_rows_result.fetchmany(METRICS_BATCH_SIZE)
                if not batch:
                    break
                await asyncio.to_thread(
                    add_metrics_month_totals, per_owner, [dict(record._mapping) for record in batch]
                )

            # Checked in the transaction of the rows, so a process whose lock went stale never overwrites the rows of
            # the process that took the refresh over
            if not await self._heartbeat_metrics_refresh(sess, refreshes_table, worker_id):
                return False
            # Added up per owner and component over the month, so a user of several days is one user of the month
            await self._write_aggregate_metrics_rows(
                sess,
                aggregate_metrics_table,
                await asyncio.to_thread(build_aggregate_metrics_month_rows, month_start, per_owner),
                rows_changed=False,
                read_version=read_version,
            )
            return True

    async def calculate_metrics(self, rebuild_from: Optional[date] = None) -> Optional[list[dict]]:
        """Calculate metrics for every day that changed since the last calculation.

        One process calculates at a time, whichever process uses the database file: the others return at once,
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
            calculated_dates = await self.calculate_metrics_dates(rebuild_from=rebuild_from)
            if calculated_dates is None:
                return None
            if not calculated_dates:
                # A refresh that changed no day answers with today's metrics
                calculated_dates = [datetime.now(timezone.utc).date()]
            metrics, _ = await self._get_metrics_rows(calculated_dates[0], calculated_dates[-1], None)
            return [metric for metric in metrics if metric["date"] in calculated_dates]

        except Exception as e:
            log_error(f"Error refreshing metrics: {str(e)}")
            raise e

    async def calculate_metrics_dates(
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
        table = await self._get_table_on_first_use("component_metrics", self.component_metrics_table_name)
        aggregate_metrics_table = await self._get_table_on_first_use(
            "aggregate_metrics", self.aggregate_metrics_table_name
        )
        refreshes_table = await self._get_table_on_first_use("metrics_refreshes", self.metrics_refreshes_table_name)
        sessions_table = await self._get_table(table_type="sessions")
        if table is None or aggregate_metrics_table is None or refreshes_table is None or sessions_table is None:
            log_debug("No session data found. Won't calculate metrics.")
            return []
        runs_table = await self._get_table(table_type="runs")

        if rebuild_from is not None:
            # Reopened as a write reopens a day, before the claim, so a calculation another process is running
            # leaves them to the next one
            try:
                # A transaction of its own, without locking the metrics refresh row: a day's calculation locks the
                # database first
                async with self.async_session_factory() as sess, sess.begin():
                    await areopen_metrics_days_from(
                        session=sess, table=aggregate_metrics_table, starting_date=rebuild_from
                    )
                # Yesterday and today are picked by the fingerprint, so it is marked for the next one too
                if not await self._mark_metrics_refresh_rebuild(refreshes_table):
                    return None
            except Exception as e:
                # Failed before the claim, so the refresh status shows it
                await self._release_metrics_refresh(
                    refreshes_table,
                    None,
                    error=database_error_message(e),
                )
                raise

        worker_id = str(uuid4())
        # Claimed before anything is read, so a process that finds another calculating reads nothing
        refresh_row = await self._claim_metrics_refresh(refreshes_table, worker_id)
        if refresh_row is None:
            return None

        try:
            dates_to_process, fingerprint = await self._get_metrics_dates_to_calculate(
                aggregate_metrics_table, sessions_table, runs_table, refresh_row, rebuild_from
            )

            legacy_run_rows_by_day: Dict[date, List[Any]] = {}
            legacy_run_rows_by_id: Dict[str, Any] = {}
            # Read once for every day until the v3.0.0 migration is stamped: no index finds one day's legacy runs
            if dates_to_process and packaging_version.parse(
                await self.get_latest_schema_version(self.session_table_name)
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
                    async with self.async_session_factory() as sess, sess.begin():
                        # SQLite steps rows as they are fetched, so the legacy runs are read a batch at a time
                        # instead of held whole
                        legacy_runs_result = await sess.stream(
                            build_component_metrics_runs_query(legacy_runs_table, start_timestamp, end_timestamp)
                        )
                        while True:
                            batch = await legacy_runs_result.fetchmany(METRICS_BATCH_SIZE)
                            if not batch:
                                break
                            for record in batch:
                                legacy_run_day = datetime.fromtimestamp(record.created_at, tz=timezone.utc).date()
                                legacy_run_rows_by_day.setdefault(legacy_run_day, []).append(record)
                                legacy_run_rows_by_id[record.run_id] = record
                            await asyncio.sleep(0)  # yield control between batches
                        if not await self._heartbeat_metrics_refresh(sess, refreshes_table, worker_id):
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
                    await self._release_metrics_refresh(refreshes_table, worker_id, stopped=True)
                    return None
                if not await self._calculate_date_metrics(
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
                        await self._release_metrics_refresh(refreshes_table, worker_id, stopped=True)
                    return None
                calculated_dates.append(date_to_process)

            # A month row is read only once completed, so a month is built only once its last day can be completed
            month_starts = sorted(
                month_start
                for month_start in set(get_months_to_calculate_metrics_for(calculated_dates))
                | set(await self._get_open_metrics_months(aggregate_metrics_table))
                if metrics_day_completed(metrics_month_end(month_start))
            )
            for month_start in month_starts:
                if should_stop is not None and should_stop():
                    await self._release_metrics_refresh(refreshes_table, worker_id, stopped=True)
                    return None
                if not await self._calculate_month_metrics(
                    table, aggregate_metrics_table, month_start, refreshes_table, worker_id
                ):
                    return None

        except Exception as e:
            await self._release_metrics_refresh(refreshes_table, worker_id, error=database_error_message(e))
            raise
        except asyncio.CancelledError:
            # Cancelled, as on shutdown: the refresh is released so the next process need not wait for its lock
            # to go stale
            await self._release_metrics_refresh(refreshes_table, worker_id, stopped=True)
            raise

        await self._release_metrics_refresh(
            refreshes_table, worker_id, fingerprint=fingerprint, claimed_fingerprint=refresh_row["fingerprint"]
        )

        if not calculated_dates:
            log_debug("Metrics already calculated for all relevant dates.", log_level=2)
            return []

        return calculated_dates

    def stop_metrics_refresh_on_read(self) -> None:
        """Stop calculating metrics before a read, for a database whose metrics are calculated in the background."""
        self._metrics_refreshed_at = float("inf")

    async def _get_metrics_by_owner(
        self, starting_date: Optional[date], ending_date: Optional[date], user_id: Optional[str]
    ) -> Tuple[List[dict], Optional[int]]:
        """Get the metrics of each user and day from the component metrics, in the shape of the metrics table."""
        table = await self._get_table(table_type="component_metrics")
        if table is None:
            return [], None

        queries = build_metrics_by_owner_queries(table, starting_date, ending_date, user_id)
        async with self.async_session_factory() as sess, sess.begin():
            rows_by_query = {name: (await sess.execute(query)).fetchall() for name, query in queries.items()}
            if not rows_by_query["totals"]:
                return [], None

            # Get the latest updated_at, scoped to the same user filter
            latest_stmt = select(func.max(table.c.updated_at))
            if user_id is not None:
                latest_stmt = latest_stmt.where(table.c.user_id == user_id)
            latest_updated_at = (await sess.execute(latest_stmt)).scalar()

        return build_metrics_by_owner(rows_by_query["totals"], rows_by_query["model_metrics"]), latest_updated_at

    async def _get_aggregate_metrics_rows(
        self, starting_date: Optional[date], ending_date: Optional[date], user_id: Optional[str]
    ) -> Tuple[List[dict], Optional[int]]:
        """Get the day rows of the aggregate metrics table in the shape of the metrics table: the everyone rows for
        ``""``, one user's rows for a name, and every user's rows for ``None``."""
        aggregate_metrics_table = await self._get_table(table_type="aggregate_metrics")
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
        async with self.async_session_factory() as sess:
            result = await sess.execute(
                select(*columns)
                .where(*filters)
                .order_by(aggregate_metrics_table.c.date, aggregate_metrics_table.c.user_id)
            )
            rows = result.mappings().all()
            if not rows:
                return [], None

            # Get the latest updated_at, scoped to the same user filter
            latest_updated_at = (
                await sess.execute(
                    select(func.max(aggregate_metrics_table.c.updated_at)).where(
                        aggregate_metrics_table.c.aggregation_period == "daily",
                        aggregate_metrics_table.c.user_id != ""
                        if user_id is None
                        else aggregate_metrics_table.c.user_id == user_id,
                    )
                )
            ).scalar()
        return build_metrics_from_aggregate_metrics(rows), latest_updated_at

    async def _get_metrics_rows(
        self, starting_date: Optional[date], ending_date: Optional[date], user_id: Optional[str]
    ) -> Tuple[List[dict], Optional[int]]:
        """Get the metrics of each user and day, as get_metrics returns them once the first calculate_metrics has
        finished: a user's from that user's rows, the runs with no user from their component metrics rows."""
        if user_id == "":
            return await self._get_metrics_by_owner(starting_date, ending_date, user_id)
        metrics, latest_updated_at = await self._get_aggregate_metrics_rows(starting_date, ending_date, user_id)
        if user_id is not None:
            return metrics, latest_updated_at

        unowned_metrics, unowned_updated_at = await self._get_metrics_by_owner(starting_date, ending_date, "")
        latest_updated_at = max(
            (updated_at for updated_at in [latest_updated_at, unowned_updated_at] if updated_at is not None),
            default=None,
        )
        return sorted(metrics + unowned_metrics, key=lambda x: (x["date"], x["user_id"] or "")), latest_updated_at

    async def _metrics_calculated(self, refreshes_table: Optional[Table]) -> bool:
        """Whether the first calculate_metrics has finished, so reads take the metrics tables over agno_metrics."""
        refresh_row = (await self._get_metrics_refresh_row(refreshes_table))[0] if refreshes_table is not None else None
        return refresh_row is not None and refresh_row["finished_at"] is not None

    async def _has_deprecated_metrics(self) -> bool:
        """Whether the deprecated metrics table has rows, which reads serve until a first build has finished."""
        table = await self._get_table(table_type="metrics")
        if table is None:
            return False
        async with self.async_session_factory() as sess, sess.begin():
            return (await sess.execute(select(table.c.id).limit(1))).first() is not None

    async def _refresh_metrics_before_read(self) -> None:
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
                not await self._metrics_calculated(await self._get_table(table_type="metrics_refreshes"))
                and await self._has_deprecated_metrics()
            ):
                return
            await self.calculate_metrics_dates()
        except Exception as e:
            log_warning(f"Could not refresh metrics before reading them: {str(e)}")

    async def get_metrics(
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
            user_id (Optional[str]): Return only this user's bucket. ``None`` returns every
                bucket, including the empty-string unowned one.

        Returns:
            Tuple[List[dict], Optional[int]]: A tuple containing the metrics and the timestamp of the latest update.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            await self._refresh_metrics_before_read()
            if await self._metrics_calculated(await self._get_table(table_type="metrics_refreshes")):
                return await self._get_metrics_rows(starting_date, ending_date, user_id)

            table = await self._get_table(table_type="metrics")
            if table is None:
                return [], None

            async with self.async_session_factory() as sess, sess.begin():
                stmt = select(table)
                if starting_date:
                    stmt = stmt.where(table.c.date >= starting_date)
                if ending_date:
                    stmt = stmt.where(table.c.date <= ending_date)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = (await sess.execute(stmt)).fetchall()
                if not result:
                    return [], None

                # Get the latest updated_at, scoped to the same user filter
                latest_stmt = select(func.max(table.c.updated_at))
                if user_id is not None:
                    latest_stmt = latest_stmt.where(table.c.user_id == user_id)
                latest_updated_at = (await sess.execute(latest_stmt)).scalar()

            # Map the sentinel empty-string user_id back to None for API consumers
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
            log_error(f"Error getting metrics: {str(e)}")
            raise e

    async def get_metrics_by_date(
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
            await self._refresh_metrics_before_read()
            if await self._metrics_calculated(await self._get_table(table_type="metrics_refreshes")):
                return await self._get_aggregate_metrics_rows(starting_date, ending_date, "")
            return await super().get_metrics_by_date(starting_date, ending_date)

        except Exception as e:
            log_error(f"Error getting metrics: {str(e)}")
            raise e

    async def get_metrics_refresh_status(self) -> Optional[Dict[str, Any]]:
        """Get the status of the most recent calculate_metrics, from the metrics refreshes table.

        Returns:
            Optional[Dict[str, Any]]: The status ('running', 'completed' or 'failed'), when it started and finished,
                and its error. None before the first calculation.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        try:
            refreshes_table = await self._get_table(table_type="metrics_refreshes")
            if refreshes_table is None:
                return None
            return metrics_refresh_status(*await self._get_metrics_refresh_row(refreshes_table))

        except Exception as e:
            log_error(f"Error getting metrics refresh status: {str(e)}")
            raise e

    async def _get_component_metrics_totals_by_date(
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
        aggregate_metrics_table = await self._get_table(table_type="aggregate_metrics")
        # Every owner is read from the everyone rows and a user from the user's rows; the runs with no user have no
        # aggregate metrics row of their own, so they are read from their component rows
        table = await self._get_table(table_type="component_metrics") if user_id == "" else aggregate_metrics_table
        if aggregate_metrics_table is None or table is None:
            return [], None

        # The component metrics table keeps day rows only, so the runs with no user are read day by day
        full_months = metrics_full_months(starting_date, ending_date) if use_month_rows and user_id != "" else []
        month_starts: Sequence[date] = []
        rows_by_query = {}
        async with self.async_session_factory() as sess, sess.begin():
            # One snapshot for every query of the read, so a rebuild committing between them is never half seen.
            # SQLite gives a SELECT on its own a snapshot of its own, so the read transaction is begun explicitly
            connection = await sess.connection()
            raw = await connection.get_raw_connection()
            driver = raw.driver_connection
            if driver is None:
                raise RuntimeError("SQLite driver connection is unavailable")
            if not driver.in_transaction:
                await sess.execute(text("BEGIN"))
            if full_months:
                # Only a completed month's row stands for its days; an open one, reopened by a day rebuilt since
                # or not yet built, is read from its days
                month_starts_result = await sess.execute(
                    select(aggregate_metrics_table.c.date).where(
                        aggregate_metrics_table.c.aggregation_period == "monthly",
                        aggregate_metrics_table.c.user_id == "",
                        aggregate_metrics_table.c.completed.is_(True),
                        # The full months follow each other, so a range finds them however long the window is
                        aggregate_metrics_table.c.date.between(full_months[0], full_months[-1]),
                    )
                )
                month_starts = month_starts_result.scalars().all()
            queries = build_component_metrics_totals_queries(
                table, starting_date, ending_date, user_id or "", fields, month_starts=month_starts
            )
            for name, query in queries.items():
                rows_by_query[name] = (await sess.execute(query)).fetchall()
        return build_component_metrics_totals(fields, rows_by_query)

    async def get_component_metrics(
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
            metrics, latest_updated_at = await self._get_component_metrics_totals_by_date(
                starting_date, ending_date, user_id, fields
            )
            return [list_metrics_totals_models(day_totals) for day_totals in metrics], latest_updated_at

        except Exception as e:
            log_error(f"Error getting component metrics: {str(e)}")
            raise e

    async def get_metrics_totals(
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
            totals, latest_updated_at = await self._get_component_metrics_totals_by_date(
                starting_date, ending_date, user_id, fields, use_month_rows=True
            )
            return list_metrics_totals_models(merge_metrics_totals(totals, fields)), latest_updated_at

        except Exception as e:
            log_error(f"Error getting metrics totals: {str(e)}")
            raise e

    async def get_metrics_versions(self, starting_date: date, ending_date: date) -> Optional[Dict[str, int]]:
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
            await self._refresh_metrics_before_read()
            table = await self._get_table(table_type="aggregate_metrics")
            if table is None or not await self._metrics_calculated(
                await self._get_table(table_type="metrics_refreshes")
            ):
                return None

            async with self.async_session_factory() as sess, sess.begin():
                result = await sess.execute(
                    select(table.c.aggregation_period, table.c.date, table.c.version).where(
                        table.c.user_id == "",
                        table.c.date.between(starting_date, ending_date),
                    )
                )
                rows = result.fetchall()
            return metrics_versions(rows)

        except Exception as e:
            log_error(f"Error getting metrics versions: {str(e)}")
            raise e

    # -- Knowledge methods --

    async def delete_knowledge_content(self, id: str, user_id: Optional[str] = None):
        """Delete a knowledge row from the database.

        Args:
            id (str): The ID of the knowledge row to delete.
            user_id (Optional[str]): When set, only delete the row if it is owned by this user.

        Raises:
            Exception: If an error occurs during deletion.
        """
        table = await self._get_table(table_type="knowledge")
        if table is None:
            return

        try:
            async with self.async_session_factory() as sess, sess.begin():
                stmt = table.delete().where(table.c.id == id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                await sess.execute(stmt)

        except Exception as e:
            log_error(f"Error deleting knowledge content: {str(e)}")
            raise e

    async def get_knowledge_content(self, id: str, user_id: Optional[str] = None) -> Optional[KnowledgeRow]:
        """Get a knowledge row from the database.

        Args:
            id (str): The ID of the knowledge row to get.
            user_id (Optional[str]): When set, match rows owned by this user or unowned rows.

        Returns:
            Optional[KnowledgeRow]: The knowledge row, or None if it doesn't exist.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        table = await self._get_table(table_type="knowledge")
        if table is None:
            return None

        try:
            async with self.async_session_factory() as sess, sess.begin():
                stmt = select(table).where(table.c.id == id)
                if user_id is not None:
                    stmt = stmt.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))
                result = (await sess.execute(stmt)).fetchone()
                if result is None:
                    return None

                return KnowledgeRow.model_validate(result._mapping)

        except Exception as e:
            log_error(f"Error getting knowledge content: {str(e)}")
            raise e

    async def get_knowledge_contents(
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
            user_id (Optional[str]): When set, match rows owned by this user or unowned rows.

        Returns:
            Tuple[List[KnowledgeRow], int]: The knowledge contents and total count.

        Raises:
            Exception: If an error occurs during retrieval.
        """
        table = await self._get_table(table_type="knowledge")
        if table is None:
            return [], 0

        validate_pagination(limit, page)
        try:
            async with self.async_session_factory() as sess, sess.begin():
                stmt = select(table)

                # Apply linked_to filter if provided
                if linked_to is not None:
                    stmt = stmt.where(table.c.linked_to == linked_to)

                # Apply owner scoping if provided
                if user_id is not None:
                    stmt = stmt.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))

                # Apply sorting
                if sort_by is not None:
                    stmt = stmt.order_by(getattr(table.c, sort_by) * (1 if sort_order == "asc" else -1))

                # Get total count before applying limit and pagination
                count_stmt = select(func.count()).select_from(stmt.alias())
                total_count = (await sess.execute(count_stmt)).scalar() or 0

                # Apply pagination after count
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = (await sess.execute(stmt)).fetchall()
                return [KnowledgeRow.model_validate(record._mapping) for record in result], total_count

        except Exception as e:
            log_error(f"Error getting knowledge contents: {str(e)}")
            raise e

    async def upsert_knowledge_content(self, knowledge_row: KnowledgeRow):
        """Upsert knowledge content in the database.

        Args:
            knowledge_row (KnowledgeRow): The knowledge row to upsert.

        Returns:
            Optional[KnowledgeRow]: The upserted knowledge row, or None if the operation fails.
        """
        try:
            table = await self._get_table(table_type="knowledge", create_table_if_not_found=True)
            if table is None:
                return None

            async with self.async_session_factory() as sess, sess.begin():
                # A scoped write must not overwrite a row it does not own
                if knowledge_row.user_id is not None and knowledge_row.id:
                    stored = (
                        await sess.execute(select(table.c.user_id).where(table.c.id == knowledge_row.id))
                    ).fetchone()
                    if stored is not None and stored[0] != knowledge_row.user_id:
                        raise ValueError(f"Knowledge content {knowledge_row.id} not found")

                update_fields = {
                    k: v
                    for k, v in {
                        "name": knowledge_row.name,
                        "description": knowledge_row.description,
                        "metadata": knowledge_row.metadata,
                        "type": knowledge_row.type,
                        "size": knowledge_row.size,
                        "linked_to": knowledge_row.linked_to,
                        "access_count": knowledge_row.access_count,
                        "status": knowledge_row.status,
                        "status_message": knowledge_row.status_message,
                        "user_id": knowledge_row.user_id,
                        "created_at": knowledge_row.created_at,
                        "updated_at": knowledge_row.updated_at,
                        "external_id": knowledge_row.external_id,
                    }.items()
                    # Filtering out None fields if updating
                    if v is not None
                }

                stmt = (
                    sqlite.insert(table)
                    .values(knowledge_row.model_dump())
                    .on_conflict_do_update(index_elements=["id"], set_=update_fields)
                )
                await sess.execute(stmt)

            return knowledge_row

        except Exception as e:
            log_error(f"Error upserting knowledge content: {str(e)}")
            raise e

    # -- Eval methods --

    async def create_eval_run(self, eval_run: EvalRunRecord) -> Optional[EvalRunRecord]:
        """Create an EvalRunRecord in the database.

        Args:
            eval_run (EvalRunRecord): The eval run to create.

        Returns:
            Optional[EvalRunRecord]: The created eval run, or None if the operation fails.

        Raises:
            Exception: If an error occurs during creation.
        """
        try:
            table = await self._get_table(table_type="evals", create_table_if_not_found=True)
            if table is None:
                return None

            async with self.async_session_factory() as sess, sess.begin():
                current_time = int(time.time())
                stmt = sqlite.insert(table).values(
                    {
                        "created_at": current_time,
                        "updated_at": current_time,
                        **eval_run.model_dump(),
                    }
                )
                await sess.execute(stmt)

            log_debug(f"Created eval run with id '{eval_run.run_id}'")

            return eval_run

        except Exception as e:
            log_error(f"Error creating eval run: {str(e)}")
            raise e

    async def delete_eval_run(self, eval_run_id: str) -> None:
        """Delete an eval run from the database.

        Args:
            eval_run_id (str): The ID of the eval run to delete.
        """
        try:
            table = await self._get_table(table_type="evals")
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                stmt = table.delete().where(table.c.run_id == eval_run_id)
                result = await sess.execute(stmt)
                if result.rowcount == 0:  # type: ignore
                    log_warning(f"No eval run found with ID: {eval_run_id}")
                else:
                    log_debug(f"Deleted eval run with ID: {eval_run_id}")

        except Exception as e:
            log_error(f"Error deleting eval run {eval_run_id}: {str(e)}")
            raise e

    async def delete_eval_runs(self, eval_run_ids: List[str], user_id: Optional[str] = None) -> None:
        """Delete multiple eval runs from the database.

        Args:
            eval_run_ids (List[str]): List of eval run IDs to delete.
            user_id (Optional[str]): If set, only delete runs owned by this user.
        """
        try:
            table = await self._get_table(table_type="evals")
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                stmt = table.delete().where(table.c.run_id.in_(eval_run_ids))
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = await sess.execute(stmt)
                if result.rowcount == 0:  # type: ignore
                    log_debug(f"No eval runs found with IDs: {eval_run_ids}")
                else:
                    log_debug(f"Deleted {result.rowcount} eval runs")  # type: ignore

        except Exception as e:
            log_error(f"Error deleting eval runs {eval_run_ids}: {str(e)}")
            raise e

    async def get_eval_run(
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
            table = await self._get_table(table_type="evals")
            if table is None:
                return None

            async with self.async_session_factory() as sess, sess.begin():
                stmt = select(table).where(table.c.run_id == eval_run_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = (await sess.execute(stmt)).fetchone()
                if result is None:
                    return None

                eval_run_raw = dict(result._mapping)
                if not eval_run_raw or not deserialize:
                    return eval_run_raw

            return EvalRunRecord.model_validate(eval_run_raw)

        except Exception as e:
            log_error(f"Exception getting eval run {eval_run_id}: {str(e)}")
            raise e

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
            user_id (Optional[str]): If set, only return runs owned by this user.
            eval_type (Optional[List[EvalType]]): The type(s) of eval to filter by.
            filter_type (Optional[EvalFilterType]): Filter by component type (agent, team, workflow).
            deserialize (Optional[bool]): Whether to deserialize the eval runs. Defaults to True.

        Returns:
            Union[List[EvalRunRecord], Tuple[List[Dict[str, Any]], int]]:
                - When deserialize=True: List of EvalRunRecord objects
                - When deserialize=False: List of EvalRun dictionaries and total count

        Raises:
            Exception: If an error occurs during retrieval.
        """
        validate_pagination(limit, page)
        try:
            table = await self._get_table(table_type="evals")
            if table is None:
                return [] if deserialize else ([], 0)

            async with self.async_session_factory() as sess, sess.begin():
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
                total_count = (await sess.execute(count_stmt)).scalar() or 0

                # Sorting - apply default sort by created_at desc if no sort parameters provided
                if sort_by is None:
                    stmt = stmt.order_by(table.c.created_at.desc())
                else:
                    stmt = apply_sorting(stmt, table, sort_by, sort_order)
                # Paginating
                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = (await sess.execute(stmt)).fetchall()
                if not result:
                    return [] if deserialize else ([], 0)

                eval_runs_raw = [dict(row._mapping) for row in result]
                if not deserialize:
                    return eval_runs_raw, total_count

            return [EvalRunRecord.model_validate(row) for row in eval_runs_raw]

        except Exception as e:
            log_error(f"Exception getting eval runs: {str(e)}")
            raise e

    async def rename_eval_run(
        self, eval_run_id: str, name: str, deserialize: Optional[bool] = True, user_id: Optional[str] = None
    ) -> Optional[Union[EvalRunRecord, Dict[str, Any]]]:
        """Upsert the name of an eval run in the database, returning raw dictionary.

        Args:
            eval_run_id (str): The ID of the eval run to update.
            name (str): The new name of the eval run.
            deserialize (Optional[bool]): Whether to deserialize the eval run. Defaults to True.
            user_id (Optional[str]): If set, only rename the run if owned by this user.

        Returns:
            Optional[Union[EvalRunRecord, Dict[str, Any]]]:
                - When deserialize=True: EvalRunRecord object
                - When deserialize=False: EvalRun dictionary

        Raises:
            Exception: If an error occurs during update.
        """
        try:
            table = await self._get_table(table_type="evals")
            if table is None:
                return None

            async with self.async_session_factory() as sess, sess.begin():
                stmt = (
                    table.update().where(table.c.run_id == eval_run_id).values(name=name, updated_at=int(time.time()))
                )
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                await sess.execute(stmt)

            eval_run_raw = await self.get_eval_run(eval_run_id=eval_run_id, deserialize=deserialize, user_id=user_id)

            log_debug(f"Renamed eval run with id '{eval_run_id}' to '{name}'")

            if not eval_run_raw or not deserialize:
                return eval_run_raw

            return EvalRunRecord.model_validate(eval_run_raw)

        except Exception as e:
            log_error(f"Error renaming eval run {eval_run_id}: {str(e)}")
            raise e

    async def update_eval_run_user_id(self, eval_run_id: str, user_id: str) -> None:
        """Set the owner (user_id) on an existing eval run.

        Args:
            eval_run_id (str): The ID of the eval run to update.
            user_id (str): The owner to set.
        """
        try:
            table = await self._get_table(table_type="evals")
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                stmt = table.update().where(table.c.run_id == eval_run_id).values(user_id=user_id)
                await sess.execute(stmt)

        except Exception as e:
            log_error(f"Error setting owner on eval run {eval_run_id}: {str(e)}")
            raise e

    # -- Migrations --

    async def migrate_table_from_v1_to_v2(self, v1_db_schema: str, v1_table_name: str, v1_table_type: str):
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
                await self.upsert_session(session)
            log_info(f"Migrated {len(sessions)} Agent sessions to table: {self.session_table_name}")

        elif v1_table_type == "team_sessions":
            for session in sessions:
                await self.upsert_session(session)
            log_info(f"Migrated {len(sessions)} Team sessions to table: {self.session_table_name}")

        elif v1_table_type == "workflow_sessions":
            for session in sessions:
                await self.upsert_session(session)
            log_info(f"Migrated {len(sessions)} Workflow sessions to table: {self.session_table_name}")

        elif v1_table_type == "memories":
            for memory in memories:
                await self.upsert_user_memory(memory)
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
        from sqlalchemy import and_, case, or_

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

    async def upsert_trace(self, trace: "Trace") -> None:
        """Create or update a single trace record in the database.

        Uses INSERT ... ON CONFLICT DO UPDATE (upsert) to handle concurrent inserts
        atomically and avoid race conditions.

        Args:
            trace: The Trace object to store (one per trace_id).
        """
        from sqlalchemy import case

        try:
            table = await self._get_table(table_type="traces", create_table_if_not_found=True)
            if table is None:
                return

            trace_dict = trace.to_dict()
            trace_dict.pop("total_spans", None)
            trace_dict.pop("error_count", None)

            async with self.async_session_factory() as sess, sess.begin():
                # Use upsert to handle concurrent inserts atomically
                # On conflict, update fields while preserving existing non-null context values
                # and keeping the earliest start_time
                insert_stmt = sqlite.insert(table).values(trace_dict)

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
                # Use MIN for start_time, MAX for end_time to capture full trace duration
                # SQLite stores timestamps as ISO strings, so string comparison works for ISO format
                # Duration is calculated as: (MAX(end_time) - MIN(start_time)) in milliseconds
                # SQLite doesn't have epoch extraction, so we calculate duration using julianday
                upsert_stmt = insert_stmt.on_conflict_do_update(
                    index_elements=["trace_id"],
                    set_={
                        "end_time": func.max(table.c.end_time, insert_stmt.excluded.end_time),
                        "start_time": func.min(table.c.start_time, insert_stmt.excluded.start_time),
                        # Calculate duration in milliseconds using julianday (SQLite-specific)
                        # julianday returns days, so multiply by 86400000 to get milliseconds
                        "duration_ms": (
                            func.julianday(func.max(table.c.end_time, insert_stmt.excluded.end_time))
                            - func.julianday(func.min(table.c.start_time, insert_stmt.excluded.start_time))
                        )
                        * 86400000,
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
                await sess.execute(upsert_stmt)

        except Exception as e:
            log_error(f"Error creating trace: {str(e)}")
            # Don't raise - tracing should not break the main application flow

    async def get_trace(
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

            table = await self._get_table(table_type="traces")
            if table is None:
                return None

            # Get spans table for JOIN
            spans_table = await self._get_table(table_type="spans")

            async with self.async_session_factory() as sess:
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
                result = await sess.execute(stmt)
                row = result.fetchone()

                if row:
                    return Trace.from_dict(dict(row._mapping))
                return None

        except Exception as e:
            log_error(f"Error getting trace: {str(e)}")
            return None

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

            table = await self._get_table(table_type="traces")
            if table is None:
                log_debug("Traces table not found")
                return [], 0

            # Get spans table for JOIN
            spans_table = await self._get_table(table_type="spans")

            async with self.async_session_factory() as sess:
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
                total_count = await sess.scalar(count_stmt) or 0

                # Apply pagination
                offset = (page - 1) * limit if page and limit else 0
                paginated_stmt = base_stmt.order_by(table.c.start_time.desc()).limit(limit).offset(offset)

                result = await sess.execute(paginated_stmt)
                results = result.fetchall()

                traces = [Trace.from_dict(dict(row._mapping)) for row in results]
                return traces, total_count

        except Exception as e:
            log_error(f"Error getting traces: {str(e)}")
            return [], 0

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
                the original output shape, ordered by last activity. "agent", "team" and
                "workflow" group by the corresponding component id, add duration and
                error aggregates, and are ordered by total_traces descending; traces
                without the grouping id are excluded. "endpoint" groups traces that
                carry no component id at all (HTTP/MCP entrypoint wrappers) by trace
                name, with the same aggregates. SQLite has no percentile function,
                so p95_duration_ms is always None.

        Returns:
            tuple[List[Dict], int]: Tuple of (list of stats dicts, total count).
                With group_by="session", each dict contains: session_id, user_id,
                agent_id, team_id, workflow_id, total_traces, first_trace_at, last_trace_at.
                With a component grouping, each dict contains: <group>_id, total_traces,
                total_sessions, avg_duration_ms, p95_duration_ms (always None),
                max_duration_ms, error_traces (traces with status ERROR), first_trace_at,
                last_trace_at. With group_by="endpoint", the grouping key is name
                instead of <group>_id.
        """
        if group_by not in ("session", "agent", "team", "workflow", "endpoint"):
            raise ValueError(f"Invalid group_by value: {group_by!r}. Allowed: session, agent, team, workflow, endpoint")

        try:
            from sqlalchemy import and_, case, distinct

            table = await self._get_table(table_type="traces")
            if table is None:
                log_debug("Traces table not found")
                return [], 0

            async with self.async_session_factory() as sess:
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
                total_count = await sess.scalar(count_stmt) or 0

                # Apply pagination and ordering
                offset = (page - 1) * limit if page and limit else 0
                order_by: List[Any] = (
                    [func.max(table.c.created_at).desc()]
                    if group_by == "session"
                    else [func.count(table.c.trace_id).desc(), group_column]
                )
                paginated_stmt = base_stmt.order_by(*order_by).limit(limit).offset(offset)

                result = await sess.execute(paginated_stmt)
                results = result.fetchall()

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
                                "p95_duration_ms": None,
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
    async def create_span(self, span: "Span") -> None:
        """Create a single span in the database.

        Args:
            span: The Span object to store.
        """
        try:
            table = await self._get_table(table_type="spans", create_table_if_not_found=True)
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                stmt = sqlite.insert(table).values(span.to_dict())
                await sess.execute(stmt)

        except Exception as e:
            log_error(f"Error creating span: {str(e)}")

    async def create_spans(self, spans: List) -> None:
        """Create multiple spans in the database as a batch.

        Args:
            spans: List of Span objects to store.
        """
        if not spans:
            return

        try:
            table = await self._get_table(table_type="spans", create_table_if_not_found=True)
            if table is None:
                return

            async with self.async_session_factory() as sess, sess.begin():
                for span in spans:
                    stmt = sqlite.insert(table).values(span.to_dict())
                    await sess.execute(stmt)

        except Exception as e:
            log_error(f"Error creating spans batch: {str(e)}")

    async def get_span(self, span_id: str):
        """Get a single span by its span_id.

        Args:
            span_id: The unique span identifier.

        Returns:
            Optional[Span]: The span if found, None otherwise.
        """
        try:
            from agno.tracing.schemas import Span

            table = await self._get_table(table_type="spans")
            if table is None:
                return None

            async with self.async_session_factory() as sess:
                stmt = select(table).where(table.c.span_id == span_id)
                result = await sess.execute(stmt)
                row = result.fetchone()
                if row:
                    return Span.from_dict(dict(row._mapping))
                return None

        except Exception as e:
            log_error(f"Error getting span: {str(e)}")
            return None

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
        try:
            from agno.tracing.schemas import Span

            table = await self._get_table(table_type="spans")
            if table is None:
                return []

            async with self.async_session_factory() as sess:
                stmt = select(table)

                # Apply filters
                if trace_id:
                    stmt = stmt.where(table.c.trace_id == trace_id)
                if parent_span_id:
                    stmt = stmt.where(table.c.parent_span_id == parent_span_id)

                if limit:
                    stmt = stmt.limit(limit)

                result = await sess.execute(stmt)
                results = result.fetchall()
                return [Span.from_dict(dict(row._mapping)) for row in results]

        except Exception as e:
            log_error(f"Error getting spans: {str(e)}")
            return []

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
        """Get span statistics aggregated SQL-side by span name and span type.

        Only span names, durations and status are aggregated. The span attributes
        payload, which can hold full conversation content, is never selected — the
        single "openinference.span.kind" key is extracted in SQL as the span type.
        SQLite has no percentile function, so p95_duration_ms is always None and
        sorting by p95_duration_ms falls back to total_calls.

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
                max_duration_ms, error_count or last_called_at.
            sort_order: "asc" or "desc".

        Returns:
            Tuple[List[Dict], int]: Tuple of (list of stats dicts, total count of groups).
                Each dict contains: name, span_type, total_calls, avg_duration_ms,
                p95_duration_ms (always None), max_duration_ms, error_count,
                last_called_at (datetime).
        """
        try:
            from sqlalchemy import case

            table = await self._get_table(table_type="spans")
            if table is None:
                log_debug("Spans table not found")
                return [], 0

            span_type_col = func.json_extract(table.c.attributes, '$."openinference.span.kind"')

            total_calls_col = func.count(table.c.span_id)
            avg_duration_col = func.avg(table.c.duration_ms)
            max_duration_col = func.max(table.c.duration_ms)
            error_count_col = func.sum(case((table.c.status_code == "ERROR", 1), else_=0))
            last_called_at_col = func.max(table.c.start_time)

            async with self.async_session_factory() as sess:
                stmt = select(
                    table.c.name,
                    span_type_col.label("span_type"),
                    total_calls_col.label("total_calls"),
                    avg_duration_col.label("avg_duration_ms"),
                    max_duration_col.label("max_duration_ms"),
                    error_count_col.label("error_count"),
                    last_called_at_col.label("last_called_at"),
                ).group_by(table.c.name, span_type_col)

                # Component filters live on the traces table
                if agent_id or team_id or workflow_id:
                    traces_table = await self._get_table(table_type="traces")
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
                total_count = await sess.scalar(count_stmt) or 0

                sort_columns = {
                    "total_calls": total_calls_col,
                    "avg_duration_ms": avg_duration_col,
                    "max_duration_ms": max_duration_col,
                    "error_count": error_count_col,
                    "last_called_at": last_called_at_col,
                }
                sort_col = sort_columns.get(sort_by)
                if sort_col is None:
                    log_debug(f"Sort field '{sort_by}' not available on SQLite. Sorting by total_calls.")
                    sort_col = total_calls_col
                order_by = sort_col.asc() if sort_order == "asc" else sort_col.desc()

                offset = (page - 1) * limit if page and limit else 0
                paginated_stmt = stmt.order_by(order_by, table.c.name, span_type_col).limit(limit).offset(offset)

                result = await sess.execute(paginated_stmt)
                results = result.fetchall()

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
                            "p95_duration_ms": None,
                            "max_duration_ms": row.max_duration_ms,
                            "error_count": row.error_count,
                            "last_called_at": last_called_at,
                        }
                    )

                return stats_list, total_count

        except Exception as e:
            log_error(f"Error getting span stats: {str(e)}")
            return [], 0

    # -- Learning methods --
    async def get_learning(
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
            table = await self._get_table(table_type="learnings")
            if table is None:
                return None

            async with self.async_session_factory() as sess:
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

                result = await sess.execute(stmt)
                row = result.fetchone()
                if row is None:
                    return None

                row_dict = dict(row._mapping)
                return {"content": row_dict.get("content")}

        except Exception as e:
            log_debug(f"Error retrieving learning: {e}")
            return None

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
            table = await self._get_table(table_type="learnings", create_table_if_not_found=True)
            if table is None:
                return

            current_time = int(time.time())

            async with self.async_session_factory() as sess, sess.begin():
                stmt = sqlite.insert(table).values(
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
                await sess.execute(stmt)

            log_debug(f"Upserted learning: {id}")

        except Exception as e:
            log_debug(f"Error upserting learning: {e}")

    async def delete_learning(self, id: str) -> bool:
        """Delete a learning record.

        Args:
            id: The learning ID to delete.

        Returns:
            True if deleted, False otherwise.
        """
        try:
            table = await self._get_table(table_type="learnings")
            if table is None:
                return False

            async with self.async_session_factory() as sess, sess.begin():
                stmt = table.delete().where(table.c.learning_id == id)
                result = await sess.execute(stmt)
                return getattr(result, "rowcount", 0) > 0

        except Exception as e:
            log_debug(f"Error deleting learning: {e}")
            return False

    async def update_learning(
        self, id: str, content: Dict[str, Any], metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        try:
            table = await self._get_table(table_type="learnings")
            if table is None:
                return False

            async with self.async_session_factory() as sess, sess.begin():
                stmt = (
                    table.update()
                    .where(table.c.learning_id == id)
                    .values(content=content, metadata=metadata, updated_at=int(time.time()))
                )
                result = await sess.execute(stmt)
                return getattr(result, "rowcount", 0) > 0

        except Exception as e:
            log_error(f"Error updating learning: {e}")
            raise e

    async def delete_user_learnings(self, user_id: str, learning_type: Optional[str] = None) -> int:
        try:
            table = await self._get_table(table_type="learnings")
            if table is None:
                return 0

            async with self.async_session_factory() as sess, sess.begin():
                stmt = table.delete().where(table.c.user_id == user_id)
                if learning_type is not None:
                    stmt = stmt.where(table.c.learning_type == learning_type)
                result = await sess.execute(stmt)
                return getattr(result, "rowcount", 0) or 0

        except Exception as e:
            log_error(f"Error deleting user learnings: {e}")
            raise e

    async def get_learnings(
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
            table = await self._get_table(table_type="learnings")
            if table is None:
                return []

            async with self.async_session_factory() as sess:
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

                result = await sess.execute(stmt)
                results = result.fetchall()
                return [dict(row._mapping) for row in results]

        except Exception as e:
            log_debug(f"Error getting learnings: {e}")
            return []

    async def get_learning_by_id(self, id: str) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="learnings")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                result = await sess.execute(select(table).where(table.c.learning_id == id))
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_error(f"Error getting learning by id: {e}")
            raise e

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
        try:
            table = await self._get_table(table_type="learnings")
            if table is None:
                return [], 0

            async with self.async_session_factory() as sess:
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
                count_result = await sess.execute(count_stmt)
                total_count = count_result.scalar() or 0

                stmt = apply_sorting(stmt, table, sort_by or "updated_at", sort_order or "desc")
                stmt = stmt.limit(limit).offset((page - 1) * limit)
                result = await sess.execute(stmt)
                results = result.fetchall()
                return [dict(row._mapping) for row in results], int(total_count)

        except Exception as e:
            log_error(f"Error listing learnings: {e}")
            raise e

    async def get_learnings_user_stats(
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
            table = await self._get_table(table_type="learnings")
            if table is None:
                return [], 0

            async with self.async_session_factory() as sess:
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
                count_result = await sess.execute(count_stmt)
                total_count = count_result.scalar() or 0

                if limit is not None:
                    stmt = stmt.limit(limit)
                    if page is not None:
                        stmt = stmt.offset((page - 1) * limit)

                result = await sess.execute(stmt)
                results = result.fetchall()
                return [
                    {
                        "user_id": row.user_id,
                        "last_learning_updated_at": row.last_learning_updated_at,
                    }
                    for row in results
                ], int(total_count)

        except Exception as e:
            log_error(f"Error getting learning user stats: {e}")
            raise e

    # --- Components (Not supported for async) ---
    # The plain-def stubs raising NotImplementedError are inherited from AsyncBaseDb.

    # -- Schedule methods --
    # ``claim_due_schedule`` / ``release_schedule`` take no user_id: the poller has to fire
    # schedules across all users.
    async def get_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="schedules")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                stmt = select(table).where(table.c.id == schedule_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = await sess.execute(stmt)
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_debug(f"Error getting schedule: {e}")
            return None

    async def get_schedule_by_name(self, name: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="schedules")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                stmt = select(table).where(table.c.name == name)
                # Names are unique per owner: ``None`` addresses the unowned bucket,
                # never another owner's schedule of the same name.
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                else:
                    stmt = stmt.where(table.c.user_id.is_(None))
                result = await sess.execute(stmt)
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_debug(f"Error getting schedule by name: {e}")
            return None

    async def get_schedules(
        self,
        enabled: Optional[bool] = None,
        limit: int = 100,
        page: int = 1,
        user_id: Optional[str] = None,
        raise_on_error: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        try:
            table = await self._get_table(table_type="schedules")
            if table is None:
                # _get_table also returns None on connection errors (ais_table_available
                # swallows them), so strict callers must not see this as an empty catalog
                if raise_on_error:
                    raise RuntimeError("schedules table unavailable (database error or table never created)")
                return [], 0
            async with self.async_session_factory() as sess:
                # Build base query with filters
                base_query = select(table)
                if enabled is not None:
                    base_query = base_query.where(table.c.enabled == enabled)
                if user_id is not None:
                    base_query = base_query.where(table.c.user_id == user_id)

                # Get total count
                count_stmt = select(func.count()).select_from(base_query.alias())
                count_result = await sess.execute(count_stmt)
                total_count = count_result.scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                # Get paginated results (id is a unique tiebreaker so offset pages do not overlap
                # or skip rows when many schedules share a created_at second)
                stmt = base_query.order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit).offset(offset)
                result = await sess.execute(stmt)
                return [dict(row._mapping) for row in result.fetchall()], total_count
        except Exception as e:
            log_debug(f"Error listing schedules: {e}")
            if raise_on_error:
                raise
            return [], 0

    async def create_schedule(self, schedule_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            table = await self._get_table(table_type="schedules", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create schedules table")
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    await sess.execute(table.insert().values(**schedule_data))
            return schedule_data
        except Exception as e:
            log_error(f"Error creating schedule: {str(e)}")
            raise

    async def update_schedule(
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
        if kwargs.get("enabled") is True:
            # A system-set disabled_reason describes why the row was off;
            # turning it on retires the explanation.
            kwargs.setdefault("disabled_reason", None)
        try:
            table = await self._get_table(table_type="schedules")
            if table is None:
                return None
            if not preserve_updated_at:
                kwargs["updated_at"] = int(time.time())
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    stmt = table.update().where(table.c.id == schedule_id)
                    if user_id is not None:
                        stmt = stmt.where(table.c.user_id == user_id)
                    if expected_routine is not None:
                        for key, value in expected_routine.items():
                            stmt = stmt.where(table.c[key] == value)
                    result = await sess.execute(stmt.values(**kwargs))
                    if expected_routine is not None and result.rowcount == 0:  # type: ignore[attr-defined]
                        return None
            return await self.get_schedule(schedule_id, user_id=user_id)
        except Exception as e:
            # Let a unique-violation (rename onto a name taken in the same owner bucket)
            # propagate so the router maps it to 409
            from agno.db.utils import is_unique_violation

            if is_unique_violation(e):
                raise
            log_debug(f"Error updating schedule: {e}")
            return None

    async def delete_schedule(self, schedule_id: str, user_id: Optional[str] = None) -> bool:
        try:
            table = await self._get_table(table_type="schedules")
            if table is None:
                return False
            runs_table = await self._get_table(table_type="schedule_runs")
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    if runs_table is not None:
                        # Mirror the owner guard on the cascade so another user's runs are kept
                        runs_delete = runs_table.delete().where(runs_table.c.schedule_id == schedule_id)
                        if user_id is not None:
                            runs_delete = runs_delete.where(runs_table.c.user_id == user_id)
                        await sess.execute(runs_delete)
                    delete_stmt = table.delete().where(table.c.id == schedule_id)
                    if user_id is not None:
                        delete_stmt = delete_stmt.where(table.c.user_id == user_id)
                    result = await sess.execute(delete_stmt)
                    return result.rowcount > 0  # type: ignore[attr-defined]
        except Exception as e:
            log_debug(f"Error deleting schedule: {e}")
            return False

    async def disable_schedules_for_target(
        self,
        target_type: str,
        target_id: str,
        reason: Optional[str] = None,
    ) -> int:
        """Disable every enabled schedule aimed at one component; returns the count.

        Async variant of the sync adapter's primitive: matches provenance-tagged
        rows and generic rows whose endpoint is the component's run endpoint,
        across owners, and records the system reason in disabled_reason.
        """
        from sqlalchemy import literal

        from agno.db.schemas.scheduler import build_run_endpoint

        try:
            table = await self._get_table(table_type="schedules")
            if table is None:
                return 0
            endpoint = build_run_endpoint(target_type, target_id)
            # RUN_ENDPOINT_RE accepts an optional trailing slash, so a stored
            # "/agents/x/runs/" is a valid run endpoint that plain equality would
            # miss - matching both spellings keeps the cascade from leaking rows.
            endpoints = [endpoint, endpoint + "/"]
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    result = await sess.execute(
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
            return int(getattr(result, "rowcount", 0) or 0)
        except Exception as e:
            log_error(f"Error disabling schedules for target: {e}")
            raise

    async def stamp_schedule_provenance(self, schedule_id: str, **provenance: Any) -> bool:
        """Write provenance columns the generic update_schedule refuses."""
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
            table = await self._get_table(table_type="schedules")
            if table is None:
                return False
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    result = await sess.execute(
                        table.update()
                        .where(table.c.id == schedule_id)
                        .values(updated_at=int(time.time()), **provenance)
                    )
            return getattr(result, "rowcount", 0) > 0
        except Exception as e:
            log_error(f"Error stamping schedule provenance: {e}")
            raise

    async def claim_due_schedule(self, worker_id: str, lock_grace_seconds: int = 300) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="schedules")
            if table is None:
                return None
            now = int(time.time())
            stale_lock_threshold = now - lock_grace_seconds
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    stmt = (
                        select(table)
                        .where(
                            table.c.enabled == True,  # noqa: E712
                            table.c.next_run_at <= now,
                            or_(
                                table.c.locked_by.is_(None),
                                table.c.locked_at <= stale_lock_threshold,
                            ),
                        )
                        .order_by(table.c.next_run_at.asc())
                        .limit(1)
                    )
                    result = await sess.execute(stmt)
                    row = result.fetchone()
                    if row is None:
                        return None
                    schedule = dict(row._mapping)
                    # Claim it with EVERY predicate the select used, not just
                    # the lock half: the select runs before the write, so a
                    # disable (the archive cascade among them) or a reschedule
                    # committing in the gap must make the claim a no-op rather
                    # than arm a run against a target that is gone.
                    claim_result = await sess.execute(
                        table.update()
                        .where(
                            table.c.id == schedule["id"],
                            table.c.enabled == True,  # noqa: E712
                            table.c.next_run_at <= now,
                            or_(
                                table.c.locked_by.is_(None),
                                table.c.locked_at <= stale_lock_threshold,
                            ),
                        )
                        .values(locked_by=worker_id, locked_at=now)
                    )
                    if claim_result.rowcount == 0:  # type: ignore[attr-defined]
                        return None
                    # Return post-claim state: the executor acts on this dict,
                    # and the pre-claim snapshot can already be stale.
                    claimed = (await sess.execute(select(table).where(table.c.id == schedule["id"]))).fetchone()
                    if claimed is None:
                        return None
                    return dict(claimed._mapping)
        except Exception as e:
            log_debug(f"Error claiming schedule: {e}")
            return None

    async def release_schedule(
        self,
        schedule_id: str,
        next_run_at: Optional[int] = None,
        *,
        worker_id: Optional[str] = None,
        locked_at: Optional[int] = None,
        preserve_updated_at: bool = False,
    ) -> bool:
        try:
            table = await self._get_table(table_type="schedules")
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
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    result = await sess.execute(statement.values(**updates))
                    return result.rowcount > 0  # type: ignore[attr-defined]
        except Exception as e:
            log_debug(f"Error releasing schedule: {e}")
            return False

    async def delete_schedule_runs(self, schedule_id: str, *, before: int) -> int:
        """Expire only completed history for the selected schedule."""
        table = await self._get_table(table_type="schedule_runs")
        if table is None:
            return 0
        statement = (
            table.delete()
            .where(table.c.schedule_id == schedule_id, table.c.completed_at < before)
            .returning(table.c.id)
        )
        async with self.async_session_factory() as sess, sess.begin():
            result = await sess.execute(statement)
            return len(result.scalars().all())

    async def create_schedule_run(
        self, run_data: Dict[str, Any], *, expected_endpoint: Optional[str] = None
    ) -> Dict[str, Any]:
        try:
            table = await self._get_table(table_type="schedule_runs", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create schedule_runs table")
            schedules = await self._get_table(table_type="schedules") if expected_endpoint is not None else None
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    if expected_endpoint is not None:
                        from agno.db.sql.declarations import reserve_routine_target

                        await sess.run_sync(
                            reserve_routine_target, schedules, run_data["schedule_id"], expected_endpoint
                        )
                    await sess.execute(table.insert().values(**run_data))
            return run_data
        except Exception as e:
            log_error(f"Error creating schedule run: {str(e)}")
            raise

    async def update_schedule_run(self, schedule_run_id: str, **kwargs: Any) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="schedule_runs")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    await sess.execute(table.update().where(table.c.id == schedule_run_id).values(**kwargs))
            return await self.get_schedule_run(schedule_run_id)
        except Exception as e:
            log_debug(f"Error updating schedule run: {e}")
            return None

    async def get_schedule_run(self, run_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="schedule_runs")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                stmt = select(table).where(table.c.id == run_id)
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                result = await sess.execute(stmt)
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_debug(f"Error getting schedule run: {e}")
            return None

    async def get_latest_schedule_runs(self, schedule_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        """Fetch one most recent run per schedule, without per-schedule queries."""
        if not schedule_ids:
            return {}
        table = await self._get_table(table_type="schedule_runs")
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
        async with self.async_session_factory() as sess:
            result = await sess.execute(stmt)
            return {row._mapping["schedule_id"]: dict(row._mapping) for row in result.fetchall()}

    async def get_schedule_runs(
        self,
        schedule_id: str,
        limit: int = 20,
        page: int = 1,
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        try:
            table = await self._get_table(table_type="schedule_runs")
            if table is None:
                return [], 0
            async with self.async_session_factory() as sess:
                base_filter = table.c.schedule_id == schedule_id
                if user_id is not None:
                    base_filter = and_(base_filter, table.c.user_id == user_id)

                # Get total count
                count_stmt = select(func.count()).select_from(table).where(base_filter)
                count_result = await sess.execute(count_stmt)
                total_count = count_result.scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                # Get paginated results
                stmt = select(table).where(base_filter).order_by(table.c.created_at.desc()).limit(limit).offset(offset)
                result = await sess.execute(stmt)
                return [dict(row._mapping) for row in result.fetchall()], total_count
        except Exception as e:
            log_debug(f"Error getting schedule runs: {e}")
            return [], 0

    # -- Approval methods --

    async def create_approval(self, approval_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            table = await self._get_table(table_type="approvals", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create approvals table")
            data = {**approval_data}
            now = int(time.time())
            data.setdefault("created_at", now)
            data.setdefault("updated_at", now)
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    await sess.execute(table.insert().values(**data))
            return data
        except Exception as e:
            log_error(f"Error creating approval: {str(e)}")
            raise

    async def get_approval(self, approval_id: str) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="approvals")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                result = await sess.execute(select(table).where(table.c.id == approval_id))
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_debug(f"Error getting approval: {e}")
            return None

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
        try:
            table = await self._get_table(table_type="approvals")
            if table is None:
                return [], 0
            async with self.async_session_factory() as sess:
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
                total = (await sess.execute(count_stmt)).scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                stmt = stmt.order_by(table.c.created_at.desc()).limit(limit).offset(offset)
                results = (await sess.execute(stmt)).fetchall()
                return [dict(row._mapping) for row in results], total
        except Exception as e:
            # Raise rather than return an empty page: the continue-run approval gate reads
            # "no pending approval" as permission to continue, so a failed read must not
            # look like one.
            log_error(f"Error listing approvals: {e}")
            raise e

    async def update_approval(
        self, approval_id: str, expected_status: Optional[str] = None, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="approvals")
            if table is None:
                return None
            kwargs["updated_at"] = int(time.time())
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    stmt = table.update().where(table.c.id == approval_id)
                    if expected_status is not None:
                        stmt = stmt.where(table.c.status == expected_status)
                    result = await sess.execute(stmt.values(**kwargs))
                    if result.rowcount == 0:  # type: ignore[attr-defined]
                        return None
            return await self.get_approval(approval_id)
        except Exception as e:
            log_debug(f"Error updating approval: {e}")
            return None

    async def delete_approval(self, approval_id: str) -> bool:
        try:
            table = await self._get_table(table_type="approvals")
            if table is None:
                return False
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    result = await sess.execute(table.delete().where(table.c.id == approval_id))
                    return result.rowcount > 0  # type: ignore[attr-defined]
        except Exception as e:
            log_debug(f"Error deleting approval: {e}")
            return False

    async def get_pending_approval_count(self, user_id: Optional[str] = None) -> int:
        try:
            table = await self._get_table(table_type="approvals")
            if table is None:
                return 0
            async with self.async_session_factory() as sess:
                stmt = select(func.count()).select_from(table).where(table.c.status == "pending")
                if user_id is not None:
                    stmt = stmt.where(table.c.user_id == user_id)
                return (await sess.execute(stmt)).scalar() or 0
        except Exception as e:
            log_debug(f"Error counting approvals: {e}")
            return 0

    async def update_approval_run_status(self, run_id: str, run_status: RunStatus) -> int:
        """Update run_status on all approvals for a given run_id.

        Args:
            run_id: The run ID to match.
            run_status: The new run status.

        Returns:
            Number of approvals updated.
        """
        try:
            table = await self._get_table(table_type="approvals")
            if table is None:
                return 0
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    stmt = (
                        table.update()
                        .where(table.c.run_id == run_id)
                        .values(run_status=run_status.value, updated_at=int(time.time()))
                    )
                    result = await sess.execute(stmt)
                    return result.rowcount or 0  # type: ignore[attr-defined]
        except Exception as e:
            log_debug(f"Error updating approval run_status: {e}")
            return 0

    # --- Auth Tokens ---

    async def get_auth_token(self, provider: str, user_id: Optional[str], service: str) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="auth_tokens")
            if table is None:
                return None
            # Use empty string for NULL user_id to satisfy unique constraint on (provider, user_id, service)
            effective_user_id = user_id if user_id is not None else ""
            async with self.async_session_factory() as sess:
                result = await sess.execute(
                    select(table).where(
                        table.c.provider == provider,
                        table.c.user_id == effective_user_id,
                        table.c.service == service,
                    )
                )
                row = result.fetchone()
                if not row:
                    return None
                return dict(row._mapping)
        except Exception as e:
            log_debug(f"Error getting auth token: {e}")
            return None

    async def upsert_auth_token(self, token: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="auth_tokens", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create auth_tokens table")
            data = {**token}
            data["id"] = str(uuid4())
            data["user_id"] = data.get("user_id") or ""
            now = int(time.time())
            data.setdefault("created_at", now)
            data["updated_at"] = now
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    stmt = sqlite.insert(table).values(**data)
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["provider", "user_id", "service"],
                        set_={
                            "token_data": stmt.excluded.token_data,
                            "granted_scopes": stmt.excluded.granted_scopes,
                            "updated_at": stmt.excluded.updated_at,
                        },
                    )
                    await sess.execute(stmt)
            return data
        except Exception as e:
            log_debug(f"Error upserting auth token: {e}")
            return None

    async def delete_auth_token(self, provider: str, user_id: Optional[str], service: str) -> bool:
        try:
            table = await self._get_table(table_type="auth_tokens")
            if table is None:
                return False
            effective_user_id = user_id if user_id is not None else ""
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    result = await sess.execute(
                        table.delete().where(
                            table.c.provider == provider,
                            table.c.user_id == effective_user_id,
                            table.c.service == service,
                        )
                    )
                    return result.rowcount > 0  # type: ignore[attr-defined]
        except Exception as e:
            log_debug(f"Error deleting auth token: {e}")
            return False

    # -- Service Accounts methods --

    async def create_service_account(self, account_data: Dict[str, Any]) -> Dict[str, Any]:
        try:
            table = await self._get_table(table_type="service_accounts", create_table_if_not_found=True)
            if table is None:
                raise RuntimeError("Failed to get or create service_accounts table")
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    await sess.execute(table.insert().values(**account_data))
            return account_data
        except Exception as e:
            log_error(f"Error creating service account: {str(e)}")
            raise

    async def get_service_account(
        self, service_account_id: str, user_id: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="service_accounts")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                stmt = select(table).where(table.c.id == service_account_id)
                if user_id is not None:
                    stmt = stmt.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))
                result = await sess.execute(stmt)
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_debug(f"Error getting service account: {e}")
            return None

    async def get_service_account_by_token_hash(self, token_hash: str) -> Optional[Dict[str, Any]]:
        """Get the service account matching the given token hash.

        Re-raises on database errors (instead of returning None) so callers can
        distinguish an unknown token from an unavailable database.
        """
        table = await self._get_table(table_type="service_accounts")
        if table is None:
            # _get_table swallows connectivity errors and returns None, which is
            # indistinguishable from "table not created yet". Probe the connection so
            # a real outage propagates (fail closed) instead of reading as an unknown
            # token; a genuinely absent table returns None. Kept OUTSIDE the try below so
            # the structure matches the sync and postgres backends (all four fail closed).
            async with self.async_session_factory() as sess:
                await sess.execute(text("SELECT 1"))
            return None
        try:
            async with self.async_session_factory() as sess:
                result = await sess.execute(select(table).where(table.c.token_hash == token_hash))
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_error(f"Error getting service account by token hash: {str(e)}")
            raise

    async def get_service_account_by_name(self, name: str, include_revoked: bool = False) -> Optional[Dict[str, Any]]:
        try:
            table = await self._get_table(table_type="service_accounts")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                stmt = select(table).where(table.c.name == name)
                if not include_revoked:
                    stmt = stmt.where(table.c.revoked_at.is_(None))
                stmt = stmt.order_by(table.c.created_at.desc())
                result = await sess.execute(stmt)
                row = result.fetchone()
                return dict(row._mapping) if row else None
        except Exception as e:
            log_debug(f"Error getting service account by name: {e}")
            return None

    async def get_service_accounts(
        self,
        include_revoked: bool = True,
        limit: int = 20,
        page: int = 1,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        user_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        try:
            table = await self._get_table(table_type="service_accounts")
            if table is None:
                return [], 0
            async with self.async_session_factory() as sess:
                # Build base query with filters
                base_query = select(table)
                if not include_revoked:
                    base_query = base_query.where(table.c.revoked_at.is_(None))
                if user_id is not None:
                    base_query = base_query.where(or_(table.c.user_id == user_id, table.c.user_id.is_(None)))

                # Get total count
                count_stmt = select(func.count()).select_from(base_query.alias())
                count_result = await sess.execute(count_stmt)
                total_count = count_result.scalar() or 0

                # Calculate offset from page
                offset = (page - 1) * limit

                # Apply sorting
                sort_column = table.c[resolve_service_account_sort_column(sort_by)]
                order_by = sort_column.asc() if sort_order == "asc" else sort_column.desc()

                # Get paginated results
                stmt = base_query.order_by(order_by).limit(limit).offset(offset)
                result = await sess.execute(stmt)
                return [dict(row._mapping) for row in result.fetchall()], total_count
        except Exception as e:
            log_debug(f"Error listing service accounts: {e}")
            return [], 0

    async def _finish_scheduler_account_setup(self, account_id: str) -> None:
        from agno.db.sql.service_accounts import finish_scheduler_setup

        table = await self._get_table(table_type="service_accounts")
        if table is None:
            raise RuntimeError("Service account table is unavailable")
        async with self.async_session_factory() as sess, sess.begin():
            await sess.execute(finish_scheduler_setup(table, account_id))

    async def update_service_account(
        self, service_account_id: str, return_record: bool = True, **kwargs: Any
    ) -> Optional[Dict[str, Any]]:
        validate_service_account_update(kwargs)
        try:
            table = await self._get_table(table_type="service_accounts")
            if table is None:
                return None
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    await sess.execute(table.update().where(table.c.id == service_account_id).values(**kwargs))
            if not return_record:
                return None
            return await self.get_service_account(service_account_id)
        except Exception as e:
            log_debug(f"Error updating service account: {e}")
            return None

    async def delete_service_account(self, service_account_id: str) -> bool:
        try:
            table = await self._get_table(table_type="service_accounts")
            if table is None:
                return False
            async with self.async_session_factory() as sess:
                async with sess.begin():
                    result = await sess.execute(table.delete().where(table.c.id == service_account_id))
                    return result.rowcount > 0  # type: ignore[attr-defined]
        except Exception as e:
            log_debug(f"Error deleting service account: {e}")
            return False

    # --- Authorization ---
    # Async twins of the sync SQLite authz delegations: each resolves its table via the
    # normal schema-aware _get_table path (created on first use, honouring configured
    # schema/table-name overrides) and delegates to the shared agno.db.sql.authz async
    # functions over this backend's AsyncEngine.

    async def get_authz_policies(self, roles: List[str]) -> List[Tuple[str, str, str, str]]:
        table = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        return await authz_sql.aget_policies(self.db_engine, table, roles)

    async def get_authz_policies_for_resources(self, resources: List[str]) -> List[Tuple[str, str, str, str]]:
        table = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        return await authz_sql.aget_policies_for_resources(self.db_engine, table, resources)

    async def get_authz_role_policies(self, role: str) -> List[Tuple[str, str, str]]:
        table = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        return await authz_sql.aget_role_policies(self.db_engine, table, role)

    async def set_authz_role_policies(self, role: str, rows: List[Tuple[str, str, str]]) -> None:
        table = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        await authz_sql.aset_role_policies(self.db_engine, table, role, rows)

    async def upsert_authz_policy(self, *, role: str, resource: str, action: str, effect: str) -> None:
        table = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        await authz_sql.aupsert_policy(
            self.db_engine, table, role=role, resource=resource, action=action, effect=effect
        )

    async def delete_authz_policy(
        self, *, role: str, resource: Optional[str] = None, action: Optional[str] = None
    ) -> None:
        table = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        await authz_sql.adelete_policy(self.db_engine, table, role=role, resource=resource, action=action)

    async def get_authz_direct_roles(self, subject: str) -> List[str]:
        table = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return await authz_sql.aget_direct_roles(self.db_engine, table, subject)

    async def get_authz_direct_roles_many(self, subjects: List[str]) -> Dict[str, List[str]]:
        table = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return await authz_sql.aget_direct_roles_many(self.db_engine, table, subjects)

    async def list_authz_role_subjects(self, role: str) -> List[str]:
        table = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return await authz_sql.aget_role_subjects(self.db_engine, table, role)

    async def authz_name_is_role(self, name: str) -> bool:
        policy = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        grouping = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return await authz_sql.aname_is_role(self.db_engine, policy, grouping, name)

    async def assign_authz_role(self, subject: str, role: str) -> None:
        table = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        await authz_sql.aassign_role(self.db_engine, table, subject, role)

    async def unassign_authz_role(self, subject: str, role: str) -> None:
        table = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        await authz_sql.aunassign_role(self.db_engine, table, subject, role)

    async def replace_authz_subject_roles(self, subject: str, role: str) -> None:
        table = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        await authz_sql.areplace_subject_roles(self.db_engine, table, subject, role)

    async def list_authz_roles(self) -> List[str]:
        policy = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        grouping = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        return await authz_sql.alist_roles(self.db_engine, policy, grouping)

    async def delete_authz_role(self, role: str) -> None:
        policy = await self._get_table(table_type=AUTHZ_POLICY, create_table_if_not_found=True)
        grouping = await self._get_table(table_type=AUTHZ_GROUPING, create_table_if_not_found=True)
        meta = await self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        await authz_sql.adelete_role(self.db_engine, policy, grouping, meta, role)

    async def get_authz_role_meta(self, slug: str) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        return await authz_sql.aget_role_meta(self.db_engine, table, slug)

    async def list_authz_role_meta(self) -> List[Dict[str, Any]]:
        table = await self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        return await authz_sql.alist_role_meta(self.db_engine, table)

    async def upsert_authz_role_meta(self, slug: str, values: Dict[str, Any]) -> None:
        table = await self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        await authz_sql.aupsert_role_meta(self.db_engine, table, slug, values)

    async def delete_authz_role_meta(self, slug: str) -> None:
        table = await self._get_table(table_type=AUTHZ_ROLES, create_table_if_not_found=True)
        await authz_sql.adelete_role_meta(self.db_engine, table, slug)

    async def get_authz_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return await authz_sql.aget_user(self.db_engine, table, user_id)

    async def list_authz_users(
        self,
        limit: int = 1000,
        offset: int = 0,
        include_disabled: bool = True,
        search: Optional[str] = None,
        sort_by: str = "created_at",
        order: str = "desc",
    ) -> List[Dict[str, Any]]:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return await authz_sql.alist_users(
            self.db_engine, table, limit, offset, include_disabled, search, sort_by, order
        )

    async def count_authz_users(self, include_disabled: bool = True, search: Optional[str] = None) -> int:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return await authz_sql.acount_users(self.db_engine, table, include_disabled, search)

    async def count_authz_users_by_status(self) -> Dict[str, int]:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return await authz_sql.acount_users_by_status(self.db_engine, table)

    async def list_authz_user_ids(self, include_disabled: bool = True) -> List[str]:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return await authz_sql.alist_user_ids(self.db_engine, table, include_disabled)

    async def count_authz_users_by_day(
        self, starting_at: Optional[int] = None, ending_before: Optional[int] = None
    ) -> List[Dict[str, int]]:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return await authz_sql.acount_users_by_day(self.db_engine, table, starting_at, ending_before)

    async def upsert_authz_user(self, user_id: str, values: Dict[str, Any]) -> None:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        await authz_sql.aupsert_user(self.db_engine, table, user_id, values)

    async def set_authz_user_disabled(self, user_id: str, disabled: bool) -> None:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        await authz_sql.aset_user_disabled(self.db_engine, table, user_id, disabled)

    async def delete_authz_user(self, user_id: str) -> None:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        await authz_sql.adelete_user(self.db_engine, table, user_id)

    async def is_authz_user_disabled(self, user_id: str) -> bool:
        table = await self._get_table(table_type=AUTHZ_USERS, create_table_if_not_found=True)
        return await authz_sql.ais_user_disabled(self.db_engine, table, user_id)

    async def record_authz_audit_event(self, values: Dict[str, Any]) -> None:
        table = await self._get_table(table_type=AUTHZ_AUDIT, create_table_if_not_found=True)
        await authz_sql.arecord_event(self.db_engine, table, values)

    async def record_authz_decision(self, values: Dict[str, Any]) -> None:
        table = await self._get_table(table_type=AUTHZ_DECISIONS, create_table_if_not_found=True)
        await authz_sql.arecord_event(self.db_engine, table, values)

    async def read_authz_audit_events(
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
        table = await self._get_table(table_type=table_type, create_table_if_not_found=True)
        return await authz_sql.aread_events(
            self.db_engine, table, limit, offset, search, sort_by, order, search_columns=columns
        )

    async def count_authz_audit_events(self, search: Optional[str] = None, decisions: bool = False) -> int:
        table_type = AUTHZ_DECISIONS if decisions else AUTHZ_AUDIT
        columns = ["actor", "action", "target"]
        table = await self._get_table(table_type=table_type, create_table_if_not_found=True)
        return await authz_sql.acount_events(self.db_engine, table, search, search_columns=columns)

    # --- External agent transcripts ---

    async def append_transcript_entries(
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
        from sqlalchemy.dialects.sqlite import insert as transcript_insert

        from agno.db.transcripts import transcript_rows

        table = await self._get_table("transcripts", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Could not create transcript table")
        stmt = transcript_insert(table).on_conflict_do_nothing(
            index_elements=["framework", "project_key", "session_id", "subpath", "entry_uuid"]
        )
        async with self.async_session_factory() as sess, sess.begin():
            await sess.execute(text("BEGIN IMMEDIATE"))
            previous = await sess.execute(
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
            await sess.execute(stmt, rows)

    async def get_transcript_entries(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        import json

        table = await self._get_table("transcripts")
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
        async with self.async_session_factory() as sess:
            result = await sess.execute(stmt)
            return [json.loads(row[0]) for row in result.fetchall()]

    async def list_transcript_sessions(self, framework: str, project_key: str) -> List[Dict[str, Any]]:
        table = await self._get_table("transcripts")
        if table is None:
            return []
        stmt = (
            select(table.c.session_id, func.max(table.c.created_at).label("mtime"))
            .where(table.c.framework == framework, table.c.project_key == project_key, table.c.subpath == "")
            .group_by(table.c.session_id)
        )
        async with self.async_session_factory() as sess:
            result = await sess.execute(stmt)
            return [dict(row._mapping) for row in result.fetchall()]

    async def list_transcript_subpaths(self, framework: str, project_key: str, session_id: str) -> List[str]:
        table = await self._get_table("transcripts")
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
        async with self.async_session_factory() as sess:
            result = await sess.execute(stmt)
            return [row[0] for row in result.fetchall()]

    async def delete_transcript(
        self, framework: str, project_key: str, session_id: str, subpath: Optional[str] = None
    ) -> None:
        table = await self._get_table("transcripts")
        if table is None:
            return
        stmt = table.delete().where(
            table.c.framework == framework, table.c.project_key == project_key, table.c.session_id == session_id
        )
        if subpath is not None:
            stmt = stmt.where(table.c.subpath == subpath)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.execute(stmt)

    # --- Findings ---

    async def create_finding(self, data: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], bool]:
        from agno.db.sql.findings import insert_finding

        table = await self._get_table_on_first_use("findings", self.findings_table_name)
        sources = await self._get_table("sources") if data.get("evidence") else None
        goals = await self._get_table("goals")
        if table is None:
            raise ValueError("Findings table unavailable")
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(insert_finding, goals, table, sources, data)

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
        from agno.db.sql.findings import list_findings

        table = await self._get_table("findings")
        goals = await self._get_table("goals")
        if table is None:
            return [], 0
        async with self.async_session_factory() as sess:
            return await sess.run_sync(
                list_findings, goals, table, goal_id, acknowledged, pending_only, limit, page, company_only, routine_id
            )

    async def get_finding(self, finding_id: str) -> Optional[Dict[str, Any]]:
        from agno.db.sql.findings import read_finding

        table = await self._get_table("findings")
        goals = await self._get_table("goals")
        if table is None:
            return None
        async with self.async_session_factory() as sess:
            return await sess.run_sync(read_finding, goals, table, finding_id)

    async def acknowledge_finding(self, finding_id: str, user_id: Optional[str]) -> Optional[Dict[str, Any]]:
        from agno.db.sql.findings import acknowledge_finding

        table = await self._get_table("findings")
        goals = await self._get_table("goals")
        if table is None:
            return None
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(acknowledge_finding, goals, table, finding_id, user_id)

    async def acknowledge_goal_findings(
        self, goal_id: Optional[str], user_id: Optional[str], *, finding_id: Optional[str] = None
    ) -> int:
        from agno.db.sql.findings import acknowledge_goal_findings

        table = await self._get_table("findings")
        goals = await self._get_table("goals")
        if table is None:
            return 0
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(acknowledge_goal_findings, goals, table, goal_id, user_id, finding_id)

    async def record_finding_delivery(self, finding_id: str, delivery: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        from agno.db.sql.findings import record_finding_delivery

        table = await self._get_table("findings")
        goals = await self._get_table("goals")
        if table is None:
            return None
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(record_finding_delivery, goals, table, finding_id, delivery)

    # --- Sources ---

    async def create_source(self, source_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        from agno.db.sql.company import create_company_source

        table = await self._get_table(table_type="sources", create_table_if_not_found=True)
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        if table is None or goals is None:
            raise RuntimeError("Failed to get or create Company tables")
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(create_company_source, goals, table, source_data, reuse)

    async def get_source(
        self, source_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type="sources")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == source_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        async with self.async_session_factory() as sess:
            result = (await sess.execute(stmt)).fetchone()
            return source_record(result._mapping) if result else None

    async def get_sources(
        self,
        user_id: Optional[str] = None,
        limit: int = 20,
        page: int = 1,
        include_deleted: bool = False,
        goal_id: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], int]:
        if limit < 1 or page < 1:
            raise ValueError("limit and page must be positive")
        table = await self._get_table(table_type="sources")
        if table is None:
            return [], 0
        from agno.db.sql.company import active_parents

        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        stmt = active_parents(select(table), table, goals)
        if goal_id is not None:
            stmt = stmt.where(table.c.goal_id == goal_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        async with self.async_session_factory() as sess:
            total = (await sess.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
            stmt = stmt.order_by(table.c.created_at.desc(), table.c.id.desc()).limit(limit).offset((page - 1) * limit)
            rows = (await sess.execute(stmt)).fetchall()
            return [source_record(row._mapping) for row in rows], total

    async def record_source_read(self, source: Dict[str, Any], read_at: int) -> None:
        from agno.db.sql.company import record_sqlite_source_read

        goals = await self._get_table(table_type="goals")
        table = await self._get_table(table_type="sources")
        if table is None or goals is None:
            return
        async with self.db_engine.connect() as connection:
            await connection.run_sync(record_sqlite_source_read, goals, table, source, read_at)

    async def edit_source(
        self, original: Dict[str, Any], reference: str, config: Optional[Dict[str, Any]], *, binding: bool = False
    ) -> Dict[str, Any]:
        """Edit a Source only while its original configuration still holds."""
        from agno.db.sql.company import edit_company_source

        goals = await self._get_table(table_type="goals")
        table = await self._get_table(table_type="sources")
        if table is None or goals is None:
            raise LookupError("Source not found")
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(edit_company_source, goals, table, original, reference, config, binding)

    async def update_source(
        self, source_id: str, user_id: Optional[str] = None, **fields: Any
    ) -> Optional[Dict[str, Any]]:
        from agno.db.schemas.sources import source_update_fields

        table = await self._get_table(table_type="sources")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == source_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        async with self.async_session_factory() as sess, sess.begin():
            # Lock and read the row together, even when the driver already started a transaction.
            lock = stmt.values(updated_at=table.c.updated_at).returning(table)
            existing = (await sess.execute(lock)).mappings().first()
            if existing is None:
                return None
            fields = source_update_fields(existing, fields)
            result = (
                await sess.execute(stmt.values(**fields, updated_at=int(time.time())).returning(table))
            ).fetchone()
            return source_record(result._mapping) if result else None

    async def delete_source(self, source_id: str, user_id: Optional[str] = None) -> bool:
        table = await self._get_table(table_type="sources")
        if table is None:
            return False
        stmt = table.update().where(table.c.id == source_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        now = int(time.time())
        async with self.async_session_factory() as sess, sess.begin():
            result = (await sess.execute(stmt.values(deleted_at=now, updated_at=now).returning(table.c.id))).fetchone()
            return result is not None

    async def restore_source(self, source_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type="sources")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == source_id, table.c.deleted_at.is_not(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        async with self.async_session_factory() as sess, sess.begin():
            result = (
                await sess.execute(stmt.values(deleted_at=None, updated_at=int(time.time())).returning(table))
            ).fetchone()
            return source_record(result._mapping) if result else None

    # --- Company details ---

    async def get_company(self) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type="company")
        if table is None:
            return None
        async with self.async_session_factory() as sess:
            row = (await sess.execute(select(table).where(table.c.id == "company"))).first()
            return dict(row._mapping) if row is not None else None

    async def initialize_company(self, name: str = "Company", description: Optional[str] = None) -> Dict[str, Any]:
        from agno.db.sql.company import initialize_company_details

        table = await self._get_table(table_type="company", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Company details table is unavailable after provisioning")
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(lambda sync: initialize_company_details(sync, table, name, description))

    async def update_company(self, expected_updated_at: int, **fields: Any) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import update_company_details

        table = await self._get_table(table_type="company")
        if table is None:
            return None
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(lambda sync: update_company_details(sync, table, expected_updated_at, fields))

    # --- Goals ---

    async def sync_goal_declaration(
        self,
        seed: Dict[str, Any],
        declared_fields: set[str],
        sources: Optional[Dict[str, Any]] = None,
        *,
        routine_names: Optional[List[str]] = None,
    ) -> Tuple[Dict[str, Any], List[str], List[str]]:
        from agno.db.sql.declarations import sync_goal_declaration

        goals = await self._get_table_on_first_use("goals", self.goals_table_name)
        declarations = await self._get_table_on_first_use("goal_declarations", self.goal_declarations_table_name)
        table = await self._get_table_on_first_use("sources", self.sources_table_name) if sources else None
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(
                sync_goal_declaration, goals, declarations, seed, declared_fields, table, sources, routine_names
            )

    async def sync_routine_declarations(self, goal_id: str, routines: Dict[str, Any]) -> List[str]:
        from agno.db.sql.declarations import sync_routine_declarations

        table = await self._get_table_on_first_use("schedules", self.schedules_table_name) if routines else None
        runs = await self._get_table_on_first_use("schedule_runs", self.schedule_runs_table_name) if routines else None
        declarations = (
            await self._get_table_on_first_use("goal_declarations", self.goal_declarations_table_name)
            if routines
            else await self._get_table(table_type="goal_declarations")
        )
        if declarations is None:
            return []
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(sync_routine_declarations, table, runs, declarations, goal_id, routines)

    async def create_goal(self, goal_data: Dict[str, Any]) -> Dict[str, Any]:
        from agno.db.schemas.goals import goal_metadata

        goal_data = {**goal_data, "metadata": goal_metadata(goal_data.get("metadata"))}
        table = await self._get_table(table_type="goals", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Failed to get or create goals table")
        async with self.async_session_factory() as sess, sess.begin():
            result = (await sess.execute(table.insert().values(**goal_data).returning(table))).one()
            return dict(result._mapping)

    async def get_goal(
        self, goal_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type="goals")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == goal_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        async with self.async_session_factory() as sess:
            result = (await sess.execute(stmt)).fetchone()
            return dict(result._mapping) if result else None

    async def get_goals(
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
        table = await self._get_table(table_type="goals")
        if table is None:
            return [], 0
        stmt = select(table)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        async with self.async_session_factory() as sess:
            total = (await sess.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
            column = (
                func.coalesce(table.c.updated_at, table.c.created_at) if sort_by == "updated_at" else table.c.created_at
            )
            order = column.asc() if sort_order == "asc" else column.desc()
            tie = table.c.id.asc() if sort_order == "asc" else table.c.id.desc()
            stmt = stmt.order_by(order, tie).limit(limit).offset((page - 1) * limit)
            rows = (await sess.execute(stmt)).fetchall()
            return [dict(row._mapping) for row in rows], total

    async def update_goal(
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
        table = await self._get_table(table_type="goals")
        if table is None:
            return None
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(update_goal_row, table, goal_id, user_id, fields, expected_objective)

    async def get_goal_counts(self, goal_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        from agno.db.sql.company import goal_counts

        if not goal_ids:
            return {}
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = await self._get_table(table_type="tasks", create_table_if_not_found=True)
        # Counting never creates these tables: with none there are no Sources or Findings.
        sources = await self._table_if_created("sources")
        findings = await self._table_if_created("findings")
        async with self.async_session_factory() as sess:
            return await sess.run_sync(goal_counts, goals, projects, tasks, sources, findings, goal_ids)

    async def delete_goal(self, goal_id: str, user_id: Optional[str] = None, *, schedule_db: Any = None) -> bool:
        from agno.db.sql.company import archive_goal
        from agno.db.sql.goal_routines import archive_external_goal_schedules, shares_goal_transaction

        table = await self._get_table(table_type="goals")
        if table is None:
            return False
        goals = table
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = await self._get_table(table_type="tasks", create_table_if_not_found=True)
        scheduler = self if schedule_db is None else schedule_db
        local = shares_goal_transaction(self, scheduler)
        async with self.async_session_factory() as sess, sess.begin():
            archived = await sess.run_sync(
                archive_goal, goals, projects, tasks, goal_id, user_id, scheduler if local else None
            )
            if archived and not local:
                await archive_external_goal_schedules(scheduler, goal_id)
            return archived

    async def restore_goal(self, goal_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import restore_goal

        table = await self._get_table(table_type="goals")
        if table is None:
            return None
        goals = table
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = await self._get_table(table_type="tasks", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(restore_goal, goals, projects, tasks, goal_id, user_id)

    # --- Projects ---

    async def create_project(self, project_data: Dict[str, Any], reuse: bool = False) -> Dict[str, Any]:
        from agno.db.sql.company import lock_parent

        table = await self._get_table(table_type="projects", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Failed to get or create projects table")
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.run_sync(lock_parent, goals, table, project_data["goal_id"])
            if reuse:
                existing = (await sess.execute(select(table).where(table.c.id == project_data["id"]))).first()
                if existing is not None:
                    if existing._mapping["goal_id"] != project_data["goal_id"]:
                        raise ValueError("Project identity belongs to another Goal")
                    return dict(existing._mapping)
            result = (await sess.execute(table.insert().values(**project_data).returning(table))).one()
            return dict(result._mapping)

    async def get_project(
        self, project_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type="projects")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == project_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        async with self.async_session_factory() as sess:
            result = (await sess.execute(stmt)).fetchone()
            return dict(result._mapping) if result else None

    async def get_attention_candidates(
        self, *, projects: bool, tasks: bool, goal_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Read pending Company records and their parent status without initializing Company tables."""
        from agno.db.sql.company import attention_candidates

        project_table = await self._get_table(table_type="projects")
        task_table = await self._get_table(table_type="tasks") if tasks else None
        goals = await self._get_table(table_type="goals")
        async with self.async_session_factory() as sess:
            return await sess.run_sync(attention_candidates, project_table, task_table, goals, projects, goal_id)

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
        from agno.db.schemas.goals import company_sort
        from agno.db.sql.company import active_parents

        sort_by, sort_order = company_sort(sort_by, sort_order)
        if limit < 1 or page < 1:
            raise ValueError("limit and page must be positive")
        table = await self._get_table(table_type="projects")
        if table is None:
            return [], 0
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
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
        async with self.async_session_factory() as sess:
            total = (await sess.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
            column = (
                func.coalesce(table.c.updated_at, table.c.created_at) if sort_by == "updated_at" else table.c.created_at
            )
            order = column.asc() if sort_order == "asc" else column.desc()
            tie = table.c.id.asc() if sort_order == "asc" else table.c.id.desc()
            stmt = stmt.order_by(order, tie).limit(limit).offset((page - 1) * limit)
            rows = (await sess.execute(stmt)).fetchall()
            return [dict(row._mapping) for row in rows], total

    async def update_project(
        self, project_id: str, user_id: Optional[str] = None, expected_status: Optional[str] = None, **fields: Any
    ) -> Optional[Dict[str, Any]]:
        from agno.db.schemas.projects import validate_project_fields
        from agno.db.sql.company import lock_child

        validate_project_fields(fields)
        table = await self._get_table(table_type="projects")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == project_id, table.c.deleted_at.is_(None))
        if expected_status is not None:
            stmt = stmt.where(table.c.status == expected_status)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.run_sync(lock_child, goals, projects, table, project_id)
            result = (
                await sess.execute(stmt.values(**fields, updated_at=int(time.time())).returning(table))
            ).fetchone()
            return dict(result._mapping) if result else None

    async def get_project_counts(self, project_ids: List[str]) -> Dict[str, Dict[str, Any]]:
        from agno.db.sql.company import project_counts

        if not project_ids:
            return {}
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        tasks = await self._get_table(table_type="tasks", create_table_if_not_found=True)
        async with self.async_session_factory() as sess:
            return await sess.run_sync(project_counts, goals, projects, tasks, project_ids)

    async def delete_project(
        self, project_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None
    ) -> bool:
        from agno.db.sql.company import archive_project

        table = await self._get_table(table_type="projects")
        if table is None:
            return False
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = table
        tasks = await self._get_table(table_type="tasks", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(archive_project, goals, projects, tasks, project_id, user_id, updated_before)

    async def restore_project(self, project_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import restore_project

        table = await self._get_table(table_type="projects")
        if table is None:
            return None
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = table
        tasks = await self._get_table(table_type="tasks", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(restore_project, goals, projects, tasks, project_id, user_id)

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
        """Apply a lifecycle transition only if the observed state still matches."""
        from agno.db.schemas.projects import project_transition_fields
        from agno.db.schemas.tasks import _acceptance_count
        from agno.db.sql.company import lock_child, open_project_tasks

        table = await self._get_table(table_type="projects")
        if table is None:
            return None
        tasks_table = await self._get_table(table_type="tasks") if target == "done" else None
        tasks = await self._get_table(table_type="tasks") if auto_accept else None
        stmt = select(table).where(table.c.id == project_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.run_sync(lock_child, goals, projects, table, project_id)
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
                    task_histories: Sequence[Optional[List[Dict[str, Any]]]] = (
                        (
                            await sess.execute(
                                select(tasks.c.transitions).where(tasks.c.routine_id == auto_accept["routine_id"])
                            )
                        )
                        .scalars()
                        .all()
                    )
                    project_histories: Sequence[Optional[List[Dict[str, Any]]]] = (
                        (await sess.execute(select(table.c.transitions).where(table.c.id != project_id)))
                        .scalars()
                        .all()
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
            row = (await sess.execute(stmt)).fetchone()
            if row is None:
                return None
            existing = dict(row._mapping)
            open_tasks = []
            if tasks_table is not None:
                open_query = open_project_tasks(tasks_table, project_id)
                open_tasks = [dict(task._mapping) for task in (await sess.execute(open_query)).fetchall()]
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
            result = (await sess.execute(update.values(**fields).returning(table))).fetchone()
            return dict(result._mapping) if result else None

    async def add_goal_routine(self, goal_id: str, schedule_id: str) -> Dict[str, Any]:
        """Append a schedule id under the existing hierarchy write lock."""
        from agno.db.sql.company import link_goal_routine

        table = await self._get_table(table_type="goals", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Goals table unavailable")
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(link_goal_routine, table, goal_id, schedule_id)

    # --- Tasks ---

    async def create_task(
        self, task_data: Dict[str, Any], *, proposal_source: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        from agno.db.sql.company import existing_task_proposal, lock_parent, require_project, require_proposal_source

        table = await self._get_table(table_type="tasks", create_table_if_not_found=True)
        if table is None:
            raise RuntimeError("Failed to get or create tasks table")
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        sources = await self._get_table(table_type="sources") if proposal_source is not None else None
        async with self.async_session_factory() as sess, sess.begin():
            await sess.run_sync(lock_parent, goals, projects, task_data["goal_id"], task_data.get("project_id"))
            await sess.run_sync(require_project, projects, task_data.get("project_id"), task_data["goal_id"])
            if proposal_source is not None:
                await sess.run_sync(require_proposal_source, sources, task_data["goal_id"], proposal_source)
            proposal = await sess.run_sync(existing_task_proposal, table, task_data, proposal_source)
            if proposal is not None:
                return proposal
            await sess.run_sync(
                require_project,
                projects,
                task_data.get("project_id"),
                task_data["goal_id"],
                task_data.get("status", "backlog"),
                reject_proposed=task_data.get("status", "backlog") != "backlog",
            )
            if task_data.get("dedupe_key") is not None:
                from sqlalchemy.dialects.sqlite import insert

                stmt = (
                    insert(table)
                    .values(**task_data)
                    .on_conflict_do_nothing(index_elements=[table.c.goal_id, table.c.dedupe_key])
                    .returning(table)
                )
                result = (await sess.execute(stmt)).fetchone()
                if result is None:
                    existing = select(table).where(
                        table.c.goal_id == task_data["goal_id"],
                        table.c.dedupe_key == task_data["dedupe_key"],
                    )
                    result = (await sess.execute(existing)).one()
                return dict(result._mapping)
            result = (await sess.execute(table.insert().values(**task_data).returning(table))).one()
            return dict(result._mapping)

    async def get_task(
        self, task_id: str, user_id: Optional[str] = None, include_deleted: bool = False
    ) -> Optional[Dict[str, Any]]:
        table = await self._get_table(table_type="tasks")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == task_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        if not include_deleted:
            stmt = stmt.where(table.c.deleted_at.is_(None))
        async with self.async_session_factory() as sess:
            result = (await sess.execute(stmt)).fetchone()
            return dict(result._mapping) if result else None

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
        from agno.db.schemas.goals import company_sort
        from agno.db.schemas.tasks import FAILED_RUN_TASK_STATUSES
        from agno.db.sql.company import active_parents, needs_input_filter

        sort_by, sort_order = company_sort(sort_by, sort_order)
        if limit < 1 or page < 1:
            raise ValueError("limit and page must be positive")
        table = await self._get_table(table_type="tasks")
        if table is None:
            return [], 0
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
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
        async with self.async_session_factory() as sess:
            total = (await sess.execute(select(func.count()).select_from(stmt.subquery()))).scalar() or 0
            column = (
                func.coalesce(table.c.updated_at, table.c.created_at) if sort_by == "updated_at" else table.c.created_at
            )
            order = column.asc() if sort_order == "asc" else column.desc()
            tie = table.c.id.asc() if sort_order == "asc" else table.c.id.desc()
            stmt = stmt.order_by(order, tie).limit(limit).offset((page - 1) * limit)
            rows = (await sess.execute(stmt)).fetchall()
            return [dict(row._mapping) for row in rows], total

    async def update_task(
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
        table = await self._get_table(table_type="tasks")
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
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.run_sync(lock_child, goals, projects, table, task_id, moving_to=fields.get("project_id"))
            current = (
                (
                    await sess.execute(
                        select(table.c.goal_id, table.c.status, table.c.project_id, table.c.transitions).where(
                            table.c.id == task_id
                        )
                    )
                )
                .mappings()
                .first()
            )
            if current is not None and fields.get("project_id") is not None:
                fields.update(
                    await sess.run_sync(require_move, goals, projects, current, fields["project_id"], moved_by, goal_id)
                )
            result = (
                await sess.execute(stmt.values(**fields, updated_at=int(time.time())).returning(table))
            ).fetchone()
            return dict(result._mapping) if result else None

    async def delete_task(
        self, task_id: str, user_id: Optional[str] = None, updated_before: Optional[int] = None
    ) -> bool:
        from agno.db.sql.company import lock_child

        table = await self._get_table(table_type="tasks")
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
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.run_sync(lock_child, goals, projects, table, task_id)
            result = (await sess.execute(stmt.values(deleted_at=now, updated_at=now).returning(table.c.id))).fetchone()
            return result is not None

    async def restore_task(self, task_id: str, user_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import lock_child, task_restore_fields

        table = await self._get_table(table_type="tasks")
        if table is None:
            return None
        stmt = table.update().where(table.c.id == task_id, table.c.deleted_at.is_not(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            await sess.run_sync(lock_child, goals, projects, table, task_id, restoring=True)
            existing = (await sess.execute(select(table).where(table.c.id == task_id))).mappings().first()
            if existing is None:
                return None
            result = (
                await sess.execute(stmt.values(**task_restore_fields(dict(existing))).returning(table))
            ).fetchone()
            return dict(result._mapping) if result else None

    async def change_task_context(
        self,
        task_id: str,
        add: Optional[List[Dict[str, Any]]] = None,
        remove: Optional[List[str]] = None,
        expected_status: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        from agno.db.sql.company import change_task_context

        table = await self._get_table(table_type="tasks")
        if table is None:
            return None
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            return await sess.run_sync(
                change_task_context, goals, projects, table, task_id, add, remove, expected_status
            )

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
        from agno.db.schemas.tasks import task_run_fields
        from agno.db.sql.company import lock_child

        table = await self._get_table(table_type="tasks")
        if table is None:
            return None
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            try:
                await sess.run_sync(lock_child, goals, projects, table, task_id, reject_cancelled=True)
            except ValueError:
                return None
            row = (
                await sess.execute(select(table).where(table.c.id == task_id, table.c.deleted_at.is_(None)))
            ).fetchone()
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
            row = (await sess.execute(stmt)).fetchone()
            return dict(row._mapping) if row else None

    async def complete_task_run(
        self,
        task_id: str,
        job_id: str,
        result: Dict[str, Any],
        expected_transitions: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[Dict[str, Any]]:
        from sqlalchemy import JSON, or_

        from agno.db.schemas.tasks import task_run_end_fields

        table = await self._get_table(table_type="tasks")
        if table is None:
            return None
        async with self.async_session_factory() as sess, sess.begin():
            row = (
                await sess.execute(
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
            row = (await sess.execute(stmt)).fetchone()
            return dict(row._mapping) if row else None

    async def count_company_acceptances(
        self, routine_id: str, policy: str, exclude_task_id: str, user_id: Optional[str] = None
    ) -> int:
        """Count accepted Tasks and completed Projects, including archived records."""
        from agno.db.schemas.tasks import _acceptance_count

        table = await self._get_table(table_type="tasks")
        projects = await self._get_table(table_type="projects")
        if table is None:
            return 0
        stmt = select(table.c.transitions).where(table.c.routine_id == routine_id, table.c.id != exclude_task_id)
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        async with self.async_session_factory() as sess:
            histories: Sequence[Optional[List[Dict[str, Any]]]] = (await sess.execute(stmt)).scalars().all()
            if projects is not None:
                project_stmt = select(projects.c.transitions)
                if user_id is not None:
                    project_stmt = project_stmt.where(projects.c.user_id == user_id)
                histories = list(histories) + list((await sess.execute(project_stmt)).scalars().all())
        return _acceptance_count(histories, routine_id, policy)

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
        """Apply a lifecycle transition only if the observed state still matches."""
        from agno.db.schemas.tasks import _acceptance_count, task_transition_fields
        from agno.db.sql.company import checked_task_transition, lock_child, require_open_room, require_project

        table = await self._get_table(table_type="tasks")
        if table is None:
            return None
        stmt = select(table).where(table.c.id == task_id, table.c.deleted_at.is_(None))
        if user_id is not None:
            stmt = stmt.where(table.c.user_id == user_id)
        goals = await self._get_table(table_type="goals", create_table_if_not_found=True)
        projects = await self._get_table(table_type="projects", create_table_if_not_found=True)
        async with self.async_session_factory() as sess, sess.begin():
            if auto_accept is not None:
                await sess.run_sync(lock_child, goals, projects, table, task_id)
                if expected_updated_at is _UNSET_UPDATED_AT or goals is None:
                    raise ValueError("Automatic acceptance requires expected_updated_at and a Goal")
                if target == "ready":
                    await sess.run_sync(require_open_room, table, task_id, auto_accept)
                # A policy with no lifetime count has nothing to compare, so no history is read for it.
                if "max_acceptances" in auto_accept:
                    prior: Sequence[Optional[List[Dict[str, Any]]]] = (
                        (
                            await sess.execute(
                                select(table.c.transitions).where(
                                    table.c.routine_id == auto_accept["routine_id"], table.c.id != task_id
                                )
                            )
                        )
                        .scalars()
                        .all()
                    )
                    if projects is not None:
                        prior = list(prior) + list((await sess.execute(select(projects.c.transitions))).scalars().all())
                    if (
                        _acceptance_count(prior, auto_accept["routine_id"], auto_accept["policy"])
                        >= auto_accept["max_acceptances"]
                    ):
                        raise ValueError("Routine acceptance limit reached")
            row = (await sess.execute(stmt)).fetchone()
            if row is None:
                return None
            existing = dict(row._mapping)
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
            else:
                await sess.run_sync(lock_child, goals, projects, table, task_id)
            await sess.run_sync(
                require_project,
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
            result = (await sess.execute(update.values(**fields).returning(table))).fetchone()
            return checked_task_transition(result, expected_revision)
