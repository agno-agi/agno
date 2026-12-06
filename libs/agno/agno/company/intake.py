"""Coverage of an Intake scan, as recorded by the Source and proposal tools."""

import json
from collections import Counter, defaultdict
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

_SLACK_DISCONNECTED = {"Slack interface token is not configured", "A Slack Source needs a Slack interface on AgentOS"}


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


def retry_source(context, path, sources):
    """Only an exact document path returned by one Source in this run identifies a retry."""
    indexes = (
        (message.tool_args or {}, _object(message.content))
        for message in getattr(context, "messages", None) or []
        if message.role == "tool"
        and not message.from_history
        and not message.tool_call_error
        and message.tool_name == "read_goal_source"
    )
    return _document_source(path, sources, indexes)


def _document_source(path, sources, indexes):
    candidates = set()
    indexed = set()
    for args, index in indexes:
        if args.get("path"):
            continue
        entries = index.get("data")
        if not isinstance(entries, list):
            continue
        if not args.get("offset") and not args.get("pattern") and index.get("next_offset") is None:
            indexed.add(args.get("source_id"))
        if any(entry.get("path") == path for entry in entries):
            candidates.add(args.get("source_id"))
    matches = [source for source in sources if source["id"] in candidates]
    if len(matches) != 1:
        return None
    match = matches[0]
    # Issue numbers are repository-local, thread timestamps are channel-local, and file
    # names are workspace-local. An unscanned peer could have returned the same path.
    if any(
        source["id"] != match["id"] and source["id"] not in indexed and source["type"] == match["type"]
        for source in sources
    ):
        return None
    return match["id"]


def _provider(source):
    kind = source.get("type")
    return {"github": "GitHub", "slack": "Slack"}.get(kind) or source.get("reference")


def _read_selection(args):
    if args.get("path"):
        return (args["path"], args.get("content_offset") or 0, args.get("max_chars") or 8000)
    return (None, args.get("pattern") or None, args.get("offset") or 0, args.get("limit") or 20)


def _tool_results(output):
    """Include native team members and workflow steps with the run ID of the actual tool call."""
    if isinstance(output, list):
        for child in output:
            yield from _tool_results(child)
    elif isinstance(output, dict):
        for tool in output.get("tools") or []:
            yield output.get("run_id"), tool
        for key in ("member_responses", "step_results", "steps"):
            yield from _tool_results(output.get(key))


def intake_report(output: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """Describe saved Tasks and outstanding reads without using the agent's final message."""
    metadata = output.get("metadata") or {}
    if metadata.get("template") != "intake":
        return None

    sources: Dict[str, dict] = {}
    read = set()
    indexes = []
    listed_at = {}
    missing_ids = {}
    skipped: Dict[Tuple[str, tuple], str] = {}
    task_links: Dict[str, str] = {}
    counts: Counter = Counter()
    total_sources = 0
    for position, (run_id, tool) in enumerate(_tool_results(output)):
        name = tool.get("tool_name")
        if name not in {"list_goal_sources", "read_goal_source", "intake_goal_source"}:
            continue
        args = tool.get("tool_args") or {}
        if tool.get("tool_call_error"):
            reason = legacy_read_skip(tool)
            if not reason:
                continue
            result = {"skipped": reason}
        else:
            result = _object(tool.get("result"))
        if name == "list_goal_sources":
            if args.get("goal_id") == metadata.get("goal_id"):
                for row in result.get("data", []):
                    sources[row["id"]] = row
                    listed_at[row["id"]] = position
                page = result.get("meta") or {}
                total_sources = page.get("total_count", 0)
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
                if result["skipped"] == "Source not found" and args.get("path"):
                    missing_ids[key] = position
            elif isinstance(result.get("data"), list) or (
                result.get("path") and ("content_hash" in result or "note" in result)
            ):
                if isinstance(result.get("data"), list):
                    indexes.append((args, result))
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
            created = (
                task_id not in task_links
                and run_id is not None
                and any(item.get("run_id") == run_id for item in result["evidence"])
            )
            counts[(source_id, created)] += 1
            task_links[task_id] = f"[{task_id}](/company/tasks/{quote(task_id, safe='')})"

    attempted = read | {key[0] for key in skipped}
    for source_id, source in sources.items():
        if source.get("readable") and source_id not in attempted:
            skipped[(source_id, (None,))] = "no read was attempted"

    missing_pages = total_sources > len(sources)
    sentences = []
    for (source_id, created), count in counts.items():
        provider = _provider(sources.get(source_id, {})) or source_id
        if created:
            noun = "Task" if count == 1 else "Tasks"
            sentences.append(f"{count} {noun} proposed from {provider}.")
        else:
            noun = "proposal matched an existing Task" if count == 1 else "proposals matched existing Tasks"
            sentences.append(f"{count} {noun} from {provider}.")
    if not any(created for _, created in counts):
        sentences.insert(0, "0 new Tasks proposed.")
    if not read:
        sentences.insert(0, "No Source could be read.")
    if missing_pages:
        sentences.append("The Goal’s Source list had more pages to check.")

    groups = defaultdict(list)
    for (source_id, selection), reason in skipped.items():
        path = selection[0]
        source = sources.get(source_id, {})
        label = source.get("reference") or source_id
        if path:
            label = f"{label} ({path})"
        if reason in _SLACK_DISCONNECTED:
            reason = "Slack isn’t connected"
        groups[(_provider(source) or "Source", reason)].append(label)
    for (provider, reason), labels in groups.items():
        labels = list(dict.fromkeys(labels))
        sentences.append(f"{provider} skipped for {' and '.join(labels)} because {reason.rstrip('.')}.")
    content = " ".join(sentences)
    if task_links:
        content += "\n\n" + ", ".join(task_links.values())
    return {
        "outcome": "failed" if not read else "partial" if skipped or missing_pages else "complete",
        "content": content,
    }
