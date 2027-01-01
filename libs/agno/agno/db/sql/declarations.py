"""Reconcile deployment-owned Goal, Source and Routine fields under the owning database's locks."""

import time
from typing import Any, Dict, Optional

from sqlalchemy import func, select

from agno.db.schemas.goals import declaration_value, goal_metadata, validate_goal_fields
from agno.db.schemas.sources import source_record


def _same_channel(peer, reference, team_id):
    from agno.company.slack_source import declares_slack_source

    bound_team = (peer.get("config") or {}).get("team_id")
    return (not team_id or not bound_team or team_id == bound_team) and declares_slack_source(peer, reference)


def _sync_source(sess, table, goal, key, declaration, previous, moves, reserved):
    """Adopt the existing Source under the Goal lock, including a channel previously added in chat."""
    from uuid import uuid4

    from agno.company.readers import remote_reader
    from agno.company.slack_source import declares_slack_source
    from agno.db.schemas.sources import validate_source_fields

    source_id = previous.get("id", key)
    row = sess.execute(select(table).where(table.c.id == source_id).with_for_update()).mappings().first()
    declared = {k: declaration[k] for k in ("type", "reference", "config", "credential_ref")}
    if declared["type"] == "slack":
        declared["config"] = {k: v for k, v in declared["config"].items() if k != "channel_id"}

    if row is None and declared["type"] == "slack":
        peers = select(table).where(
            table.c.goal_id == goal["id"], table.c.type == "slack", table.c.deleted_at.is_(None)
        )
        row = next(
            (
                r
                for r in sess.execute(peers).mappings()
                if _same_channel(r, declared["reference"], declared["config"].get("team_id"))
            ),
            None,
        )
        if row is not None and (declaration["id"] is not None or row["id"] in reserved):
            # Only an implicit declaration can adopt an unclaimed peer. An explicit ID waits for the channel.
            return None, ["reference/config.team_id"]
    if row is None:
        sess.execute(
            table.insert().values(
                **{k: declaration[k] for k in declared},
                id=key,
                goal_id=goal["id"],
                user_id=goal["user_id"],
                created_at=int(time.time()),
            )
        )
        return {"id": key, "fields": declared}, []
    if row["goal_id"] != goal["id"]:
        raise ValueError("Source id belongs to another Goal")
    entry = {"id": row["id"], "fields": declared}
    if row["deleted_at"] is not None:
        return {"id": row["id"], "fields": previous.get("fields", {})}, []
    config = dict(source_record(row)["config"] or {})
    metadata = config.pop("metadata", {})
    bindings = {}
    if row["type"] == "slack":
        # A workspace supplied by code is a reader option. Otherwise retain Slack's discovered binding.
        for binding_key in ("channel_id", "team_id"):
            if binding_key in config and binding_key not in declared["config"]:
                bindings[binding_key] = config.pop(binding_key)
    saved = {**row, "config": config}
    prior = previous.get("fields", {})
    slack_destination = row["type"] == declared["type"] == "slack"
    fields = {k: v for k, v in declared.items() if k != "config"}
    if slack_destination:
        del fields["reference"]
    changes, conflicts = _merge_declaration(saved, prior, fields)
    # Keep the credential scoped to its declared destination when an operator changed either side.
    destination = ("type", "reference")
    if changes.get("credential_ref") and any(changes.get(k, saved[k]) != declared[k] for k in destination):
        del changes["credential_ref"]
        conflicts.append("credential_ref")
    if saved["credential_ref"] and changes.get("credential_ref", saved["credential_ref"]) != declared["credential_ref"]:
        for key in destination:
            if key in changes:
                del changes[key]
                conflicts.append(key)
    options = declared["config"]
    old_options = prior.get("config", {})
    keys = options.keys() | old_options.keys()
    if slack_destination or (declared["type"] == "slack" and "team_id" not in options):
        keys.discard("team_id")
    option_changes, option_conflicts = _merge_declaration(
        config, {k: old_options.get(k) for k in keys} if prior else {}, {k: options.get(k) for k in keys}
    )
    conflicts.extend(f"config.{k}" for k in option_conflicts)
    if slack_destination:
        # An omitted workspace may have been discovered on read. Compare channel and workspace
        # against one declaration so a conflict cannot produce a destination neither side chose.
        ref, team = declared["reference"], options.get("team_id")
        prior_ref, prior_team = prior.get("reference"), old_options.get("team_id")
        stored_team = (row["config"] or {}).get("team_id")

        def matches(reference, team_id):
            return reference and declares_slack_source(row, reference) and (team_id is None or team_id == stored_team)

        if (ref, team) != (prior_ref, prior_team) and not matches(ref, team):
            if matches(prior_ref, prior_team) and prior.get("type") == "slack":
                if ref != row["reference"]:
                    changes["reference"] = ref
                if team is not None and team != stored_team:
                    option_changes["team_id"] = team
            else:
                conflicts.append("reference/config.team_id")
    if option_changes:
        changes["config"] = {k: v for k, v in {**config, **option_changes}.items() if v is not None}
    if changes:
        reader = {k: changes.get(k, saved[k]) for k in declared}
        try:
            validate_source_fields(reader)
        except ValueError:
            # Separately valid code and operator edits can describe an invalid reader together.
            return entry, [*conflicts, *changes]
        remote = remote_reader(reader["type"])
        reference_changed = "reference" in changes and not (
            saved["type"] == reader["type"]
            and remote is not None
            and remote.same_reference(saved["reference"], reader["reference"])
        )
        retargeted = (
            reference_changed or bool({"type", "credential_ref"} & changes.keys()) or "team_id" in option_changes
        )
        revision = str(uuid4())
        metadata = {**metadata, "revision": revision}
        if retargeted:
            metadata["destination_revision"] = revision
            bindings = {"team_id": bindings["team_id"]} if reader["type"] == "slack" and "team_id" in bindings else {}
        changes["config"] = {**reader["config"], **bindings, "metadata": metadata}
        if retargeted and reader["type"] == "slack":
            moves[row["id"]] = changes
        else:
            sess.execute(table.update().where(table.c.id == row["id"]).values(**changes, updated_at=int(time.time())))
    return entry, conflicts


def _with_slack_reader_options(current, declared):
    """Keep the current destination and provenance, replacing only independent reader options."""
    binding_keys = {"team_id", "channel_id", "metadata"}
    return {
        **{k: v for k, v in current.items() if k in binding_keys},
        **{k: v for k, v in declared.items() if k not in binding_keys},
    }


def _apply_slack_moves(sess, table, goal_id, moves):
    """Under the Goal lock, validate the final destinations, including cycles and stationary peers."""
    rows = {
        row["id"]: dict(row)
        for row in sess.execute(
            select(table).where(table.c.goal_id == goal_id, table.c.deleted_at.is_(None))
        ).mappings()
        if row["type"] == "slack" or row["id"] in moves
    }
    pending = dict(moves)
    while pending:
        targets = {key: {**row, **pending.get(key, {})} for key, row in rows.items()}
        blocked = {
            key
            for key in pending
            if any(
                other != key and _same_channel(peer, targets[key]["reference"], targets[key]["config"].get("team_id"))
                for other, peer in targets.items()
            )
        }
        if not blocked:
            break
        # A rejected move keeps its original destination, which can block another move.
        for key in blocked:
            changes = pending.pop(key)
            if rows[key]["type"] == "slack":
                current = source_record(rows[key])["config"] or {}
                config = _with_slack_reader_options(current, changes["config"])
                if config != current:
                    config["metadata"] = {
                        **current.get("metadata", {}),
                        "revision": changes["config"]["metadata"]["revision"],
                    }
                    sess.execute(
                        table.update().where(table.c.id == key).values(config=config, updated_at=int(time.time()))
                    )
    for key, changes in pending.items():
        sess.execute(table.update().where(table.c.id == key).values(**changes, updated_at=int(time.time())))
    return moves.keys() - pending.keys()


def reserve_routine_target(sess, schedules, schedule_id, endpoint):
    """Serialize a manual run's history insert with an executor change, including on SQLite."""
    from agno.db.schemas.scheduler import RoutineDispatchChanged

    claim = (
        schedules.update()
        .where(schedules.c.id == schedule_id, schedules.c.endpoint == endpoint, schedules.c.enabled.is_(True))
        .values(updated_at=schedules.c.updated_at)
        .returning(schedules.c.id)
    )
    if sess.execute(claim).first() is None:
        raise RoutineDispatchChanged("Routine changed before dispatch. Reload it and trigger again.")


def _routine_fields(row):
    payload = row.get("payload") or {}
    # Merge the skill selection and rendered instructions together. Older baselines store only the message.
    metadata = payload.get("metadata") or {}
    skills = metadata.get("skills")
    instructions = payload.get("message")
    if skills:
        instructions = {"skills": skills, "message": instructions}
        if "instructions" in metadata:
            instructions["instructions"] = metadata["instructions"]
    return {
        "instructions": instructions,
        "template": metadata.get("template"),
        "executor": row["endpoint"],
        "cron": row["cron_expr"],
        "timezone": row["timezone"],
    }


def _sync_routine(sess, table, runs, goal_id, schedule_id, fields, previous, adopt):
    from agno.company.routine_binding import binding_payload, bound_account, matches_declared_work, stored_binding
    from agno.company.routines import _DECLARED, _routine_message
    from agno.db.schemas.scheduler import Schedule, _schedule_endpoint_targets
    from agno.run.authorization import AUTHORIZATION_KEY
    from agno.scheduler.manager import _schedule_timing_updates

    row = sess.execute(select(table).where(table.c.id == schedule_id).with_for_update()).mappings().first()
    if row is None:
        return previous, []
    payload = dict(row["payload"] or {})
    metadata = dict(payload.get("metadata") or {})
    if row["managed_by"] != "company" or metadata.get("goal_id") != goal_id or row["name"] != fields["name"]:
        return previous, []
    # Instructions-only adoption keeps the installed skills and template. Remember that selection
    # so later edits to the same declaration still compose the same Routine.
    inherited = previous.get("inherited_selection")
    if adopt and (metadata.get("template") or metadata.get("skills")):
        inherited = {key: metadata[key] for key in ("template", "skills") if key in metadata}
    instructions = fields.get("instructions_only")
    if inherited and instructions is not None:
        target = fields["payload"]
        message = target["message"]
        target_metadata = {**target["metadata"], **inherited}
        if inherited.get("skills"):
            message = _routine_message(goal_id, instructions, inherited["skills"], inherited.get("template"))
            target_metadata["instructions"] = instructions
        fields = {**fields, "payload": {**target, "message": message, "metadata": target_metadata}}
    declared = _routine_fields(fields)
    saved = _routine_fields(row)
    if adopt:
        # Using the locked row as the baseline for this adoption keeps all ordinary work, grant
        # and active-run checks below. A deferred field can retry against the value we actually saw.
        previous = {**previous, **{key: saved[key] for key in fields["explicit"]}}
    if metadata.get("deleted_at") is not None:
        return previous, []
    considered = {key: declared[key] for key in fields["explicit"]} if adopt else declared
    changes, conflicts = _merge_declaration(saved, previous, considered)
    if inherited and instructions is not None:
        declared["inherited_selection"] = inherited
    # A migration changes both the rendered instructions and the template that controls run behavior.
    # If one half stays at its saved value after a human edit, leave the whole definition in place.
    if (
        (metadata.get("skills") or fields["payload"]["metadata"].get("skills"))
        and saved["template"] != declared["template"]
        and saved["instructions"] != declared["instructions"]
    ):
        definition_changes = changes.keys() & {"template", "instructions"}
        if len(definition_changes) == 1:
            key = definition_changes.pop()
            del changes[key]
            conflicts.append(key)
    if not changes:
        return declared, conflicts
    schedule = Schedule.from_dict(dict(row))
    binding = stored_binding(schedule)
    account = bound_account(schedule)
    work_fields = changes.keys() & {"instructions", "template", "executor"}
    if "executor" in changes:
        from agno.scheduler.executor import run_deadline

        # Dispatch owns the claim before the executor inserts a running history row.
        last_start = schedule.locked_at if schedule.locked_by else None
        if runs is not None:
            running = sess.execute(
                select(func.max(runs.c.triggered_at)).where(
                    runs.c.schedule_id == schedule_id, runs.c.status == "running"
                )
            ).scalar()
            if running is not None:
                last_start = max(last_start or 0, running)
        if last_start is not None and (
            not schedule.timeout_seconds or run_deadline(last_start, schedule.timeout_seconds) >= time.time()
        ):
            # An account approval covers the complete work. Retry it as one change after the run.
            deferred = work_fields.copy() if account else {"executor"}
            for key in sorted(deferred):
                changes.pop(key)
                declared[key] = previous[key]
                conflicts.append(f"{key} (run in progress, retry on next deploy)")
            work_fields -= deferred
    if work_fields:
        # A person's grant covers the work they approved. Only the deployment may renew its own binding.
        grant = payload.get("_agno_company_acceptance")
        deployment_grant = account and binding.get("source") == "deployment" and account == fields["account"]
        if (AUTHORIZATION_KEY in payload and not deployment_grant) or (grant and grant != _DECLARED):
            for key in sorted(work_fields):
                del changes[key]
                conflicts.append(key)
    updates = {}
    if "instructions" in changes:
        payload["message"] = fields["payload"]["message"]
        skills = fields["payload"]["metadata"].get("skills")
        if skills:
            metadata["skills"] = skills
            metadata["instructions"] = fields["payload"]["metadata"]["instructions"]
        else:
            metadata.pop("skills", None)
            metadata.pop("instructions", None)
        payload["metadata"] = metadata
    if "template" in changes:
        metadata["template"] = changes["template"]
        payload["metadata"] = metadata
    if "executor" in changes:
        updates["endpoint"] = changes["executor"]
        updates.update(_schedule_endpoint_targets("company", changes["executor"]))
    if changes.keys() & {"instructions", "template", "executor"}:
        schedule.endpoint = updates.get("endpoint", schedule.endpoint)
        schedule.payload = payload
        if account and not matches_declared_work(schedule, fields):
            conflicts.extend(sorted(work_fields))
            updates.clear()
        else:
            if account:
                payload = binding_payload(schedule, account, "deployment", declared_account=account)
            updates["payload"] = payload
    if "cron" in changes:
        updates["cron_expr"] = changes["cron"]
    if "timezone" in changes:
        updates["timezone"] = changes["timezone"]
    if updates:
        _schedule_timing_updates(schedule, updates)
        sess.execute(table.update().where(table.c.id == schedule_id).values(**updates, updated_at=int(time.time())))
    return declared, conflicts


def sync_routine_declarations(sess, table, runs, declarations, goal_id, routines):
    """Lock the baseline and each matched schedule in the database that owns the schedules."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    match = declarations.c.goal_id == goal_id
    if not routines:
        existing = sess.execute(select(declarations.c.baseline).where(match)).scalar_one_or_none()
        if not (existing or {}).get("routines"):
            return []
    insert = pg_insert if sess.bind.dialect.name == "postgresql" else sqlite_insert
    sess.execute(
        insert(declarations)
        .values(goal_id=goal_id, baseline={})
        .on_conflict_do_nothing(index_elements=[declarations.c.goal_id])
    )
    baseline = sess.execute(select(declarations.c.baseline).where(match).with_for_update()).scalar_one()
    previous = baseline.get("routines", {})
    managed = {}
    conflicts: list[str] = []
    for schedule_id, fields in routines.items():
        adopt = "routines" not in baseline and fields["first_opt_in"]
        managed[schedule_id], keys = _sync_routine(
            sess, table, runs, goal_id, schedule_id, fields, previous.get(schedule_id, {}), adopt
        )
        conflicts.extend(f"Routine {fields['name']} {key}" for key in keys)
    if previous != managed:
        sess.execute(declarations.update().where(match).values(baseline={**baseline, "routines": managed}))
    return conflicts


def _merge_declaration(stored: dict, previous: dict, declared: dict) -> tuple[dict, list[str]]:
    """Compare a saved field with the last and current code values, independently of its neighbours."""
    changes = {}
    conflicts: list[str] = []
    for key, value in declared.items():
        saved = declaration_value(key, stored.get(key))
        new = declaration_value(key, value)
        prior = declaration_value(key, previous[key]) if key in previous else None
        if saved == new or (key in previous and prior == new):
            continue
        if key in previous and saved == prior:
            changes[key] = value
        else:
            # Without a matching baseline, preserve the independent edit.
            conflicts.append(key)

    return changes, conflicts


def sync_goal_declaration(
    sess: Any,
    goals: Any,
    declarations: Any,
    seed: Dict[str, Any],
    declared_fields: set[str],
    sources: Any = None,
    declared_sources: Optional[dict] = None,
    routine_names: Optional[list[str]] = None,
) -> tuple[dict, list[str], list[str]]:
    """Commit the Goal and the last explicitly declared values together, including on first install."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    validate_goal_fields({"name": seed["name"], "objective": seed["objective"]})
    insert = pg_insert if sess.bind.dialect.name == "postgresql" else sqlite_insert
    # The insert takes SQLite's write lock before reading. PostgreSQL also locks the Goal
    # row, keeping the saved fields and their baseline consistent with operator writes.
    goal_id = seed["id"]
    sess.execute(
        insert(goals)
        .values({**seed, "metadata": goal_metadata(seed.get("metadata"))})
        .on_conflict_do_nothing(index_elements=[goals.c.id])
    )
    goal = dict(sess.execute(select(goals).where(goals.c.id == goal_id).with_for_update()).mappings().one())
    if goal["deleted_at"] is not None:
        return goal, [], []

    goal_baseline = declarations.c.goal_id == goal_id
    baseline = sess.execute(select(declarations.c.baseline).where(goal_baseline).with_for_update()).scalar_one_or_none()
    declared = {key: seed[key] for key in ("name", "objective") if key in declared_fields}
    previous = baseline or {}
    if baseline is None:
        # Remember seed defaults that match on adoption. A field omitted today can then be
        # declared later, while a differing value on an existing installation remains an edit.
        previous = {
            key: seed[key]
            for key in ("name", "objective")
            if key not in declared and declaration_value(key, goal[key]) == declaration_value(key, seed[key])
        }
    goal_prior = goal if baseline is None else previous
    changes, conflicts = _merge_declaration(goal, goal_prior, declared)
    if changes:
        updated = sess.execute(
            goals.update().where(goals.c.id == goal_id).values(**changes, updated_at=int(time.time())).returning(goals)
        ).one()
        goal = dict(updated._mapping)
    latest = {**previous, **declared}
    if baseline is None and routine_names:
        # Company and scheduler storage can be separate. A restart after this commit must
        # finish first opt-in for the same Routines without adopting ones added later.
        latest["initial_routines"] = sorted(routine_names)
    if declared_sources is not None:
        prior_sources = previous.get("sources", {})
        managed = {}
        moves: dict = {}
        reserved = set(declared_sources)
        new_channels = {}
        for key, source in declared_sources.items():
            prior = prior_sources.get(key, {})
            if source["type"] == "slack" and (not prior or (prior["id"] != key and prior["id"] in declared_sources)):
                new_channels[key] = source
                continue
            entry, fields = _sync_source(sess, sources, goal, key, source, prior, moves, reserved)
            if entry is not None:
                managed[key] = entry
                reserved.add(entry["id"])
            conflicts.extend(f"Source {key} {field}" for field in fields)
        if moves:
            blocked = _apply_slack_moves(sess, sources, goal_id, moves)
            for key, entry in managed.items():
                if entry["id"] in blocked:
                    previous_fields = prior_sources.get(key, {}).get("fields", {})
                    if previous_fields.get("type") == "slack":
                        # Only the destination retries. Reader options have already reconciled.
                        previous_fields = {
                            **previous_fields,
                            "config": _with_slack_reader_options(previous_fields["config"], entry["fields"]["config"]),
                        }
                    entry["fields"] = previous_fields
                    conflicts.append(f"Source {entry['id']} reference/config.team_id")
        # Check channel occupancy after moves. Reserve explicit IDs before matching implicit declarations to chat Sources.
        for key, source in sorted(new_channels.items(), key=lambda item: item[1]["id"] is None):
            entry, fields = _sync_source(sess, sources, goal, key, source, {}, moves, reserved)
            if entry is not None:
                managed[key] = entry
                reserved.add(entry["id"])
            conflicts.extend(f"Source {key} {field}" for field in fields)
        if managed or "sources" in latest:
            latest["sources"] = managed
    if baseline is None:
        sess.execute(declarations.insert().values(goal_id=goal_id, baseline=latest))
    elif baseline != latest:
        sess.execute(declarations.update().where(goal_baseline).values(baseline=latest))
    return goal, conflicts, latest.get("initial_routines", [])
