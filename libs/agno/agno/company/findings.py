"""Verify Finding evidence against the Routine run and the current Source documents."""

import time
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from agno.company.intake import _current_reads
from agno.db.schemas.findings import FindingReport


def observed_evidence(context, report: FindingReport):
    observed = {
        (doc.get("source_id"), doc.get("link"), doc.get("content_hash")): doc["path"]
        for args, doc in _current_reads(context)
        if args.get("path")
        and doc.get("path") == args["path"]
        and doc.get("run_id") == context.run_id
        and doc.get("content")
    }
    groups: Dict[str, Dict[str, dict]] = {}
    for item in report.evidence:
        path = observed.get((item.source_id, item.link, item.content_hash))
        if path is None:
            raise ValueError("Every Finding link and hash must come from a document read in this run")
        groups.setdefault(item.source_id, {})[item.link] = {**item.model_dump(), "run_id": context.run_id, "path": path}
    return groups


def verify_documents(expected, documents):
    actual = {doc["link"]: doc["content_hash"] for doc in documents}
    if actual != {link: item["content_hash"] for link, item in expected.items()}:
        raise ValueError("Finding evidence changed; read the Source again before reporting")


def records(
    report: FindingReport,
    goal_id: str,
    routine_id: str,
    run_id: str,
    evidence: List[dict],
    project_id: Optional[str],
    user_id: Optional[str],
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    finding = {
        **report.model_dump(exclude={"evidence", "proposed_task"}),
        "id": str(uuid4()),
        "goal_id": goal_id,
        "routine_id": routine_id,
        "run_id": run_id,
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
