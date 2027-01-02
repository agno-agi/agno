from typing import TYPE_CHECKING, Optional, Union

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)
from fastapi.responses import JSONResponse
from packaging import version

from agno.db.base import AsyncBaseDb, BaseDb
from agno.db.migrations.manager import MigrationManager
from agno.exceptions import AgnoError
from agno.os.auth import get_authentication_dependency
from agno.os.schema import (
    BadRequestResponse,
    InternalServerErrorResponse,
    NotFoundResponse,
    UnauthenticatedResponse,
    ValidationErrorResponse,
)
from agno.os.settings import AgnoAPISettings
from agno.os.utils import AgnoHTTPException
from agno.remote.base import RemoteDb
from agno.utils.log import log_error, log_info

if TYPE_CHECKING:
    from agno.os.app import AgentOS

_MigrationTarget = tuple[Union[BaseDb, AsyncBaseDb, RemoteDb], Optional[str]]


def _catalog_key(db: Union[BaseDb, AsyncBaseDb]) -> tuple[str, Optional[str], str]:
    """An explicit database ID can be shared by catalogs in different schemas."""
    return db.id, getattr(db, "db_schema", None), db.knowledge_table_name


def get_database_router(
    os: "AgentOS",
    settings: AgnoAPISettings = AgnoAPISettings(),
) -> APIRouter:
    """Create the database router with comprehensive OpenAPI documentation."""
    router = APIRouter(
        dependencies=[Depends(get_authentication_dependency(settings))],
        responses={
            400: {"description": "Bad Request", "model": BadRequestResponse},
            401: {"description": "Unauthorized", "model": UnauthenticatedResponse},
            404: {"description": "Not Found", "model": NotFoundResponse},
            422: {"description": "Validation Error", "model": ValidationErrorResponse},
            500: {"description": "Internal Server Error", "model": InternalServerErrorResponse},
        },
    )

    def _migration_targets(db_id: Optional[str] = None) -> dict[str, _MigrationTarget]:
        """Use the same discovered collections as startup, including those from the registry."""
        # Preserve get_db's first match for a named database and migrate-all's last match per ID.
        targets: dict[str, _MigrationTarget] = {
            key: (dbs[0] if db_id else dbs[-1], None) for key, dbs in os.dbs.items() if dbs
        }
        company_db = getattr(os, "_company_db", None)
        if company_db is not None and not any(db is company_db for dbs in os.dbs.values() for db in dbs):
            # A separate Company database can have the id of a registered one.
            name = company_db.id if company_db.id not in targets else f"{company_db.id} (Company)"
            targets[name] = (company_db, None)

        # A full migration already covers the database's configured knowledge table.
        catalogs = {_catalog_key(db) for db, _ in targets.values() if not isinstance(db, RemoteDb)}
        for knowledge in os.knowledge_instances:
            catalog_db = knowledge.contents_db
            if catalog_db is None:
                continue
            if isinstance(catalog_db, RemoteDb):
                targets.setdefault(catalog_db.id, (catalog_db, None))
                continue
            key = _catalog_key(catalog_db)
            if key in catalogs:
                continue
            catalogs.add(key)
            name, schema, table = key
            if name in targets:
                name = f"{name} ({schema}.{table})" if schema else f"{name} ({table})"
            targets[name] = (catalog_db, "knowledge")
        if db_id is not None:
            return {name: target for name, target in targets.items() if target[0].id == db_id}
        return targets

    async def _migrate_single_db(db, target_version: Optional[str], table_type: Optional[str]) -> None:
        """Limit migrations on a Knowledge-only connection to its catalog."""
        manager = MigrationManager(db)
        if target_version:
            table = db.knowledge_table_name if table_type == "knowledge" else db.session_table_name
            if isinstance(db, AsyncBaseDb):
                current_version = await db.get_latest_schema_version(table)
            else:
                current_version = db.get_latest_schema_version(table)
            if version.parse(target_version) < version.parse(current_version):
                await manager.down(target_version, table_type=table_type)
                return
        await manager.up(target_version, table_type=table_type)

    async def _start_company() -> None:
        """Start Company if the start could not, now that its database may be migrated.

        The answer of the migrate endpoint is about the migration. A Company that still cannot start
        is logged, as it is when AgentOS starts.
        """
        if getattr(os, "_company_start_pending", False):
            from agno.company.bootstrap import _start_company as start_company

            try:
                await start_company(os)
            except Exception as exc:
                log_error(f"Company did not start after the migration: {type(exc).__name__}: {exc}")

    @router.post(
        "/databases/all/migrate",
        tags=["Database"],
        operation_id="migrate_all_databases",
        summary="Migrate All Databases",
        description=(
            "Migrate all database schemas to the given target version. "
            "If a target version is not provided, all databases will be migrated to the latest version. "
            "On a Knowledge-only database, only the catalog is migrated. A separate Company database is migrated too. "
            "If Company was waiting for a migration, it starts afterwards without a restart."
        ),
        responses={
            200: {
                "description": "All databases migrated successfully",
                "content": {
                    "application/json": {
                        "example": {"message": "All databases migrated successfully to version 3.0.0"},
                    }
                },
            },
            500: {"description": "Failed to migrate databases", "model": InternalServerErrorResponse},
        },
    )
    async def migrate_all_databases(target_version: Optional[str] = None):
        """Migrate all local databases. Remote databases are skipped and listed in the response."""
        all_dbs = _migration_targets()
        local_dbs = {name: target for name, target in all_dbs.items() if not isinstance(target[0], RemoteDb)}
        skipped_dbs = [db_id for db_id in all_dbs if db_id not in local_dbs]
        if skipped_dbs:
            log_info(f"Skipping migration for remote databases: {', '.join(skipped_dbs)}")
        failed_dbs: dict[str, str] = {}

        for db_id, (db, table_type) in local_dbs.items():
            try:
                await _migrate_single_db(db, target_version, table_type)
            except Exception as e:
                failed_dbs[db_id] = str(e)

        await _start_company()
        version_msg = f"version {target_version}" if target_version else "latest version"
        migrated_count = len(local_dbs) - len(failed_dbs)

        if failed_dbs:
            content = {
                "message": f"Migrated {migrated_count}/{len(local_dbs)} databases to {version_msg}",
                "failed": failed_dbs,
            }
            if skipped_dbs:
                content["skipped"] = skipped_dbs
            return JSONResponse(content=content, status_code=207)  # Multi-Status

        content = {"message": f"All databases migrated successfully to {version_msg}"}
        if skipped_dbs:
            content["skipped"] = skipped_dbs
        return JSONResponse(content=content, status_code=200)

    @router.post(
        "/databases/{db_id}/migrate",
        tags=["Database"],
        operation_id="migrate_database",
        summary="Migrate Database",
        description=(
            "Migrate the given database schema to the given target version. "
            "If a target version is not provided, the database will be migrated to the latest version. "
            "Separate Knowledge and Company database IDs are accepted too. "
            "If Company was waiting for a migration, it starts afterwards without a restart."
        ),
        responses={
            200: {
                "description": "Database migrated successfully",
                "content": {
                    "application/json": {
                        "example": {"message": "Database migrated successfully to version 3.0.0"},
                    }
                },
            },
            404: {"description": "Database not found", "model": NotFoundResponse},
            500: {"description": "Failed to migrate database", "model": InternalServerErrorResponse},
        },
    )
    async def migrate_database(db_id: str, target_version: Optional[str] = None):
        targets = _migration_targets(db_id)
        if not targets:
            raise HTTPException(status_code=404, detail=f"No database found with id '{db_id}'")

        local = [(db, table_type) for db, table_type in targets.values() if not isinstance(db, RemoteDb)]
        if not local:
            raise HTTPException(
                status_code=400,
                detail=f"Database '{db_id}' is remote; run the migration on the AgentOS that owns it instead.",
            )

        try:
            for db, table_type in local:
                await _migrate_single_db(db, target_version, table_type)
            await _start_company()

            version_msg = f"version {target_version}" if target_version else "latest version"
            return JSONResponse(
                content={"message": f"Database migrated successfully to {version_msg}"}, status_code=200
            )
        except HTTPException:
            raise
        except AgnoError as e:
            raise AgnoHTTPException(e, detail=f"Failed to migrate database: {str(e)}")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to migrate database: {str(e)}")

    return router
