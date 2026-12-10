"""Coverage of an Intake scan, as recorded by the Source and proposal tools."""

import json
import re
from collections import Counter, defaultdict
from itertools import chain
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

from agno.registry._reserved import MINI_AGENT_ID

_SLACK_DISCONNECTED = {"Slack interface token is not configured", "A Slack Source needs a Slack interface on AgentOS"}


def scans_sources(metadata: Dict[str, Any]) -> bool:
    """Legacy Intake and the scan-sources skill both record Source coverage."""
    skills = metadata.get("skills")
    return metadata.get("template") == "intake" or (isinstance(skills, list) and "scan-sources" in skills)


def legacy_read_skip(tool):
    """An in-flight scan may contain a read recorded before skips were structured."""
    if (
        tool.get("tool_name") == "read_goal_source"
        and tool.get("tool_call_error")
        and isinstance((tool.get("tool_args") or {}).get("source_id"), str)
    ):
        reason = tool.get("result")
        if isinstance(reason, str) and (reason == "Source not found" or reason in _SLACK_DISCONNECTED):
            return reason
    return None


def _object(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _current_reads(context):
    return (
        (message.tool_args or {}, _object(message.content))
        for message in getattr(context, "messages", None) or []
        if message.role == "tool"
        and not message.from_history
        and not message.tool_call_error
        and message.tool_name == "read_goal_source"
    )


def retry_source(context, path, sources):
    """Only an exact document path returned by one Source in this run identifies a retry."""
    return _document_source(path, sources, _current_reads(context))


def corrected_proposal_source(context, requested_id, links, hashes):
    """A corrected read identifies a proposal only for evidence actually read in this run."""
    observed = defaultdict(set)
    for args, doc in _current_reads(context):
        source_id = doc.get("source_id")
        if args.get("source_id") != requested_id or not source_id or source_id == requested_id:
            continue
        if doc.get("run_id") == context.run_id and doc.get("path") == args.get("path") and doc.get("content_hash"):
            observed[source_id].add((doc["link"], doc["content_hash"]))
    if len(observed) == 1 and links and set(links) == set(hashes):
        source_id, evidence = next(iter(observed.items()))
        if set(hashes.items()) <= evidence:
            return source_id
    return None


def _document_source(path, sources, indexes):
    candidates = set()
    pages = defaultdict(list)
    for args, index in indexes:
        if args.get("path"):
            continue
        entries = index.get("data")
        if not isinstance(entries, list):
            continue
        if not args.get("pattern"):
            next_offset = index.get("next_offset")
            end = index.get("total_count") if next_offset is None else next_offset
            if isinstance(end, int):
                pages[args.get("source_id")].append((end - len(entries), end, next_offset is None))
        if any(entry.get("path") == path for entry in entries):
            candidates.add(args.get("source_id"))
    matches = [source for source in sources if source["id"] in candidates]
    if len(matches) != 1:
        return None
    match = matches[0]
    # Issue numbers are repository-local, thread timestamps are channel-local, and file
    # names are workspace-local. An unscanned peer could have returned the same path.
    if any(
        source["id"] != match["id"] and _could_contain(source, path) and not _fully_indexed(pages[source["id"]])
        for source in sources
    ):
        return None
    return match["id"]


def _fully_indexed(pages):
    """The unfiltered pages must cover every offset from zero through a terminal page."""
    covered = 0
    for offset, end, last in sorted(pages):
        if offset > covered:
            break
        if last:
            return True
        covered = max(covered, end)
    return False


def _could_contain(source, path):
    kind = source["type"]
    if kind == "website":
        return path == source["reference"]
    if kind == "github":
        return re.fullmatch(r"(issues|pull)/[1-9][0-9]*", path) is not None
    if kind == "slack":
        return re.fullmatch(r"\d{10}\.\d{6}", path) is not None
    return not (kind == "git" and source["reference"].startswith("https://")) and "://" not in path


def _provider(source):
    kind = source.get("type")
    return {"github": "GitHub", "slack": "Slack"}.get(kind) or source.get("reference")


def _read_selection(args):
    if args.get("path"):
        return (args["path"], args.get("content_offset") or 0, args.get("max_chars") or 8000)
    return (None, args.get("pattern") or None, args.get("offset") or 0, args.get("limit") or 20)


def _tool_results(output, seen_runs, workflow_run_id=None):
    """Yield each tool with the run IDs that its saved evidence can carry."""
    if isinstance(output, list):
        for child in output:
            yield from _tool_results(child, seen_runs, workflow_run_id)
    elif isinstance(output, dict):
        run_id = output.get("run_id")
        # A Workflow stores Team member runs both inside the Team and beside it.
        if run_id and output.get("tools"):
            if run_id in seen_runs:
                return
            seen_runs.add(run_id)
        evidence_run_ids = {run_id, workflow_run_id} - {None}
        own_tools = ((evidence_run_ids, tool) for tool in output.get("tools") or [])
        # Batched calls are stored in request order and delegated calls under each
        # member. Replay by completion time so only a later read settles a skip.
        member_tools = _tool_results(output.get("member_responses"), seen_runs, workflow_run_id)
        yield from sorted(chain(own_tools, member_tools), key=_tool_completion_time)
        for key in ("step_results", "steps"):
            yield from _tool_results(output.get(key), seen_runs, workflow_run_id)
        # Step tools can receive the enclosing Workflow’s RunContext when they save evidence.
        yield from _tool_results(output.get("step_executor_runs"), seen_runs, run_id)


def _finding_notices(output):
    from agno.db.schemas.findings import FINDING_DUPLICATE_TASK_NOTE, FINDING_LIMIT_NOTE

    notes = {}
    for _, tool in _tool_results(output, set()):
        if tool.get("tool_name") != "report_goal_finding" or tool.get("tool_call_error"):
            continue
        result = _object(tool.get("result"))
        if result.get("status") == "finding_limit_reached":
            notes["finding_limit_note"] = FINDING_LIMIT_NOTE
        elif result.get("created") is False and (tool.get("tool_args") or {}).get("proposed_task"):
            notes["duplicate_task_note"] = FINDING_DUPLICATE_TASK_NOTE
    return notes


def _tool_completion_time(entry):
    _, tool = entry
    return (tool.get("metrics") or {}).get("end_time") or tool.get("created_at") or 0


def _task_link(task_id, project_id):
    task = quote(task_id, safe="")
    path = f"/company/projects/{quote(project_id, safe='')}?task={task}" if project_id else f"/company/tasks/{task}"
    return f"[{task_id}]({path})"


def _ignored_instructions(message):
    """Preserve Mini Agent's final disclosure separately from its account of scan progress."""
    if not isinstance(message, str):
        return ""
    heading = "## Ignored instructions"
    lines = message.splitlines()
    if heading in lines:
        notice = "\n".join(lines[lines.index(heading) + 1 :]).strip()
    else:
        # Earlier prompts asked for the disclosure at the end without specifying a heading.
        notice = message.strip().rsplit("\n\n", 1)[-1].strip()
        if not notice.casefold().startswith("i ignored "):
            return ""
    return f"\n\n{heading}\n\n{notice}" if notice else ""


def intake_report(output: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Compute Intake coverage and Task counts from tool results."""
    metadata = output.get("metadata") or {}
    if not scans_sources(metadata):
        return None

    sources: Dict[str, dict] = {}
    read = set()
    refused: Dict[str, list] = {}
    indexes = []
    listed_at: Dict[str, int] = {}
    missing_ids = {}
    skipped: Dict[Tuple[str, tuple], str] = {}
    findings: Dict[str, dict] = {}
    task_links: Dict[str, str] = {}
    tasks: Dict[str, dict] = {}
    intake_proposals = []
    counts: Counter = Counter()
    projects = {}
    index_read_at = {}
    website_indexes = set()
    total_sources = None
    for position, (evidence_run_ids, tool) in enumerate(_tool_results(output, set())):
        name = tool.get("tool_name")
        if name not in {
            "list_goal_sources",
            "read_goal_source",
            "intake_goal_source",
            "propose_company_project",
            "report_goal_finding",
        }:
            continue
        args = tool.get("tool_args") or {}
        if tool.get("tool_call_error"):
            reason = legacy_read_skip(tool)
            if not reason:
                if name == "read_goal_source" and isinstance(args.get("source_id"), str):
                    # The refusal fails the run. Coverage keeps its reason beside the Source.
                    entry = {"path": args.get("path") or None, "reason": str(tool.get("result") or "the read failed")}
                    entries = refused.setdefault(args["source_id"], [])
                    if entry not in entries:
                        entries.append(entry)
                continue
            result = {"skipped": reason}
        else:
            result = _object(tool.get("result"))
        if name == "list_goal_sources":
            if args.get("goal_id") == metadata.get("goal_id") and isinstance(result.get("data"), list):
                if (args.get("page") or 1) == 1:
                    sources.clear()
                    listed_at.clear()
                for row in result["data"]:
                    sources[row["id"]] = row
                    listed_at[row["id"]] = position
                page = result.get("meta") or {}
                total_sources = page.get("total_count")
            continue
        if name == "propose_company_project":
            if result.get("id") and result.get("goal_id") == metadata.get("goal_id"):
                projects[result["id"]] = result
            continue
        if name == "report_goal_finding":
            if result.get("id") and result.get("goal_id") == metadata.get("goal_id"):
                # Older run records only carry the saved Finding.
                created = result.get(
                    "created", result.get("reported_by_run_id", result.get("run_id")) in evidence_run_ids
                )
                if created or result["id"] not in findings:
                    findings[result["id"]] = {
                        "finding_id": result["id"],
                        "title": result.get("title") or (args.get("title") if created else None) or result["id"],
                        "created": created,
                        "task_id": result.get("task_id"),
                    }
                    if created and result.get("task_created") is False and args.get("proposed_task"):
                        findings[result["id"]]["task_reused"] = True
                task_id = result.get("task_id")
                proposal = args.get("proposed_task")
                if result.get("task_created", created) and task_id and isinstance(proposal, dict):
                    evidence = result.get("evidence") or args.get("evidence") or []
                    source_ids = list(dict.fromkeys(item["source_id"] for item in evidence))
                    project_id = result.get("project_id")
                    tasks.setdefault(
                        task_id,
                        {
                            "task_id": task_id,
                            "title": proposal["title"],
                            "finding_id": result["id"],
                            "source_ids": source_ids,
                            "project_id": project_id,
                            "created": True,
                        },
                    )
                    task_links[task_id] = _task_link(task_id, project_id)
            continue
        requested_id = args.get("source_id")
        if not isinstance(requested_id, str):
            continue
        source_id = result.get("source_id") or requested_id
        if name == "read_goal_source":
            # A different document, fragment or page cannot settle an earlier skipped read.
            selection = _read_selection(args)
            key = (source_id, selection)
            if result.get("skipped"):
                skipped[key] = result["skipped"]
                if result["skipped"] == "Source not found":
                    missing_ids[key] = position
            elif isinstance(result.get("data"), list) or (
                result.get("path") and ("content_hash" in result or "note" in result)
            ):
                if isinstance(result.get("data"), list):
                    indexes.append((args, result))
                    index_read_at[key] = position
                    if (result.get("source_type") or sources.get(source_id, {}).get("type")) == "website":
                        website_indexes.add(source_id)
                        continue
                elif missing_ids:
                    # Mini Agent can also refresh the list and issue the corrected call itself.
                    for missing, failed_at in list(missing_ids.items()):
                        if (
                            missing[1] == selection
                            and source_id in sources
                            and len(sources) == total_sources
                            and all(listed > failed_at for listed in listed_at.values())
                            and _document_source(result["path"], sources.values(), indexes) == source_id
                        ):
                            skipped.pop(missing, None)
                            del missing_ids[missing]
                read.add(source_id)
                skipped.pop(key, None)
                skipped.pop((requested_id, selection), None)
            continue
        task_id = result.get("id")
        if task_id and result.get("evidence"):
            # Intake rereads the evidence before the database returns the new or existing Task.
            read.add(source_id)
            intake_proposals.append((task_id, source_id, evidence_run_ids, result))

    # The Finding receipt identifies the creator even if Intake returned the shared Task first.
    for task_id, source_id, evidence_run_ids, result in intake_proposals:
        created = task_id not in task_links and any(
            item.get("run_id") in evidence_run_ids for item in result["evidence"]
        )
        counts[(source_id, created)] += 1
        project_id = result.get("project_id")
        task_links[task_id] = _task_link(task_id, project_id)
        tasks.setdefault(
            task_id,
            {
                "task_id": task_id,
                "title": result.get("title"),
                "project_id": project_id,
                "source_id": source_id,
                "created": created,
            },
        )
    for finding in findings.values():
        if finding.get("task_reused") and finding["task_id"] in tasks:
            tasks[finding["task_id"]].setdefault("finding_id", finding["finding_id"])

    # An unknown index has no document to identify its Source. A full catalog and
    # the same successful index selection on every readable Source cover every possibility.
    readable = [source_id for source_id, row in sources.items() if row.get("readable")]
    for key, failed_at in missing_ids.items():
        selection = key[1]
        if (
            selection[0] is None
            and readable
            and len(sources) == total_sources
            and all(index_read_at.get((source_id, selection), -1) > failed_at for source_id in readable)
        ):
            skipped.pop(key, None)

    attempted = read | set(refused) | {key[0] for key in skipped}
    for source_id, source in sources.items():
        if source.get("readable") and source_id not in attempted:
            reason = "the configured page was not fetched" if source_id in website_indexes else "no read was attempted"
            skipped[(source_id, (None,))] = reason

    missing_pages = total_sources is None or total_sources != len(sources)
    sentences = []
    for (source_id, created), count in counts.items():
        provider = _provider(sources.get(source_id, {})) or source_id
        if created:
            noun = "Task" if count == 1 else "Tasks"
            sentences.append(f"{count} {noun} proposed from {provider}.")
        else:
            noun = "proposal matched an existing Task" if count == 1 else "proposals matched existing Tasks"
            sentences.append(f"{count} {noun} from {provider}.")
    for finding in findings.values():
        if finding["created"]:
            sentences.append(f"Finding reported: {finding['title']}.")
            if finding.get("task_reused"):
                sentences.append("The Finding matched an existing Task.")
            elif finding["task_id"]:
                sentences.append("One Task proposed with the Finding.")
        else:
            sentences.append(f"Matched existing Finding: {finding['title']}.")
    if not any(created for _, created in counts) and not any(
        f["created"] and f["task_id"] and not f.get("task_reused") for f in findings.values()
    ):
        sentences.insert(0, "0 new Tasks proposed.")
    if not read:
        sentences.insert(0, "No Source could be read.")
    for project in projects.values():
        status = "deleted" if project.get("deleted_at") else project["status"]
        state = "needs human approval" if status == "proposed" else f"is {status}"
        sentences.append(f"Project {project['name']} {state}.")
    if total_sources is None:
        sentences.append("The Goal’s Source list was not checked.")
    elif missing_pages:
        sentences.append("The Goal’s Source list had more pages to check.")

    groups = defaultdict(list)
    # Every listed or touched Source, in list order, for clients that show coverage per Source.
    coverage: Dict[str, dict] = {}
    for source_id in chain(sources, read, refused, (key[0] for key in skipped)):
        source = sources.get(source_id, {})
        coverage.setdefault(
            source_id,
            {
                "source_id": source_id,
                "type": source.get("type"),
                "reference": source.get("reference"),
                "read": source_id in read,
                "skipped": [],
            },
        )
    for (source_id, selection), reason in skipped.items():
        path = selection[0]
        source = sources.get(source_id, {})
        label = source.get("reference") or source_id
        if path:
            label = f"{label} ({path})"
        if reason in _SLACK_DISCONNECTED:
            reason = "Slack isn’t connected"
        groups[(_provider(source) or "Source", reason)].append(label)
        # Reads of one document at different offsets share a path and a reason.
        if {"path": path, "reason": reason} not in coverage[source_id]["skipped"]:
            coverage[source_id]["skipped"].append({"path": path, "reason": reason})
    for source_id, entries in refused.items():
        coverage[source_id]["skipped"].extend(entry for entry in entries if entry not in coverage[source_id]["skipped"])
    for (provider, reason), labels in groups.items():
        labels = list(dict.fromkeys(labels))
        sentences.append(f"{provider} skipped for {' and '.join(labels)} because {reason.rstrip('.')}.")
    content = " ".join(sentences)
    if task_links:
        content += "\n\n" + ", ".join(task_links.values())
    if output.get("agent_id") == MINI_AGENT_ID:
        content += _ignored_instructions(output.get("content"))
    return {
        "outcome": "failed" if not read else "partial" if skipped or missing_pages else "complete",
        "content": content,
        "sources": list(coverage.values()),
        "tasks": list(tasks.values()),
        **({"findings": list(findings.values())} if findings else {}),
    }
