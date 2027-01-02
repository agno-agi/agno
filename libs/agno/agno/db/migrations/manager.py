import importlib
from typing import Optional, Union

from packaging import version as packaging_version
from packaging.version import Version

from agno.db.base import AsyncBaseDb, BaseDb
from agno.utils.log import log_error, log_info, log_warning

# The Company tables are migrated together and before every other table. Their migration can refuse
# a database, and a database it refuses is then left as it was.
_COMPANY_TABLE_ATTRS = {
    "goals": "goals_table_name",
    "sources": "sources_table_name",
    "projects": "projects_table_name",
    "tasks": "tasks_table_name",
}

# Every table type the manager migrates, with the db attribute that holds the table's name.
TABLE_TYPE_TO_ATTR = {
    **_COMPANY_TABLE_ATTRS,
    "memories": "memory_table_name",
    "sessions": "session_table_name",
    "metrics": "metrics_table_name",
    "evals": "eval_table_name",
    "knowledge": "knowledge_table_name",
    "approvals": "approvals_table_name",
    "components": "components_table_name",
    "schedules": "schedules_table_name",
    "schedule_runs": "schedule_runs_table_name",
    "learnings": "learnings_table_name",
    "compactions": "compactions_table_name",
    "service_accounts": "service_accounts_table_name",
}

_CREDENTIALS_VERSION = packaging_version.parse("3.3.6")
_BEFORE_CREDENTIALS = packaging_version.parse("3.3.0")
_COMPANY_RENAME_VERSION = packaging_version.parse("3.3.0")
_BEFORE_COMPANY_RENAME = packaging_version.parse("3.0.0")


def _can_migrate_knowledge_catalog(db: Optional[Union[BaseDb, AsyncBaseDb]]) -> bool:
    """Only the 3.0.0 migration adds a missing column to the PostgreSQL knowledge catalog."""
    from agno.db.postgres import PostgresDb
    from agno.db.postgres.schemas import KNOWLEDGE_TABLE_SCHEMA
    from agno.db.postgres.utils import _get_table_columns

    if not isinstance(db, PostgresDb):
        return False
    version = db.get_latest_schema_version(db.knowledge_table_name)
    if not version or Version(version) >= Version("3.0.0"):
        return False
    columns = _get_table_columns(db.db_engine, db.knowledge_table_name, db.db_schema)
    expected = {name for name in KNOWLEDGE_TABLE_SCHEMA if not name.startswith("_")}
    return expected - columns == {"user_id"}


class MigrationManager:
    """Manager class to handle database migrations"""

    available_versions: list[tuple[str, Version]] = [
        ("v2_0_0", packaging_version.parse("2.0.0")),
        ("v2_3_0", packaging_version.parse("2.3.0")),
        ("v2_5_0", packaging_version.parse("2.5.0")),
        ("v2_5_6", packaging_version.parse("2.5.6")),
        ("v3_0_0", packaging_version.parse("3.0.0")),
        ("v3_3_0", packaging_version.parse("3.3.0")),
        ("v3_3_6", _CREDENTIALS_VERSION),
    ]

    def __init__(self, db: Union[AsyncBaseDb, BaseDb]):
        self.db = db

    @property
    def latest_schema_version(self) -> Version:
        return self.available_versions[-1][1]

    def _invalidate_table(self, table_name: str) -> None:
        invalidate = getattr(self.db, "_invalidate_table_cache", None)
        if invalidate is not None:
            invalidate(table_name)

    async def up(self, target_version: Optional[str] = None, table_type: Optional[str] = None, force: bool = False):
        """Handle executing an up migration.

        Args:
            target_version: The version to migrate to, e.g. "v3.0.0". If not provided, the latest available version will be used.
            table_type: The type of table to migrate. If not provided, all table types will be considered.
        """

        # If not target version is provided, use the latest available version
        if not target_version:
            _target_version = self.latest_schema_version
            log_info(
                f"No target version provided. Will migrate to the latest available version: {str(_target_version)}"
            )
        else:
            _target_version = packaging_version.parse(target_version)

        # Mapping from table_type to db attribute name
        _table_type_to_attr = TABLE_TYPE_TO_ATTR

        # Select tables to migrate
        if table_type:
            if table_type not in _table_type_to_attr:
                log_warning(f"Invalid table type: {table_type}. Use one of: {', '.join(_table_type_to_attr.keys())}")
                return
            tables = [(table_type, getattr(self.db, _table_type_to_attr[table_type]))]
        else:
            tables = [(tt, getattr(self.db, attr)) for tt, attr in _table_type_to_attr.items()]

        # Handle migrations for each table separately (extend in future if needed):
        for table_type, table_name in tables:
            if isinstance(self.db, AsyncBaseDb):
                raw_version = await self.db.get_latest_schema_version(table_name)
            else:
                raw_version = self.db.get_latest_schema_version(table_name)

            if raw_version is None:
                log_warning(
                    f"Skipping migration for table {table_name}: the adapter returned no schema version. "
                    "Migrations will NOT run for this table. Adapters must return their stamped version, "
                    'or "2.0.0" when nothing is stamped yet.'
                )
                continue
            current_version = packaging_version.parse(raw_version)

            # A Company table is stamped current when it is created, so its stamp cannot be trusted while
            # a table waits to be renamed or a Company file waits to be moved.
            if (
                table_type in _COMPANY_TABLE_ATTRS
                and current_version >= _COMPANY_RENAME_VERSION <= _target_version
                and (await self._company_rename_pending() or await self._company_files_pending())
            ):
                current_version = _BEFORE_COMPANY_RENAME

            # A compactions table created by a 3.3.0 development build is stamped current and can still
            # be without the owner column, so its stamp is not trusted while the column is missing.
            if (
                table_type == "compactions"
                and current_version >= _COMPANY_RENAME_VERSION <= _target_version
                and await self._compaction_owner_pending()
            ):
                current_version = _BEFORE_COMPANY_RENAME

            # The parent can be stamped at creation before the optional credential tables exist.
            if table_type == "service_accounts":
                from agno.db.migrations.versions.v3_3_6 import credentials_pending, supports_credentials

                if _target_version < _CREDENTIALS_VERSION or not supports_credentials(self.db):
                    continue
                if current_version == _CREDENTIALS_VERSION and await credentials_pending(self.db):
                    current_version = _BEFORE_CREDENTIALS
                # Earlier migrations predate support for this table type.
                current_version = max(current_version, _BEFORE_CREDENTIALS)

            # If the target version is less or equal to the current version, no migrations needed
            if _target_version <= current_version and not force:
                log_info(
                    f"Skipping migration: the version of table '{table_name}' ({current_version}) is less or equal to the target version ({_target_version})."
                )
                continue

            log_info(
                f"Starting database migration for table {table_name}. Current version: {current_version}. Target version: {_target_version}."
            )

            # Find files after the current version
            latest_version = None
            for version, normalised_version in self.available_versions:
                if normalised_version > current_version:
                    if target_version and normalised_version > _target_version:
                        break

                    log_info(f"Applying migration {normalised_version} on {table_name}")
                    try:
                        migration_executed = await self._up_migration(version, table_type, table_name)
                    except BaseException:
                        # A partial migration may have changed the table shape
                        self._invalidate_table(table_name)
                        raise
                    if migration_executed:
                        # The migration changed the table shape; the next
                        # access must re-resolve it. No-op steps keep the cache.
                        self._invalidate_table(table_name)
                    # False means "nothing to migrate" — failures raise and abort
                    # before stamping, so no-ops still advance the stamp.
                    latest_version = normalised_version.public
                    if migration_executed:
                        log_info(f"Successfully applied migration {normalised_version} on table {table_name}")
                    else:
                        log_info(f"Skipping application of migration {normalised_version} on table {table_name}")

            if latest_version:
                log_info(f"Storing version {latest_version} in database for table {table_name}")
                if isinstance(self.db, AsyncBaseDb):
                    await self.db.upsert_schema_version(table_name, latest_version)
                else:
                    self.db.upsert_schema_version(table_name, latest_version)
                log_info(f"Successfully stored version {latest_version} in database for table {table_name}")
            log_info("----------------------------------------------------------")

    async def _company_rename_pending(self) -> bool:
        """Whether a Company table still has its 3.2.0 name or columns."""
        from agno.db.migrations.versions import v3_3_0

        if isinstance(self.db, AsyncBaseDb):
            return await v3_3_0.acompany_rename_pending(self.db)
        return v3_3_0.company_rename_pending(self.db)

    async def _compaction_owner_pending(self) -> bool:
        """Whether the compactions table exists without its owner column."""
        from agno.db.migrations.versions import v3_3_0

        if isinstance(self.db, AsyncBaseDb):
            return await v3_3_0.acompaction_owner_pending(self.db)
        return v3_3_0.compaction_owner_pending(self.db)

    async def _company_files_pending(self) -> bool:
        """Whether Company files still wait in their namespaces from before 3.3.0."""
        from agno.db.migrations.versions import v3_3_0

        return await v3_3_0.acompany_files_pending(self.db)

    async def _up_migration(self, version: str, table_type: str, table_name: str) -> bool:
        """Run the database-specific logic to handle an up migration.

        Args:
            version: The version to migrate to, e.g. "v3.0.0"
        """
        migration_module = importlib.import_module(f"agno.db.migrations.versions.{version}")

        try:
            if isinstance(self.db, AsyncBaseDb):
                return await migration_module.async_up(self.db, table_type, table_name)
            else:
                return migration_module.up(self.db, table_type, table_name)
        except Exception as e:
            log_error(f"Error running migration to version {version}: {str(e)}")
            raise

    async def down(self, target_version: str, table_type: Optional[str] = None, force: bool = False):
        """Handle executing a down migration.

        Args:
            target_version: The version to migrate to. e.g. "v2.3.0"
            table_type: The type of table to migrate. If not provided, all table types will be considered.
        """
        _target_version = packaging_version.parse(target_version)

        # Mapping from table_type to db attribute name
        _table_type_to_attr = TABLE_TYPE_TO_ATTR

        # Select tables to migrate
        if table_type:
            if table_type not in _table_type_to_attr:
                log_warning(f"Invalid table type: {table_type}. Use one of: {', '.join(_table_type_to_attr.keys())}")
                return
            tables = [(table_type, getattr(self.db, _table_type_to_attr[table_type]))]
        else:
            tables = [(tt, getattr(self.db, attr)) for tt, attr in _table_type_to_attr.items()]

        for table_type, table_name in tables:
            if isinstance(self.db, AsyncBaseDb):
                raw_version = await self.db.get_latest_schema_version(table_name)
            else:
                raw_version = self.db.get_latest_schema_version(table_name)

            if raw_version is None:
                log_info(f"Skipping down migration: No version found for table {table_name}.")
                continue
            current_version = packaging_version.parse(raw_version)

            if _target_version >= current_version and not force:
                log_warning(
                    f"Skipping down migration: the version of table '{table_name}' ({current_version}) is less or equal to the target version ({_target_version})."
                )
                continue

            any_migration_executed = False
            # Run down migration for all versions between target and current (include down of current version)
            # Apply down migrations in reverse order to ensure dependencies are met
            for version, normalised_version in reversed(self.available_versions):
                if normalised_version > _target_version:
                    log_info(f"Reverting migration {normalised_version} on table {table_name}")
                    try:
                        migration_executed = await self._down_migration(version, table_type, table_name)
                    except BaseException:
                        # A partial revert may have changed the table shape
                        self._invalidate_table(table_name)
                        raise
                    if migration_executed:
                        self._invalidate_table(table_name)
                    if migration_executed:
                        any_migration_executed = True
                        log_info(f"Successfully reverted migration {normalised_version} on table {table_name}")
                    else:
                        log_info(f"Skipping revert of migration {normalised_version} on table {table_name}")

            if any_migration_executed:
                log_info(f"Storing version {_target_version} in database for table {table_name}")
                if isinstance(self.db, AsyncBaseDb):
                    await self.db.upsert_schema_version(table_name, _target_version.public)
                else:
                    self.db.upsert_schema_version(table_name, _target_version.public)
                log_info(f"Successfully stored version {_target_version} in database for table {table_name}")

    async def _down_migration(self, version: str, table_type: str, table_name: str) -> bool:
        """Run the database-specific logic to handle a down migration.

        Args:
            version: The version to migrate to, e.g. "v3.0.0"
        """
        migration_module = importlib.import_module(f"agno.db.migrations.versions.{version}")
        try:
            if isinstance(self.db, AsyncBaseDb):
                return await migration_module.async_down(self.db, table_type, table_name)
            else:
                return migration_module.down(self.db, table_type, table_name)
        except Exception as e:
            log_error(f"Error running migration to version {version}: {str(e)}")
            raise
