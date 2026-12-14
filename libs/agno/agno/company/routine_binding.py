"""The service account authorized to execute a stored Company Routine."""

import hashlib
import json
from typing import Any, Dict, Literal, Optional

from agno.db.schemas.scheduler import Schedule
from agno.run.authorization import AUTHORIZATION_KEY


def _work(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Run arguments whose modification requires approval from the account administrator."""
    work = {
        k: v
        for k, v in payload.items()
        if k not in {AUTHORIZATION_KEY, "_agno_company_acceptance", "_agno_pending_creation"}
    }
    work["metadata"] = {
        k: v
        for k, v in (work.get("metadata") or {}).items()
        if k
        not in {
            "auto_accept",
            "approved_source_destinations",
            "service_account",
            "deleted_at",
            # Set while the Goal archive holds the Routine, like deleted_at.
            "archived_by",
            "initial_enabled",
            "routine_origin",
        }
    }
    return work


def matches_declared_work(schedule: Schedule, fields: Dict[str, Any]) -> bool:
    return (
        schedule.method == "POST"
        and schedule.endpoint == fields["endpoint"]
        and _work(schedule.payload or {}) == _work(fields["payload"])
    )


def _work_digest(schedule: Schedule) -> str:
    work = [schedule.id, schedule.user_id, schedule.method, schedule.endpoint, _work(schedule.payload or {})]
    return hashlib.sha256(json.dumps(work, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def stored_binding(schedule: Schedule) -> Dict[str, Any]:
    snapshot = (schedule.payload or {}).get(AUTHORIZATION_KEY) or {}
    return snapshot.get("routine_binding") or {}


def approves_work(binding: Dict[str, Any], schedule: Schedule) -> bool:
    return bool(binding.get("work") and binding["work"] == _work_digest(schedule))


def bound_account(schedule: Schedule) -> Optional[str]:
    if schedule.managed_by != "company" or schedule.method != "POST":
        return None
    binding = stored_binding(schedule)
    if binding.get("account") and approves_work(binding, schedule):
        return binding["account"]
    return None


def binding_payload(
    schedule: Schedule,
    account: Optional[str],
    source: Literal["deployment", "api"],
    *,
    declared_account: Optional[str],
    previously_declared: bool = False,
    needs_adoption: bool = False,
) -> Dict[str, Any]:
    payload = dict(schedule.payload or {})
    metadata = dict(payload.get("metadata") or {})
    if account:
        metadata["service_account"] = account
    else:
        metadata.pop("service_account", None)
    payload["metadata"] = metadata
    # This envelope is overwritten at each caller-controlled persistence boundary.
    snapshot = dict(payload.get(AUTHORIZATION_KEY) or {"context": {"principal_id": schedule.user_id}})
    binding: Dict[str, Any] = {"source": source, "account": account}
    if declared_account is not None or previously_declared:
        binding["declared_account"] = declared_account
    if account and not needs_adoption:
        binding["work"] = _work_digest(schedule)
    snapshot["routine_binding"] = binding
    payload[AUTHORIZATION_KEY] = snapshot
    return payload


async def reconcile_binding(
    db: Any, schedule: Schedule, account: Optional[str], owner: Optional[str], fields: Optional[Dict[str, Any]]
) -> None:
    """Apply the Goal's declaration, or retire its marker when the Goal omits this Routine."""
    from agno.company.execution import _call
    from agno.db.schemas.scheduler import routine_write_condition

    for _ in range(3):
        payload = schedule.payload or {}
        binding = stored_binding(schedule)
        if not binding and not account:
            return
        if fields is None or binding.get("source") == "api":
            if binding.get("declared_account") == account:
                return
            # Omitting a declaration releases its name. Keep who selected the account for a later redeclaration.
            remembered = {**binding, "declared_account": account}
            updated = {**payload, AUTHORIZATION_KEY: {**payload[AUTHORIZATION_KEY], "routine_binding": remembered}}
        elif not account:
            # Restore ordinary scheduling when the deployment removes its assignment.
            updated = dict(payload)
            snapshot = dict(updated.pop(AUTHORIZATION_KEY, {}) or {})
            snapshot.pop("routine_binding", None)
            if snapshot.keys() - {"context"}:
                updated[AUTHORIZATION_KEY] = snapshot
            metadata = dict(updated["metadata"])
            metadata.pop("service_account", None)
            updated["metadata"] = metadata
        else:
            if binding:
                # An out-of-band work edit or a legacy mismatch still needs explicit adoption.
                needs_adoption = bool(binding.get("account") and not bound_account(schedule))
            else:
                needs_adoption = (
                    AUTHORIZATION_KEY in payload
                    or schedule.user_id != owner
                    or schedule.name != fields["name"]
                    or not matches_declared_work(schedule, fields)
                )
            updated = binding_payload(
                schedule, account, "deployment", declared_account=account, needs_adoption=needs_adoption
            )
        if updated == payload:
            return
        result = await _call(
            db,
            "update_schedule",
            schedule.id,
            expected_routine=routine_write_condition(schedule.to_dict()),
            preserve_updated_at=True,
            payload=updated,
        )
        if result is not None:
            return
        current = await _call(db, "get_schedule", schedule.id)
        if current is None:
            return
        schedule = Schedule.from_dict(current)
    raise RuntimeError(f"Routine {schedule.name!r} changed repeatedly during service account setup")
