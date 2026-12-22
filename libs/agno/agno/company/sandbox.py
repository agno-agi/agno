"""Derived executor capabilities."""

from typing import Any, Dict


def _is_sandboxed(component: Any) -> bool:
    from agno.agents.base import BaseExternalAgent

    return isinstance(component, BaseExternalAgent) and component.sandbox is not None


def _task_response(task: Dict[str, Any], registry: Any) -> Dict[str, Any]:
    from agno.registry._reserved import RESERVED_MANAGER_IDS

    kind = task.get("executor_type")
    component = (
        getattr(registry, "get_" + kind)(task.get("executor_id"))
        if registry is not None
        and kind in {"agent", "team", "workflow"}
        and task.get("executor_id")
        and task["executor_id"] not in RESERVED_MANAGER_IDS
        else None
    )
    return {**task, "sandboxed": _is_sandboxed(component)}
