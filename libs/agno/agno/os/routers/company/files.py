"""Read-only routes over a Task's files, and over the notes Agno 3.3.0 kept in the Company file system."""

import asyncio
from typing import Any, Awaitable, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query

from agno.company.execution import _call
from agno.company.files import LIST_ENTRIES, READ_CHARS, CompanyFiles
from agno.company.filesystem import company_folder
from agno.db.base import AsyncBaseDb
from agno.fs._paths import MAX_PATH_CHARS, MAX_SEGMENT_CHARS, MAX_SEGMENTS, normalize_path
from agno.fs.errors import InvalidPathError
from agno.os.auth import get_authentication_dependency
from agno.os.middleware.user_scope import get_scoped_user_id
from agno.os.routers.company.schema import MIGRATION_REQUIRED_RESPONSE, CompanyFileReadResponse, WikiPageResponse
from agno.os.schema import PaginatedResponse, PaginationInfo


def get_company_files_router(agent_os: Any) -> APIRouter:
    """Build the file routes.

    A Task's files are a folder of the Company file tree. Agno 3.3.0 also kept Super Agent's notes
    in the Company file system, under notes/. Those files stay there and are read here. Nothing
    writes them: Super Agent's notes are the FileSystem given as ``OSManager(notes=...)``.
    """
    router = APIRouter(
        prefix="/company",
        responses=MIGRATION_REQUIRED_RESPONSE,
        tags=["Company files"],
        dependencies=[Depends(get_scoped_user_id)],
    )
    auth = get_authentication_dependency(agent_os.settings)
    db = agent_os._company_db
    files = CompanyFiles(db)

    def path_rules(folder: str) -> str:
        """What a path inside the folder must look like. The tree's limits count the folder's own name."""
        return (
            f"Invalid file path. A path is at most {MAX_PATH_CHARS - len(folder) - 1} characters and "
            f"{MAX_SEGMENTS - folder.count('/') - 1} names deep, each name at most {MAX_SEGMENT_CHARS} characters, "
            "with no '.' or '..' names, no backslashes and no control characters."
        )

    async def tree(folder: str, call: Awaitable[Dict[str, Any]]) -> Dict[str, Any]:
        try:
            return await call
        except NotImplementedError:
            raise HTTPException(503, "Company files are not supported by the configured database")
        except InvalidPathError:
            # The tree's own message names the whole tree path. The caller sent a path inside the folder.
            raise HTTPException(422, path_rules(folder))
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    async def task_folder(task_id: str) -> str:
        """The folder of a Task the Task route would return. Any other Task is not found."""
        if db is None:
            raise HTTPException(503, "Company requires a database")
        try:
            task = await _call(db, "get_task", task_id)
        except NotImplementedError:
            raise HTTPException(503, "Company tasks not supported by the configured database")
        if task is None:
            raise HTTPException(404, "Task not found")
        return f"tasks/{task['id']}"

    async def old_notes(method: str, path: str = "") -> Any:
        """Call the folder Agno 3.3.0 kept notes in."""
        if db is None:
            raise HTTPException(503, "Company requires a database")
        try:
            # The limits of the tree count the folder's own name, as they did when the tree held notes/.
            args = (normalize_path(f"notes/{path}")[len("notes/") :],) if path else ()
            folder = company_folder(db, "notes")
            if isinstance(db, AsyncBaseDb):
                return await getattr(folder, "a" + method)(*args)
            return await asyncio.to_thread(getattr(folder, method), *args)
        except NotImplementedError:
            raise HTTPException(503, "Company files are not supported by the configured database")
        except InvalidPathError:
            raise HTTPException(422, path_rules("notes"))

    def named(folder: str, entry: Dict[str, Any]) -> Dict[str, Any]:
        """A file's details with its path inside the folder, which is the path the read route takes."""
        return {
            "path": entry["path"][len(folder) + 1 :],
            "size_bytes": entry["size_bytes"],
            "version": entry["version"],
            "updated_at": entry["updated_at"],
        }

    async def listing(folder: str, limit: int, page: int) -> PaginatedResponse:
        # The tree lists LIST_ENTRIES files a page and limit is at most that, so one page here spans up to two.
        start = (page - 1) * limit
        tree_page, skip = start // LIST_ENTRIES + 1, start % LIST_ENTRIES
        rows: List[Dict[str, Any]] = []
        while True:
            result = await tree(folder, files.alist(folder, tree_page))
            rows.extend(result["files"])
            if len(rows) >= skip + limit or "next_page" not in result:
                break
            tree_page += 1
        total = result["total"]
        return PaginatedResponse(
            data=[named(folder, row) for row in rows[skip : skip + limit]],
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    async def reading(folder: str, path: str, offset: int) -> Dict[str, Any]:
        result = await tree(folder, files.aread(f"{folder}/{path}", offset))
        if "content" not in result:
            raise HTTPException(404, "File not found")
        return {
            "content": result["content"],
            "metadata": named(folder, result),
            "next_offset": result.get("next_offset"),
        }

    @router.get("/tasks/{task_id}/files", response_model=PaginatedResponse[WikiPageResponse])
    async def list_task_files(
        task_id: str,
        limit: int = Query(20, ge=1, le=LIST_ENTRIES),
        page: int = Query(1, ge=1),
        _: bool = Depends(auth),
    ):
        return await listing(await task_folder(task_id), limit, page)

    @router.get("/tasks/{task_id}/files/{path:path}", response_model=CompanyFileReadResponse)
    async def read_task_file(task_id: str, path: str, offset: int = Query(0, ge=0), _: bool = Depends(auth)):
        return await reading(await task_folder(task_id), path, offset)

    @router.get("/notes", response_model=PaginatedResponse[WikiPageResponse])
    async def list_notes(
        limit: int = Query(20, ge=1, le=LIST_ENTRIES),
        page: int = Query(1, ge=1),
        _: bool = Depends(auth),
    ):
        metas = sorted(await old_notes("list"), key=lambda meta: meta.path)
        rows = [
            {"path": meta.path, "size_bytes": meta.size_bytes, "version": meta.version, "updated_at": meta.updated_at}
            for meta in metas[(page - 1) * limit : page * limit]
        ]
        total = len(metas)
        return PaginatedResponse(
            data=rows,
            meta=PaginationInfo(page=page, limit=limit, total_count=total, total_pages=(total + limit - 1) // limit),
        )

    @router.get("/notes/{path:path}", response_model=CompanyFileReadResponse)
    async def read_note(path: str, offset: int = Query(0, ge=0), _: bool = Depends(auth)):
        data = await old_notes("read_with_meta", path)
        if data is None:
            raise HTTPException(404, "File not found")
        meta = data.metadata
        return {
            "content": data.content[offset : offset + READ_CHARS],
            "metadata": {
                "path": meta.path,
                "size_bytes": meta.size_bytes,
                "version": meta.version,
                "updated_at": meta.updated_at,
            },
            "next_offset": offset + READ_CHARS if offset + READ_CHARS < len(data.content) else None,
        }

    return router
