"""The Company file system: every Company file in one store, at its path in the tree.

    wiki/
    goals/<folder of the Goal>/
    tasks/<folder of the Task>/

The store is the namespace ``company`` of the Company database. It is shared: it belongs to the
company and is not partitioned by user. One size limit covers the whole store. The folder of a
Goal or a Task is its id written as one path segment, by ``folder_name``.

A version of Agno before 3.3.0 kept each folder in a namespace of its own. Until the 3.3.0
migration has moved them the store refuses every use, with the error that names the migration:
files left where they were would look like an empty store.

Agno 3.3.0 also kept Super Agent's notes here, under ``notes/``. Files stored there stay where
they are. No part of the tree reads or writes them.
"""

from contextlib import contextmanager
from dataclasses import replace
from functools import lru_cache
from typing import Any, Dict, Iterator, List, Optional, Sequence, Set, Tuple
from weakref import WeakKeyDictionary, WeakSet

from agno.exceptions import MigrationRequiredError
from agno.fs import FileSystem
from agno.fs._paths import MAX_PATH_CHARS, MAX_SEGMENT_CHARS, MAX_SEGMENTS, normalize_path
from agno.fs._place import database_place
from agno.fs._reserved import reserve_namespace
from agno.fs.base import BaseFS, partition_kwargs
from agno.fs.errors import FileSystemError, InvalidPathError, QuotaExceededError
from agno.fs.types import FileData, FileMeta, NamespaceUsage, SearchMatch
from agno.utils.log import log_warning

COMPANY_NAMESPACE = "company"
# The size limit of the whole store when CompanyConfig sets none.
COMPANY_FILESYSTEM_BYTES = 1_000_000_000

# The limit set for a database, by where the database is, so every handle on it has the same limit.
_limits: Dict[tuple, int] = {}
# A database whose place is not known for certain, or that is kept in memory, belongs to its engine.
_engine_limits: "WeakKeyDictionary[Any, int]" = WeakKeyDictionary()


def _limit_entry(db: Any) -> Tuple[Any, Any]:
    """Where the limit of a database is kept, and under which key."""
    engine = getattr(db, "db_engine", None)
    engine = getattr(engine, "sync_engine", engine)
    if engine is None:
        return _engine_limits, db
    place = database_place(engine)
    return (_engine_limits, engine) if place is None else (_limits, place)


def set_company_filesystem_bytes(db: Any, max_bytes: int) -> None:
    """Set the size limit of the Company file system in this database, for every handle on it.

    The default does not replace a limit that was set. Another limit replaces it, and says so.
    """
    limits, key = _limit_entry(db)
    current = limits.get(key)
    if current is not None and current != max_bytes:
        if max_bytes == COMPANY_FILESYSTEM_BYTES:
            return
        if current != COMPANY_FILESYSTEM_BYTES:
            log_warning(
                f"The size limit of the Company file system changes from {current} to {max_bytes} bytes: two "
                "CompanyConfig on one database set max_filesystem_bytes to different values."
            )
    limits[key] = max_bytes


def company_filesystem_bytes(db: Any) -> int:
    """The size limit of the Company file system in this database."""
    limits, key = _limit_entry(db)
    return limits.get(key, COMPANY_FILESYSTEM_BYTES)


# Stand in a folder name as they are. Every other byte of an id is escaped, "%" included.
_FOLDER_NAME_SAFE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.-_@+")


def folder_name(record_id: str) -> str:
    """The folder of a Goal or a Task under ``goals/`` or ``tasks/``: its id as one path segment.

    ASCII letters, digits and ``. - _ @ +`` stand as they are, with their case. Every other byte of
    the id in UTF-8 is written ``%xx``, the ``%`` sign included. Two ids never share a folder: not
    ids that differ by case, by a slash, or by the Unicode form of one letter. The name is plain
    ASCII, so no path rule changes it. An id made of one or two dots has its first dot escaped,
    because ``.`` and ``..`` are not names a path may hold.
    """
    if not isinstance(record_id, str) or not record_id:
        raise ValueError("A Goal or Task id is a non-empty string")
    encoded = record_id.encode("utf-8", "surrogatepass")
    name = "".join(chr(byte) if chr(byte) in _FOLDER_NAME_SAFE else f"%{byte:02x}" for byte in encoded)
    return "%2e" + name[1:] if name in (".", "..") else name


# Direct Python runs have no application lifespan to initialize Company details.
# Keep only the seed values until this database's first Company file write.
_pending_details: "WeakKeyDictionary[Any, Tuple[str, Optional[str]]]" = WeakKeyDictionary()

# Databases whose file table holds no Company file that waits to be moved. Files do not move back.
_moved: "WeakSet[Any]" = WeakSet()
# The folders whose files were left where a version before 3.3.0 kept them, with the namespace, by database.
_unsettled: "WeakKeyDictionary[Any, Dict[str, str]]" = WeakKeyDictionary()


class CompanyFilesUnsettledError(MigrationRequiredError):
    """The files of this Goal or Task were left in a namespace that several records could own."""


def _files_wait_error(table_name: str) -> MigrationRequiredError:
    return MigrationRequiredError(
        table_name=table_name,
        message=(
            f"Table {table_name} holds Company files where a version of Agno before 3.3.0 stored them, and the "
            "Company file system does not serve them from there. Apply the pending migrations with "
            "`asyncio.run(MigrationManager(db).up())` (import it from `agno.db.migrations.manager`; await the "
            "call directly in async code), or via the AgentOS endpoint `POST /databases/all/migrate`. Each file "
            "keeps its content, version and timestamps."
        ),
    )


def _unsettled_error(table_name: str, folder: str, namespace: str) -> CompanyFilesUnsettledError:
    return CompanyFilesUnsettledError(
        table_name=table_name,
        message=(
            f"The files of {folder}/ are still in {namespace}, which a version of Agno before 3.3.0 used for several "
            "Goals or Tasks at once, and an empty folder is not served in their place. `company_files_left(db)` "
            f"lists them. Name the one that keeps them: `move_company_files(db, owners={{{namespace!r}: '<id>'}})` "
            "(import both from `agno.db.migrations.versions.v3_3_0`; use the `a` variants with an asynchronous "
            "database). The others then start with empty folders."
        ),
    )


def _require_files_moved(backend: Any) -> None:
    """Refuse the store while a Company file waits to be moved, and a folder while its owner is not settled."""
    db, folder = backend.db, backend.company_folder
    if db in _moved and folder not in _unsettled.get(db, {}):
        return
    from agno.db.migrations.versions.v3_3_0 import _files_state

    with backend._connection() as conn:
        waiting, unsettled = _files_state(conn, db)
    if waiting:
        raise _files_wait_error(backend.table.fullname)
    _moved.add(db)
    _unsettled[db] = unsettled
    if folder in unsettled:
        raise _unsettled_error(backend.table.fullname, folder, unsettled[folder])


@lru_cache(maxsize=None)
def _store_backend(base: Any) -> Any:
    """The file table backend as the Company file system uses it."""

    class CompanyStore(base):  # type: ignore[misc, valid-type]
        """Every operation first makes sure the table is there. Here it also makes sure no file waits."""

        owns_reserved_namespace = True
        # The folder this backend was opened for, or None for the whole store.
        company_folder: Optional[str] = None

        def _ensure_table(self) -> None:
            super()._ensure_table()
            _require_files_moved(self)

        @contextmanager
        def _first_write(self) -> Iterator[Any]:
            """Commit direct Python ownership and the first file together, including version checks."""
            seed = _pending_details.get(self.db)
            if seed is None:
                yield self
                return
            if self.db.get_company() is not None:
                _pending_details.pop(self.db, None)
                yield self
                return

            from copy import copy

            from sqlalchemy.orm import Session

            from agno.db.sql.company import initialize_company_details

            # Provision tables outside the write transaction. Bind only this operation's copy.
            self._ensure_table()
            table = self.db._get_table(table_type="company", create_table_if_not_found=True)
            with Session(self.db_engine) as session, session.begin():
                initialize_company_details(session, table, *seed, update_existing=False)
                bound = copy(self)
                bound._bound_connection = session.connection()
                yield bound
            _pending_details.pop(self.db, None)

        def write(
            self, namespace: str, path: str, content: str, *, expected_version: Optional[int] = None, user_id: str = ""
        ) -> FileMeta:
            with self._first_write() as store:
                return base.write(store, namespace, path, content, expected_version=expected_version, user_id=user_id)

        def append(
            self, namespace: str, path: str, content: str, *, max_file_bytes: Optional[int] = None, user_id: str = ""
        ) -> FileMeta:
            from agno.fs._paths import build_chunk

            if self.db not in _pending_details or not build_chunk(content):
                return super().append(namespace, path, content, max_file_bytes=max_file_bytes, user_id=user_id)
            with self._first_write() as store:
                return base.append(store, namespace, path, content, max_file_bytes=max_file_bytes, user_id=user_id)

    return CompanyStore


def company_filesystem(db: Any) -> FileSystem:
    """The Company file system in a database: the whole tree, one store."""
    if not hasattr(db, "db_engine"):
        raise NotImplementedError("Company files require a supported FileSystem database")
    from agno.db.base import AsyncBaseDb
    from agno.fs.db import AsyncDbFileSystem, DbFileSystem

    try:
        if isinstance(db, AsyncBaseDb):
            backend = _store_backend(AsyncDbFileSystem)(db)
        else:
            backend = _store_backend(DbFileSystem)(db=db)
        return FileSystem(
            backend=backend,
            namespace=COMPANY_NAMESPACE,
            user_scoped=False,
            max_namespace_bytes=company_filesystem_bytes(db),
        )
    except (TypeError, ValueError) as exc:
        raise NotImplementedError("Company files require a supported FileSystem database") from exc


def _has_unclaimed_company_files(db: Any, store: FileSystem) -> bool:
    """Check the shared partition without creating a file table or reading its contents.

    Only a synchronous manager database can implicitly enable Goals. An existing Company
    row identifies this store as already configured. Otherwise a shared namespace of the
    same name may be an application's notebook.
    """
    from agno.fs.db import DbFileSystem

    backend = store.backend
    return (
        isinstance(backend, DbFileSystem) and backend._has_shared_files(COMPANY_NAMESPACE) and db.get_company() is None
    )


def reserve_company_namespace(db: Any, *, name: str = "Company", description: Optional[str] = None) -> None:
    """Keep the Company namespace of this database from the filesystems agents hold."""
    from agno.db.base import BaseDb

    try:
        reserve_namespace(company_filesystem(db).backend, COMPANY_NAMESPACE)
        # Implicit Goals require a sync database. Its async file operations delegate
        # to the same write and append methods in a worker thread.
        if isinstance(db, BaseDb) and type(db).initialize_company is not BaseDb.initialize_company:
            if name == "Company" and description is None:
                _pending_details.setdefault(db, (name, description))
            else:
                _pending_details[db] = (name, description)
    except NotImplementedError:
        # This database holds no files.
        return


def company_folder(db: Any, folder: str, max_folder_bytes: Optional[int] = None) -> FileSystem:
    """One folder of the Company file system, as a file system of its own.

    Paths are inside the folder: ``status.md`` in the folder ``goals/<goal-id>`` is the stored file
    ``goals/<goal-id>/status.md``. No path reaches a file outside the folder. The size limit of the
    whole store holds, and ``max_folder_bytes`` adds a limit for the files of this folder.
    """
    whole = company_filesystem(db)
    whole.backend.company_folder = folder  # type: ignore[attr-defined]
    reserve_namespace(whole.backend, COMPANY_NAMESPACE)
    return FileSystem(
        backend=_Folder(whole.backend, folder, max_folder_bytes),
        namespace=COMPANY_NAMESPACE,
        user_scoped=False,
        max_namespace_bytes=whole.max_namespace_bytes,
    )


def stored_path_fits(folder: str, path: str) -> bool:
    """Whether a path inside a folder may be written: the stored path is within the limits of a path.

    The whole stored path is held to the length and the depth a path may have. Each name of the path
    inside the folder is held to the length of a name. The folder's own name is not: it is the id of
    a Goal or a Task as one segment, and an id written that way can be longer than a name.
    """
    stored = f"{folder}/{path}"
    return (
        len(stored) <= MAX_PATH_CHARS
        and stored.count("/") < MAX_SEGMENTS
        and all(len(name) <= MAX_SEGMENT_CHARS for name in path.split("/"))
    )


class _Folder(BaseFS):
    """A backend that reads and writes one folder of another backend.

    A path is sent to the backend with the folder in front of it and comes back without it, in a
    result and in an error. ``usage`` is the usage of the whole namespace, so the folder shares the
    namespace's size limit. ``max_bytes`` also holds the folder's own files to a limit.
    """

    def __init__(self, backend: BaseFS, folder: str, max_bytes: Optional[int] = None) -> None:
        self.backend = backend
        # The folder is named by the caller that opens the view: an area, or an area and a folder name.
        if not folder or folder != folder.strip("/") or any(name in ("", ".", "..") for name in folder.split("/")):
            raise InvalidPathError(f"invalid folder {folder!r}")
        self.folder = folder
        self.max_bytes = max_bytes

    def _hold_to_limit(self, files: List[FileMeta], stored: str, size: int, replaces: bool) -> None:
        """Refuse a write that would grow the folder past its own limit."""
        if self.max_bytes is None:
            return
        total = sum(meta.size_bytes for meta in files)
        existing = next((meta.size_bytes for meta in files if meta.path == stored), 0) if replaces else 0
        if size - existing > 0 and total + size - existing > self.max_bytes:
            raise QuotaExceededError(
                f"folder is full ({total} of {self.max_bytes} bytes)",
                scope="folder",
                current=total,
                limit=self.max_bytes,
            )

    def _check_room(self, namespace: str, stored: str, size: int, replaces: bool, user_id: str) -> None:
        if self.max_bytes is not None:
            files = self.backend.list(namespace, self.folder, **self._kwargs(self.backend.list, user_id))
            self._hold_to_limit(files, stored, size, replaces)

    async def _acheck_room(self, namespace: str, stored: str, size: int, replaces: bool, user_id: str) -> None:
        if self.max_bytes is not None:
            files = await self.backend.alist(namespace, self.folder, **self._kwargs(self.backend.list, user_id))
            self._hold_to_limit(files, stored, size, replaces)

    def _inside(self, path: str) -> str:
        """The stored path of a file in the folder. Only a normalized relative path names one."""
        if not isinstance(path, str) or not path or normalize_path(path) != path:
            raise InvalidPathError(f"invalid path {path!r}: it must be a normalized path inside {self.folder}/")
        return f"{self.folder}/{path}"

    def _to_write(self, path: str) -> str:
        """The stored path of a file to write. The limits of a path count the folder's own name."""
        stored = self._inside(path)
        if not stored_path_fits(self.folder, path):
            names = MAX_SEGMENTS - self.folder.count("/") - 1
            chars = max(MAX_PATH_CHARS - len(self.folder) - 1, 0)
            raise InvalidPathError(
                f"invalid path {path!r}: in this folder a path is at most {names} names deep and {chars} "
                f"characters, each name at most {MAX_SEGMENT_CHARS} characters."
            )
        return stored

    def _directory(self, directory: str) -> str:
        return self._inside(directory) if directory else self.folder

    def _meta(self, meta: FileMeta) -> FileMeta:
        return replace(meta, path=meta.path[len(self.folder) + 1 :])

    def _data(self, data: Optional[FileData]) -> Optional[FileData]:
        return None if data is None else FileData(content=data.content, metadata=self._meta(data.metadata))

    def _match(self, match: SearchMatch) -> SearchMatch:
        return replace(match, path=match.path[len(self.folder) + 1 :])

    def _kwargs(self, method: Any, user_id: str, **extra: Any) -> dict:
        return {**partition_kwargs(method, user_id), **extra}

    @contextmanager
    def _named_inside(self) -> Iterator[None]:
        """Name a file by its path inside the folder in an error the backend raises."""
        try:
            yield
        except (FileSystemError, FileNotFoundError, FileExistsError) as exc:
            prefix = f"{self.folder}/"
            exc.args = tuple(arg.replace(prefix, "", 1) if isinstance(arg, str) else arg for arg in exc.args)
            raise

    # ---- sync ----

    def read(self, namespace: str, path: str, *, user_id: str = "") -> Optional[str]:
        return self.backend.read(namespace, self._inside(path), **self._kwargs(self.backend.read, user_id))

    def read_with_meta(self, namespace: str, path: str, *, user_id: str = "") -> Optional[FileData]:
        method = self.backend.read_with_meta
        return self._data(method(namespace, self._inside(path), **self._kwargs(method, user_id)))

    def write(
        self, namespace: str, path: str, content: str, *, expected_version: Optional[int] = None, user_id: str = ""
    ) -> FileMeta:
        kwargs = self._kwargs(self.backend.write, user_id, expected_version=expected_version)
        stored = self._to_write(path)
        self._check_room(namespace, stored, len(content.encode("utf-8")), True, user_id)
        with self._named_inside():
            return self._meta(self.backend.write(namespace, stored, content, **kwargs))

    def list(self, namespace: str, directory: str = "", *, user_id: str = "") -> List[FileMeta]:
        kwargs = self._kwargs(self.backend.list, user_id)
        return [self._meta(meta) for meta in self.backend.list(namespace, self._directory(directory), **kwargs)]

    def delete(self, namespace: str, path: str, *, user_id: str = "", expected_version: Optional[int] = None) -> bool:
        kwargs = self._kwargs(self.backend.delete, user_id)
        if expected_version is not None:
            kwargs["expected_version"] = expected_version
        with self._named_inside():
            return self.backend.delete(namespace, self._inside(path), **kwargs)

    def append(
        self, namespace: str, path: str, content: str, *, max_file_bytes: Optional[int] = None, user_id: str = ""
    ) -> FileMeta:
        kwargs = self._kwargs(self.backend.append, user_id, max_file_bytes=max_file_bytes)
        stored = self._to_write(path)
        # The separator is not known here, so it is counted as one byte: over, never under.
        self._check_room(namespace, stored, len(content.encode("utf-8")) + 1, False, user_id)
        with self._named_inside():
            return self._meta(self.backend.append(namespace, stored, content, **kwargs))

    def move(self, namespace: str, src: str, dst: str, *, overwrite: bool = False, user_id: str = "") -> FileMeta:
        kwargs = self._kwargs(self.backend.move, user_id, overwrite=overwrite)
        with self._named_inside():
            return self._meta(self.backend.move(namespace, self._inside(src), self._to_write(dst), **kwargs))

    def search(
        self, namespace: str, query: str, directory: str = "", limit: int = 10, *, user_id: str = ""
    ) -> List[SearchMatch]:
        kwargs = self._kwargs(self.backend.search, user_id)
        found = self.backend.search(namespace, query, self._directory(directory), limit, **kwargs)
        return [self._match(match) for match in found]

    def contains(self, namespace: str, lines: Sequence[str], directory: str = "", *, user_id: str = "") -> Set[str]:
        kwargs = self._kwargs(self.backend.contains, user_id)
        return self.backend.contains(namespace, lines, self._directory(directory), **kwargs)

    def usage(self, namespace: str, *, user_id: str = "") -> NamespaceUsage:
        return self.backend.usage(namespace, **self._kwargs(self.backend.usage, user_id))

    def partitions(self, namespace: str) -> List[str]:
        return self.backend.partitions(namespace)

    def _stat(self, namespace: str, path: str, *, user_id: str = "") -> Optional[FileMeta]:
        meta = self.backend._stat(namespace, self._inside(path), **self._kwargs(self.backend._stat, user_id))
        return None if meta is None else self._meta(meta)

    # ---- async ----

    async def aread(self, namespace: str, path: str, *, user_id: str = "") -> Optional[str]:
        return await self.backend.aread(namespace, self._inside(path), **self._kwargs(self.backend.read, user_id))

    async def aread_with_meta(self, namespace: str, path: str, *, user_id: str = "") -> Optional[FileData]:
        kwargs = self._kwargs(self.backend.read_with_meta, user_id)
        return self._data(await self.backend.aread_with_meta(namespace, self._inside(path), **kwargs))

    async def awrite(
        self, namespace: str, path: str, content: str, *, expected_version: Optional[int] = None, user_id: str = ""
    ) -> FileMeta:
        kwargs = self._kwargs(self.backend.write, user_id, expected_version=expected_version)
        stored = self._to_write(path)
        await self._acheck_room(namespace, stored, len(content.encode("utf-8")), True, user_id)
        with self._named_inside():
            return self._meta(await self.backend.awrite(namespace, stored, content, **kwargs))

    async def alist(self, namespace: str, directory: str = "", *, user_id: str = "") -> List[FileMeta]:
        kwargs = self._kwargs(self.backend.list, user_id)
        found = await self.backend.alist(namespace, self._directory(directory), **kwargs)
        return [self._meta(meta) for meta in found]

    async def adelete(
        self, namespace: str, path: str, *, user_id: str = "", expected_version: Optional[int] = None
    ) -> bool:
        kwargs = self._kwargs(self.backend.delete, user_id)
        if expected_version is not None:
            kwargs["expected_version"] = expected_version
        with self._named_inside():
            return await self.backend.adelete(namespace, self._inside(path), **kwargs)

    async def aappend(
        self, namespace: str, path: str, content: str, *, max_file_bytes: Optional[int] = None, user_id: str = ""
    ) -> FileMeta:
        kwargs = self._kwargs(self.backend.append, user_id, max_file_bytes=max_file_bytes)
        stored = self._to_write(path)
        await self._acheck_room(namespace, stored, len(content.encode("utf-8")) + 1, False, user_id)
        with self._named_inside():
            return self._meta(await self.backend.aappend(namespace, stored, content, **kwargs))

    async def amove(
        self, namespace: str, src: str, dst: str, *, overwrite: bool = False, user_id: str = ""
    ) -> FileMeta:
        kwargs = self._kwargs(self.backend.move, user_id, overwrite=overwrite)
        with self._named_inside():
            return self._meta(await self.backend.amove(namespace, self._inside(src), self._to_write(dst), **kwargs))

    async def asearch(
        self, namespace: str, query: str, directory: str = "", limit: int = 10, *, user_id: str = ""
    ) -> List[SearchMatch]:
        kwargs = self._kwargs(self.backend.search, user_id)
        found = await self.backend.asearch(namespace, query, self._directory(directory), limit, **kwargs)
        return [self._match(match) for match in found]

    async def acontains(
        self, namespace: str, lines: Sequence[str], directory: str = "", *, user_id: str = ""
    ) -> Set[str]:
        kwargs = self._kwargs(self.backend.contains, user_id)
        return await self.backend.acontains(namespace, lines, self._directory(directory), **kwargs)

    async def ausage(self, namespace: str, *, user_id: str = "") -> NamespaceUsage:
        return await self.backend.ausage(namespace, **self._kwargs(self.backend.usage, user_id))

    async def apartitions(self, namespace: str) -> List[str]:
        return await self.backend.apartitions(namespace)
