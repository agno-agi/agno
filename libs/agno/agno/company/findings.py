"""Verify Finding evidence against the Routine run and the current Source documents."""

import time
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from agno.company.intake import _current_reads
from agno.db.schemas.findings import FINDING_EVIDENCE_CHANGED, FINDING_HASH_NOT_OBSERVED, FindingReport
from agno.db.schemas.tasks import task_finding_id


async def _finding_to_acknowledge(task, authority, user_id) -> Optional[str]:
    from agno.company.execution import _ExecutorAuthorization
    from agno.db.schemas.tasks import _finding_needs_approval
    from agno.run.authorization import _aallowed

    if not user_id or not _finding_needs_approval(task) or isinstance(authority, _ExecutorAuthorization):
        return None
    for resource, action in (("goals", "read"), ("findings", "read"), ("findings", "write")):
        if not await _aallowed(authority, resource, action):
            return None
    return task_finding_id(task)


def _linked_evidence(task):
    return task and task_finding_id(task) and task.get("evidence")


def _redact_task_evidence(tasks):
    return [{**task, "evidence": []} if _linked_evidence(task) else task for task in tasks]


def _visible_task_evidence(tasks, authority):
    from agno.run.authorization import _allowed

    if any(_linked_evidence(task) for task in tasks) and not _allowed(authority, "sources", "read"):
        return _redact_task_evidence(tasks)
    return tasks


async def _avisible_task_evidence(tasks, authority):
    from agno.run.authorization import _aallowed

    if any(_linked_evidence(task) for task in tasks) and not await _aallowed(authority, "sources", "read"):
        return _redact_task_evidence(tasks)
    return tasks


def observed_evidence(context, report: FindingReport):
    observed = {
        (doc.get("source_id"), doc.get("link"), doc.get("content_hash")): doc["path"]
        for args, doc in _current_reads(context)
        if args.get("path")
        and doc.get("path") == args["path"]
        and doc.get("run_id") == context.run_id
        and doc.get("content")
    }
    observed_links = {(source_id, link) for source_id, link, _ in observed}
    groups: Dict[str, Dict[str, dict]] = {}
    for item in report.evidence:
        path = observed.get((item.source_id, item.link, item.content_hash))
        if path is None:
            if (item.source_id, item.link) in observed_links:
                raise ValueError(FINDING_HASH_NOT_OBSERVED)
            raise ValueError("Every Finding link and hash must come from a document read in this run")
        groups.setdefault(item.source_id, {})[item.link] = {**item.model_dump(), "run_id": context.run_id, "path": path}
    return groups


def verify_documents(source, run_id, expected, documents):
    actual = {doc["link"]: doc["content_hash"] for doc in documents}
    if actual != {link: item["content_hash"] for link, item in expected.items()}:
        if source["type"] == "github":
            from agno.company.github_source import _invalidate_documents

            changed = [item["path"] for link, item in expected.items() if actual.get(link) != item["content_hash"]]
            _invalidate_documents(source, run_id, changed)
        raise ValueError(FINDING_EVIDENCE_CHANGED)


def _finding_task_key(sources, evidence, slack):
    """Use Intake's Task identity only when all the evidence names one issue or thread."""
    from agno.company.sources import _proposal_dedupe_key

    links = {item["link"] for item in evidence}
    if len(links) != 1:
        return None
    keys = set()
    for source in sources:
        if source["type"] not in {"github", "slack"}:
            return None
        proposal_key = ""
        if source["type"] == "slack":
            from agno.company.slack_source import slack_proposal_key

            proposal_key = slack_proposal_key(source, list(links), slack)
        keys.add(_proposal_dedupe_key(source, list(links), proposal_key))
    return keys.pop() if len(keys) == 1 else None


def _report_receipt(finding, saved, task):
    created = saved["id"] == finding["id"]
    task_created = created and task is not None and saved["task_id"] == task["id"]
    return {
        **saved,
        "created": created,
        "task_created": task_created,
        "project_id": task["project_id"] if task_created else None,
    }


def records(
    report: FindingReport,
    goal_id: str,
    routine_id: str,
    reported_by_run_id: str,
    evidence: List[dict],
    project_id: Optional[str],
    user_id: Optional[str],
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    finding = {
        **report.model_dump(exclude={"evidence", "proposed_task"}),
        "id": str(uuid4()),
        "goal_id": goal_id,
        "routine_id": routine_id,
        "reported_by_run_id": reported_by_run_id,
        "created_at": int(time.time()),
        "evidence": evidence,
        "task_id": None,
    }
    task = None
    if report.proposed_task is not None:
        task = {
            **report.proposed_task.model_dump(),
            "id": str(uuid4()),
            "goal_id": goal_id,
            "routine_id": routine_id,
            "project_id": project_id,
            "origin": "routine",
            "status": "backlog",
            "session_id": str(uuid4()),
            "transitions": [],
            "evidence": evidence,
            "metadata": {"finding_id": finding["id"]},
            "user_id": user_id,
            "created_at": finding["created_at"],
        }
        finding["task_id"] = task["id"]
    return finding, task
