from enum import Enum
from typing import Any, Dict, Optional

from pydantic import BaseModel

from agno.run.status_persist import RunPersistOutcome


class EvalType(str, Enum):
    ACCURACY = "accuracy"
    AGENT_AS_JUDGE = "agent_as_judge"
    PERFORMANCE = "performance"
    RELIABILITY = "reliability"
    SUITE = "suite"


class EvalFilterType(str, Enum):
    AGENT = "agent"
    TEAM = "team"
    WORKFLOW = "workflow"


class EvalRunStatus(str, Enum):
    PASS = "PASS"
    SAMPLE = "SAMPLE"
    FAIL = "FAIL"
    RUNNING = "RUNNING"
    ERROR = "ERROR"
    CANCELLED = "CANCELLED"


class EvalRunRecord(BaseModel):
    """Evaluation run results stored in the database"""

    agent_id: Optional[str] = None
    model_id: Optional[str] = None
    model_provider: Optional[str] = None
    team_id: Optional[str] = None
    workflow_id: Optional[str] = None
    name: Optional[str] = None
    evaluated_component_name: Optional[str] = None

    run_id: str
    eval_type: EvalType
    eval_data: Dict[str, Any]
    eval_input: Optional[Dict[str, Any]] = None


def _eval_write_conflict(saved: Dict[str, Any], incoming: Dict[str, Any], attempt: int) -> Optional[RunPersistOutcome]:
    """Check a suite snapshot against the current row, under the row lock when available."""
    generation = saved.get("queue_attempt") or 0
    if generation > attempt:
        return RunPersistOutcome.STALE_ATTEMPT
    status = (saved.get("summary") or {}).get("status")
    if status == "ERROR" and attempt > generation and incoming.get("summary", {}).get("status") == "RUNNING":
        return None  # An operator requeued this failure.
    if status in ("PASS", "FAIL", "SAMPLE", "CANCELLED", "ERROR"):
        return RunPersistOutcome.TERMINAL_REFUSED
    # Another checkpoint can land between reading a claim and stamping its generation.
    if len(incoming.get("cases", [])) < len(saved.get("cases", [])):
        return RunPersistOutcome.STALE_ATTEMPT
    return None
