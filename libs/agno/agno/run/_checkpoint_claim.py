"""Ownership of foreground agent and team checkpoints during in-place continuation."""

import contextlib
import inspect
from dataclasses import dataclass
from functools import partial
from typing import Any, Callable, Dict, Iterator, Optional, Tuple, TypeVar, Union
from uuid import uuid4

from agno.db.base import AsyncBaseDb
from agno.exceptions import RunNotContinuableError
from agno.run.agent import RunOutput
from agno.run.base import RunContext, RunStatus
from agno.run.concurrency import is_worker_managed
from agno.run.team import TeamRunOutput
from agno.session import AgentSession, TeamSession

CheckpointRun = TypeVar("CheckpointRun", RunOutput, TeamRunOutput)


def checkpoint_source_for(
    run: Union[RunOutput, TeamRunOutput],
    session: Union[AgentSession, TeamSession],
    *,
    fork: bool,
    regenerate: bool,
    replace_original: Optional[bool],
) -> Optional[Dict[str, Any]]:
    from agno.run._checkpoint_owner import INTERRUPTED_REPLY

    if (
        not run.run_id
        or run.status == RunStatus.completed
        or is_worker_managed(run.run_id)
        or ((fork or regenerate) and not (regenerate and replace_original is not False))
    ):
        return None
    # An explicit response can predate the checkpoint. Compare the observed state in storage
    # before touching requirements, event streams, tools or the model.
    for candidate in (run, session.get_run(run.run_id)):
        if not isinstance(candidate, (RunOutput, TeamRunOutput)):
            continue
        if candidate.checkpoint_owner:
            return {
                "status": RunStatus.running.value,
                "checkpoint_owner": candidate.checkpoint_owner,
                "queue_attempt": None,
            }
        if (
            isinstance(candidate, TeamRunOutput)
            and candidate.status == RunStatus.error
            and candidate.content == INTERRUPTED_REPLY
        ):
            return {
                "status": RunStatus.error.value,
                "content": INTERRUPTED_REPLY,
                "checkpoint_owner": None,
                "queue_attempt": None,
            }
    return None


@dataclass
class CheckpointClaim:
    update: Callable[..., Any]
    previous: Dict[str, Any]
    owner: str
    started: bool = False
    released: bool = False

    def acquire(self) -> Any:
        fields: Dict[str, Any] = {"status": RunStatus.running.value, "checkpoint_owner": self.owner}
        if "content" in self.previous:
            fields["content"] = None
        return self.update(expected=self.previous, fields=fields)

    def restore(self) -> Any:
        # A new continuation by the same worker gets a different token. Late cleanup
        # can restore only this attempt, and only while its row is still running.
        return self.update(
            expected={"status": RunStatus.running.value, "checkpoint_owner": self.owner, "queue_attempt": None},
            fields=self.previous,
        )

    @contextlib.contextmanager
    def preparing(self) -> Iterator[None]:
        try:
            yield
        except Exception:
            if not self.started:
                self.restore()
            raise

    async def arestore(self) -> None:
        if not self.started and not self.released:
            result = self.restore()
            self.released = bool(await result if inspect.isawaitable(result) else result)


def _new_claim(
    db: Any, run: CheckpointRun, context: RunContext, source: Dict[str, Any], owner: Optional[str]
) -> CheckpointClaim:
    update = getattr(db, "update_run_if_matches", None)
    if owner is None or not callable(update):
        raise RunNotContinuableError(f"Cannot claim checkpoint ownership for run {run.run_id}")
    return CheckpointClaim(
        partial(update, run_id=run.run_id, session_id=context.session_id, user_id=context.user_id),
        source,
        f"{owner.partition('/')[0]}/{uuid4().hex}",
    )


def claim_checkpoint(
    db: Any, run: CheckpointRun, context: RunContext, source: Dict[str, Any]
) -> Tuple[CheckpointClaim, CheckpointRun]:
    from agno.run._checkpoint_owner import checkpoint_owner, checkpoint_owner_exited

    if source["checkpoint_owner"] and not checkpoint_owner_exited(source["checkpoint_owner"], db):
        raise RunNotContinuableError(f"Cannot continue run {run.run_id}: its checkpoint owner may still be running")
    try:
        claim = _new_claim(db, run, context, source, checkpoint_owner(db))
        # The previous worker has exited. A competing continuation changes the owner and fails our CAS.
        fresh = db.get_run(run.run_id)
        if not isinstance(fresh, type(run)):
            raise RunNotContinuableError(f"Cannot read checkpoint for run {run.run_id}")
        matched = claim.acquire()
    except Exception as exc:
        raise RunNotContinuableError(f"Cannot claim checkpoint ownership for run {run.run_id}") from exc
    if not matched:
        raise RunNotContinuableError(f"Cannot continue run {run.run_id}: its checkpoint changed")
    context._checkpoint_owner = claim.owner
    return claim, _claimed_response(fresh, claim)


async def aclaim_checkpoint(
    db: Any, run: CheckpointRun, context: RunContext, source: Dict[str, Any]
) -> Tuple[CheckpointClaim, CheckpointRun]:
    from agno.run._checkpoint_owner import acheckpoint_owner, acheckpoint_owner_exited

    if run.run_id is None:
        raise RunNotContinuableError("Cannot claim a checkpoint without a run ID")

    if source["checkpoint_owner"] and not await acheckpoint_owner_exited(source["checkpoint_owner"], db):
        raise RunNotContinuableError(f"Cannot continue run {run.run_id}: its checkpoint owner may still be running")
    try:
        claim = _new_claim(db, run, context, source, await acheckpoint_owner(db))
        fresh = await db.get_run(run.run_id) if isinstance(db, AsyncBaseDb) else db.get_run(run.run_id)
        if not isinstance(fresh, type(run)):
            raise RunNotContinuableError(f"Cannot read checkpoint for run {run.run_id}")
        result = claim.acquire()
        matched = await result if inspect.isawaitable(result) else result
    except Exception as exc:
        raise RunNotContinuableError(f"Cannot claim checkpoint ownership for run {run.run_id}") from exc
    if not matched:
        raise RunNotContinuableError(f"Cannot continue run {run.run_id}: its checkpoint changed")
    context._checkpoint_owner = claim.owner
    return claim, _claimed_response(fresh, claim)


def _claimed_response(run: CheckpointRun, claim: CheckpointClaim) -> CheckpointRun:
    run.status = RunStatus.running
    run.checkpoint_owner = None  # Terminal writes release the owner. Checkpoints take it from RunContext.
    if "content" in claim.previous:
        run.content = None
    return run
