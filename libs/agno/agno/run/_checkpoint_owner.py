"""Process-held locks for foreground checkpoints. A lost database connection does not release them."""

import asyncio
import os
import tempfile
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Any, BinaryIO, Dict, Optional, Set, Tuple
from uuid import UUID, uuid4

from agno.utils.log import log_warning

if TYPE_CHECKING:
    from agno.run.base import RunContext


# The stored reply of a cut turn. It is also how a later turn recognizes one already stored as failed.
INTERRUPTED_REPLY = (
    "This message was not answered: the server stopped or restarted while Super Agent was working on it."
)

_guard = Lock()
_files: Dict[Path, Tuple[BinaryIO, str]] = {}
_warned: Set[str] = set()


def _warn_once(key: str, message: str) -> None:
    if key not in _warned:
        _warned.add(key)
        log_warning(message)


# The owner of a checkpoint whose worker could hold no lock. No worker can verify that it exited.
_UNVERIFIED = "unverified"
_NO_OWNER = (
    "Runs this worker checkpoints cannot be continued or reported as interrupted after it stops, "
    "because no other worker can verify that it exited."
)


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


def _directory(db: Any, shared: bool) -> Path:
    engine = getattr(db, "db_engine", None)
    if shared and engine is not None and engine.dialect.name == "sqlite":
        filename = engine.url.database
        if filename and filename != ":memory:" and not filename.startswith("file:"):
            path = Path(filename).resolve()
            return path.parent / ("." + path.name + ".checkpoint-owners")
    if shared and engine is not None and engine.dialect.name == "postgresql":
        directory = os.environ.get("AGNO_CHECKPOINT_OWNER_DIR")
        return Path(directory).resolve() if directory else Path.home() / ".agno" / "checkpoint-owners"
    return Path(tempfile.gettempdir()) / f"agno-checkpoint-owners-{os.getuid()}"


def _file_owner(db: Any) -> Optional[str]:
    try:
        import fcntl

        directory = _directory(db, True)
        with _guard:
            if directory in _files:
                return _files[directory][1]
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            info = directory.lstat()
            if directory.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
                _warn_once(
                    str(directory),
                    f"Checkpoint owner directory {directory} must be a real directory owned by this user with mode "
                    f"0700 (it is {oct(info.st_mode & 0o777)}). {_NO_OWNER}",
                )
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
            engine = getattr(db, "db_engine", None)
            prefix = f"{engine.dialect.name}:" if engine is not None and directory != _directory(None, False) else ""
            owner = f"{prefix}{path.stem}.{generation}"
            _files[directory] = handle, owner
            return owner
    except (ImportError, OSError, AttributeError) as exc:
        _warn_once("unavailable", f"Cannot hold a checkpoint owner lock: {exc}. {_NO_OWNER}")
        return None


def prepare_checkpoint_owner(db: Any, run_id: Optional[str], context: Optional["RunContext"], at_start: bool) -> bool:
    """Reserve the initial write for foreground runs that can be claimed after a restart."""
    from agno.run.concurrency import is_worker_managed

    if is_worker_managed(run_id or "") or not callable(getattr(db, "update_run_if_matches", None)):
        return not at_start
    if context is not None and not context._checkpoint_owner:
        context._checkpoint_owner = checkpoint_owner(db) or _UNVERIFIED
    return True


def checkpoint_owner(db: Any = None) -> Optional[str]:
    return _file_owner(db)


async def acheckpoint_owner(db: Any) -> Optional[str]:
    return await asyncio.to_thread(checkpoint_owner, db)


def _file_exited(token: str, db: Any) -> bool:
    try:
        import fcntl

        kind, separator, identity = token.partition(":")
        if separator and kind not in ("sqlite", "postgresql"):
            # In particular, a legacy pg: advisory lock cannot establish process exit.
            return False
        slot, generation = (identity if separator else token).split(".")
        if slot != UUID(slot).hex or generation != UUID(generation).hex:
            return False
        path = _directory(db, bool(separator)) / f"{slot}.lock"
        if not path.exists():
            hint = (
                " Set AGNO_CHECKPOINT_OWNER_DIR to a persistent directory shared by every worker."
                if kind == "postgresql"
                else ""
            )
            _warn_once(
                slot,
                f"Cannot verify that the worker holding checkpoint lock {path} exited: the file does not exist on "
                f"this host. Its runs stay RUNNING and cannot be continued or reported as interrupted.{hint}",
            )
            return False
        with path.open("rb") as handle:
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
    if owner.partition("/")[0] == _UNVERIFIED:
        _warn_once(
            _UNVERIFIED,
            "A checkpoint was stored by a worker that could not hold an owner lock, so it stays RUNNING and "
            "cannot be continued or reported as interrupted. That worker logged why when it stored it.",
        )
        return False
    return _file_exited(owner.partition("/")[0], db)


async def acheckpoint_owner_exited(owner: str, db: Any) -> bool:
    return await asyncio.to_thread(checkpoint_owner_exited, owner, db)
