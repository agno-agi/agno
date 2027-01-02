"""Read-only projections of persisted top-level turns for private history reviews."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import Connection, Table, Text, and_, case, cast, func, or_, select, tuple_

from agno.db.schemas.scheduler import COMPONENT_VERSION_METADATA_KEY
from agno.run.base import RunErrorCause


@dataclass(frozen=True)
class HistoryQuery:
    start: int
    end: int
    limit: int = 20
    query: Optional[str] = None
    status: Optional[str] = None
    session_id: Optional[str] = None
    cursor: Optional[Tuple[int, str]] = None
    include_cursor: bool = False
    group_by: Optional[str] = None
    run_id: Optional[str] = None
    before: int = 0
    after: int = 0
    include_tools: bool = False
    include_steps: bool = False
    public_only: bool = False
    enforce_window: bool = False
    preview_tools: bool = False
    sample: bool = False


def query_history(
    connection: Connection,
    runs: Table,
    sessions: Table,
    allowed: Dict[str, List[str]],
    request: HistoryQuery,
) -> Dict[str, Any]:
    """Apply the same positive component and parent predicates *before* every read."""
    r, s = runs.c, sessions.c
    postgres = connection.dialect.name == "postgresql"

    def field(*path: str) -> Any:
        if postgres:
            return func.jsonb_extract_path_text(r.run_data, *path, type_=Text)
        return cast(func.json_extract(r.run_data, "$." + ".".join(path)), Text)

    components = []
    for kind, ids in allowed.items():
        column = kind + "_id"
        # The upsert key is run_id. Exclude stale columns if a conflicting
        # payload was written for a different component.
        components.append(
            and_(r.run_type == kind, r[column].in_(ids), s[column] == r[column], field(column) == r[column])
        )
    if not components:
        raise PermissionError("No authorized components")

    # A team or workflow session can also contain executor runs. Require an
    # explicit match on both rows, even when a caller already knows a run id.
    source = runs.join(sessions, s.session_id == r.session_id)
    predicates = [
        or_(*components),
        s.session_type == r.run_type,
        r.parent_run_id.is_(None),
        or_(r.run_type != "agent", r.team_id.is_(None)),
        or_(r.run_type == "workflow", r.workflow_id.is_(None)),
        or_(field("session_id").is_(None), field("session_id") == r.session_id),
        field("forked_from_session_id").is_(None),
        ~r.run_id.endswith(".sandbox"),
    ]
    if request.public_only:
        # Check the whole session, even outside the requested window. A public answer
        # may have been conditioned on earlier private or unclassified turns.
        other = runs.alias("other_turn")
        origin = (
            func.jsonb_extract_path_text(other.c.run_data, "origin", type_=Text)
            if postgres
            else func.json_extract(other.c.run_data, "$.origin")
        )
        mixed = (
            select(1)
            .select_from(other)
            .where(
                other.c.session_id == r.session_id,
                other.c.parent_run_id.is_(None),
                func.coalesce(origin, "unknown") != "public",
            )
            .correlate(runs)
            .exists()
        )
        predicates.extend([field("origin") == "public", ~mixed])
    component_id = case((r.run_type == "agent", r.agent_id), (r.run_type == "team", r.team_id), else_=r.workflow_id)
    # Never reconstruct the input from model messages: they may contain injected
    # knowledge, system prompts, tool outputs or previous turns. Only scalar
    # agent/team inputs can unambiguously represent a single original message.
    original = field("input", "input_content")
    if postgres:
        is_text = func.jsonb_typeof(func.jsonb_extract_path(r.run_data, "input", "input_content")) == "string"
        workflow_text = func.jsonb_typeof(func.jsonb_extract_path(r.run_data, "input")) == "string"
    else:
        is_text = func.json_type(r.run_data, "$.input.input_content") == "text"
        workflow_text = func.json_type(r.run_data, "$.input") == "text"
    question = case((r.run_type == "workflow", field("input")), (is_text, original))
    answer = case((r.status == "COMPLETED", field("content")))

    cause = field("error_cause")
    safe_cause = case((cause.in_([item.value for item in RunErrorCause]), cause))
    if request.run_id is None or request.enforce_window:
        predicates.extend([r.created_at >= request.start, r.created_at < request.end])
        if request.status:
            predicates.append(r.status == request.status)
        if request.session_id:
            predicates.append(s.session_id == request.session_id)
    if request.group_by:
        if request.group_by == "failure":
            predicates.append(r.status == "ERROR")
        if request.group_by == "question":
            predicates.extend([or_(r.run_type != "workflow", workflow_text), func.trim(question) != ""])
        day = (
            func.to_char(func.timezone("UTC", func.to_timestamp(r.created_at)), "YYYY-MM-DD")
            if postgres
            else func.date(r.created_at, "unixepoch")
        )
        # Preserve the complete normalized value for grouping. Bound only the
        # returned preview so different long questions never count as identical.
        key = {
            "component": r.run_type + ":" + component_id,
            "day": day,
            "status": r.status,
            "failure": func.coalesce(safe_cause, "unknown"),
            "question": func.lower(func.trim(question)),
        }[request.group_by]
        groups = select(key.label("key"), r.run_id, r.session_id).select_from(source).where(*predicates).subquery()
        count = func.count()
        sessions_count = func.count(func.distinct(groups.c.session_id))
        totals = connection.execute(select(count, sessions_count).select_from(groups)).one()
        grouped = (
            select(
                func.substr(groups.c.key, 1, 321).label("group"),
                count.label("runs"),
                sessions_count.label("sessions"),
                func.min(groups.c.run_id).label("run_id"),
            )
            .group_by(groups.c.key)
            .order_by(count.desc(), groups.c.key)
            .limit(request.limit + 1)
        )
        return {
            "total_runs": totals[0],
            "total_sessions": totals[1],
            "groups": [dict(row) for row in connection.execute(grouped).mappings()],
        }

    size = 2048 if request.run_id else 240
    columns = [
        r.run_id,
        r.session_id,
        r.run_type.label("component_type"),
        component_id.label("component_id"),
        r.created_at,
        r.status,
        func.substr(field("metadata", COMPONENT_VERSION_METADATA_KEY), 1, 16).label("version"),
        func.substr(question, 1, size + 1).label("input"),
        func.substr(answer, 1, size + 1).label("output"),
    ]

    if request.preview_tools:
        # Compare tool selection across turns without fetching arguments, results
        # or a full tools array for every search hit. read_run has more detail.
        for i in range(3):
            name = (
                field("tools", str(i), "tool_name")
                if postgres
                else func.json_extract(r.run_data, f"$.tools[{i}].tool_name")
            )
            columns.append(func.substr(name, 1, 100).label(f"tool_{i}"))

    if request.sample:
        # Rank IDs after applying the same permissions, parent and window filters as search.
        # Only materialize text previews for the selected turns, even on very large stores.
        turn_order = (r.created_at, r.run_index, r.run_id)
        normalized = func.nullif(func.lower(func.trim(question)), "")
        eligible = (
            select(
                r.run_id,
                r.session_id,
                r.created_at,
                (r.status == "ERROR").label("failed"),
                func.count().over(partition_by=r.session_id).label("turn_count"),
                func.lag(r.run_id).over(partition_by=r.session_id, order_by=turn_order).label("previous"),
                func.row_number()
                .over(
                    partition_by=r.session_id,
                    order_by=((r.status == "ERROR").desc(), *(col.desc() for col in turn_order)),
                )
                .label("anchor"),
                case((normalized.is_not(None), func.count().over(partition_by=normalized))).label("frequency"),
            )
            .select_from(source)
            .where(*predicates)
            .subquery()
            .c
        )
        # One anchor per session, preferring the latest failed turn. Time tiles
        # spread the general sample across the full eligible population.
        c = (
            select(
                eligible.run_id,
                eligible.session_id,
                eligible.previous,
                eligible.failed,
                eligible.frequency,
                func.count().over().label("population"),
                func.sum(eligible.turn_count).over().label("population_runs"),
                func.ntile(100).over(order_by=(eligible.created_at, eligible.session_id)).label("tile"),
            )
            .where(eligible.anchor == 1)
            .subquery()
            .c
        )
        ranks = (
            select(
                c.run_id,
                c.previous,
                c.population,
                c.population_runs,
                c.tile,
                func.row_number().over(partition_by=c.tile, order_by=c.session_id).label("within_tile"),
                func.row_number().over(order_by=(c.failed.desc(), c.session_id)).label("failure_rank"),
                func.row_number().over(order_by=(c.previous.is_(None), c.session_id)).label("followup_rank"),
                func.row_number().over(order_by=(c.frequency.asc().nulls_last(), c.session_id)).label("rare_rank"),
                c.failed,
                c.frequency,
            )
            .subquery()
            .c
        )
        # At most 100 time tiles and 20 + 40 + 50 candidates, allowing
        # earlier categories to consume overlapping candidates.
        candidates = connection.execute(
            select(*ranks).where(
                or_(
                    ranks.within_tile == 1,
                    ranks.failure_rank <= 20,
                    ranks.followup_rank <= 40,
                    ranks.rare_rank <= 50,
                )
            )
        ).all()
        chosen: Dict[str, str] = {}
        previous: Dict[str, str] = {}
        for row in candidates:
            if row.failed and row.failure_rank <= 20:
                chosen[row.run_id] = "failure"
        for row in sorted(candidates, key=lambda x: x.followup_rank):
            if row.previous and row.run_id not in chosen and len(previous) < 20:
                chosen[row.run_id] = "followup"
                previous[row.run_id] = row.previous
        rare = 0
        for row in sorted(candidates, key=lambda x: x.rare_rank):
            if row.frequency and row.run_id not in chosen and rare < 10:
                chosen[row.run_id] = "infrequent"
                rare += 1
        general = sorted((x for x in candidates if x.within_tile == 1 and x.run_id not in chosen), key=lambda x: x.tile)
        remaining = min(100 - len(chosen), len(general))
        for i in range(remaining):
            chosen[general[i * len(general) // remaining].run_id] = "time"
        # Recheck eligibility in the payload query too. The selected IDs alone
        # never confer access if public admission changed between statements.
        selected = (
            select(*columns, safe_cause.label("error_cause"))
            .select_from(source)
            .where(*predicates, r.run_id.in_([*chosen, *previous.values()]))
        )
        by_id = {row["run_id"]: dict(row) for row in connection.execute(selected).mappings()}
        examples = []
        for rid, reason in chosen.items():
            if rid not in by_id:
                continue
            pair = [by_id[rid]]
            if rid in previous and previous[rid] in by_id:
                pair.insert(0, by_id[previous[rid]])
            examples.append({"reason": reason, "turns": pair})
        return {
            "sample": examples,
            "total_sessions": candidates[0].population if candidates else 0,
            "total_runs": int(candidates[0].population_runs) if candidates else 0,
        }

    if request.run_id:
        columns += [
            r.run_index,
            safe_cause.label("error_cause"),
            func.substr(field("metrics", "duration"), 1, 32).label("duration"),
            func.substr(field("metrics", "total_tokens"), 1, 32).label("total_tokens"),
        ]
        # Additional diagnostic data is projected for the selected run only.
        # Never deserialize a session or an unbounded tool result.
        for include, name in [(request.include_tools, "tools"), (request.include_steps, "step_results")]:
            if include:
                columns.append(case((r.run_id == request.run_id, func.substr(field(name), 1, 65537))).label(name))
        turns = select(*columns).select_from(source).where(*predicates)
        target = connection.execute(turns.where(r.run_id == request.run_id)).mappings().first()
        if not target:
            return {"runs": []}
        if target["run_index"] is None:
            return {"runs": [dict(target)], "missing_index": True}
        turns = turns.where(r.session_id == target["session_id"])
        position = tuple_(r.run_index, r.run_id)
        anchor = (target["run_index"], target["run_id"])
        rows = [dict(target)]
        if request.before:
            earlier = turns.where(position < anchor).order_by(r.run_index.desc(), r.run_id.desc()).limit(request.before)
            rows = [dict(row) for row in connection.execute(earlier).mappings()][::-1] + rows
        if request.after:
            later = turns.where(position > anchor).order_by(r.run_index, r.run_id).limit(request.after)
            rows.extend(dict(row) for row in connection.execute(later).mappings())
        return {"runs": rows}

    if request.query:
        predicates.append(
            or_(question.icontains(request.query, autoescape=True), answer.icontains(request.query, autoescape=True))
        )
    if request.cursor:
        order = tuple_(r.created_at, r.run_id)
        predicates.append(order <= request.cursor if request.include_cursor else order < request.cursor)
    page = (
        select(*columns)
        .select_from(source)
        .where(*predicates)
        .order_by(r.created_at.desc(), r.run_id.desc())
        .limit(request.limit + 1)
    )
    return {"runs": [dict(row) for row in connection.execute(page).mappings()]}
