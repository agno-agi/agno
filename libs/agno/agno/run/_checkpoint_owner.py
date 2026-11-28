"""Worker liveness for foreground checkpoints in the database shared by API workers."""

import os
import tempfile
from pathlib import Path
from threading import Lock
from typing import Any, BinaryIO, Dict, Optional, Tuple
from uuid import UUID, uuid4

# The stored reply of a cut turn. It is also how a later turn recognizes one already stored as failed.
INTERRUPTED_REPLY = (
    "This message was not answered: the server stopped or restarted while Super Agent was working on it."
)

_guard = Lock()
_files: Dict[Path, Tuple[BinaryIO, str]] = {}


def _after_fork() -> None:
    global _guard
    for handle, _ in _files.values():
        handle.close()
    _files.clear()
    _guard = Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(
        before=lambda: _guard.acquire(), after_in_parent=lambda: _guard.release(), after_in_child=_after_fork
    )


def _engine(db: Any) -> Any:
    return getattr(db, "db_engine", None)


def _directory(db: Any, shared: bool) -> Path:
    engine = _engine(db)
    if shared and engine is not None and engine.dialect.name == "sqlite":
        filename = engine.url.database
        if filename and filename != ":memory:" and not filename.startswith("file:"):
            path = Path(filename).resolve()
            return path.parent / ("." + path.name + ".checkpoint-owners")
    return Path(tempfile.gettempdir()) / f"agno-checkpoint-owners-{os.getuid()}"


def _file_owner(db: Any) -> Optional[str]:
    try:
        import fcntl

        directory = _directory(db, True)
        with _guard:
            if directory in _files:
                return _files[directory][1]
            directory.mkdir(mode=0o700, exist_ok=True)
            info = directory.lstat()
            if directory.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
                return None
            for path in directory.glob("*.lock"):
                handle = path.open("r+b")
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    handle.close()
                    continue
                break
            else:
                path = directory / f"{uuid4().hex}.lock"
                handle = path.open("x+b")
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    handle.close()
                    raise
            generation = uuid4().hex
            try:
                handle.write(generation.encode("ascii"))
                handle.flush()
            except BaseException:
                handle.close()
                raise
            prefix = "sqlite:" if directory != _directory(None, False) else ""
            owner = f"{prefix}{path.stem}.{generation}"
            _files[directory] = handle, owner
            return owner
    except (ImportError, OSError, AttributeError):
        return None


def _pg_entry(engine: Any) -> Any:
    entry = getattr(engine, "_agno_checkpoint_session", None)
    return entry if entry is not None and entry[0] == os.getpid() else None


def _pg_lock_held(conn: Any, token: str) -> Optional[bool]:
    """A database restart drops every lock, including those of workers still serving requests."""
    from sqlalchemy import text

    _, raw_key, raw_epoch = token.split(":")
    key, epoch = int(raw_key), int(raw_epoch)
    if not 0 <= key < 1 << 63:
        return None
    return conn.scalar(
        text(
            "SELECT CASE WHEN (extract(epoch FROM pg_postmaster_start_time()) * 1000000)::bigint = :epoch "
            "THEN EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database()) "
            "AND classid = :high AND objid = :low AND objsubid = 1) END"
        ),
        {"epoch": epoch, "high": key >> 32, "low": key & 0xFFFFFFFF},
    )


def _hold_pg_session(conn: Any) -> str:
    """Keep one detached PostgreSQL connection per engine/worker, outside the application pool."""
    from sqlalchemy import event, text

    engine = conn.engine
    previous = _pg_entry(engine)
    if previous is not None:
        held = _pg_lock_held(conn, previous[1])
        conn.rollback()
        if held:
            conn.close()
            return previous[1]

    # A transaction-scoped lock keeps the same backend through transaction-mode poolers.
    # The worker can spend a whole turn in the model without issuing another SQL statement.
    conn.execution_options(isolation_level="READ COMMITTED")
    conn.detach()
    conn.execute(text("SET LOCAL idle_in_transaction_session_timeout = 0"))
    if engine.dialect.server_version_info >= (17,):
        conn.execute(text("SET LOCAL transaction_timeout = 0"))
    key = uuid4().int & ((1 << 63) - 1)
    locked, epoch = conn.execute(
        text(
            "SELECT pg_try_advisory_xact_lock(:key), (extract(epoch FROM pg_postmaster_start_time()) * 1000000)::bigint"
        ),
        {"key": key},
    ).one()
    if not locked:
        raise RuntimeError("Checkpoint lock already held")
    owner = f"pg:{key}:{epoch}"
    with _guard:
        existing = _pg_entry(engine)
        if existing is previous or existing is None:
            engine._agno_checkpoint_session = (os.getpid(), owner, conn)
            if not event.contains(engine, "engine_disposed", _close_pg_session):
                event.listen(engine, "engine_disposed", _close_pg_session)
        else:
            owner = existing[1]
    if existing is not previous and existing is not None:
        conn.close()
    elif previous is not None:
        # This handle lost its backend. A failed rollback must not discard the new lock.
        try:
            previous[2].close()
        except Exception:
            pass
    return owner


def _close_pg_session(engine: Any) -> None:
    with _guard:
        entry = _pg_entry(engine)
        if entry is not None:
            del engine._agno_checkpoint_session
    if entry is not None:
        entry[2].close()


def checkpoint_owner(db: Any = None) -> Optional[str]:
    engine = _engine(db)
    if engine is None or engine.dialect.name != "postgresql":
        return _file_owner(db)
    try:
        conn = engine.connect()
        try:
            return _hold_pg_session(conn)
        except BaseException:
            conn.close()
            raise
    except Exception as exc:
        from agno.utils.log import log_warning

        log_warning(f"Could not register the foreground checkpoint owner: {exc}")
        return None


async def acheckpoint_owner(db: Any) -> Optional[str]:
    from agno.db.base import AsyncBaseDb

    engine = _engine(db)
    if not isinstance(db, AsyncBaseDb) or engine is None or engine.dialect.name != "postgresql":
        return checkpoint_owner(db)
    try:
        conn = await engine.connect()
        try:
            return await conn.run_sync(_hold_pg_session)
        except BaseException:
            await conn.close()
            raise
    except Exception as exc:
        from agno.utils.log import log_warning

        log_warning(f"Could not register the foreground checkpoint owner: {exc}")
        return None


def _file_exited(token: str, db: Any) -> bool:
    try:
        import fcntl

        shared = token.startswith("sqlite:")
        slot, generation = token.removeprefix("sqlite:").split(".")
        if slot != UUID(slot).hex or generation != UUID(generation).hex:
            return False
        with (_directory(db, shared) / f"{slot}.lock").open("rb") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                current = handle.read(32).decode("ascii")
                return current == UUID(current).hex and current != generation
            return True
    except (ImportError, OSError, ValueError, AttributeError):
        return False


def checkpoint_owner_exited(owner: Optional[str], db: Any = None) -> bool:
    if not isinstance(owner, str):
        return False
    token = owner.partition("/")[0]
    if not token.startswith("pg:"):
        return _file_exited(token, db)
    engine = _engine(db)
    if engine is None or engine.dialect.name != "postgresql":
        return False
    try:
        with engine.connect() as conn:
            return _pg_lock_held(conn, token) is False
    except Exception:
        return False


async def acheckpoint_owner_exited(owner: str, db: Any) -> bool:
    from agno.db.base import AsyncBaseDb

    if not isinstance(owner, str):
        return False
    token = owner.partition("/")[0]
    engine = _engine(db)
    if not isinstance(db, AsyncBaseDb) or not token.startswith("pg:") or engine is None:
        return checkpoint_owner_exited(owner, db)
    try:
        async with engine.connect() as conn:
            return await conn.run_sync(_pg_lock_held, token) is False
    except Exception:
        return False
