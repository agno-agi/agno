"""Validate a code-defined agent against the same registry that will serve its Studio copy."""

from __future__ import annotations

import json
from dataclasses import fields
from typing import TYPE_CHECKING, Any, Dict

from agno.exceptions import ComponentRehydrationError
from agno.tools.function import Function
from agno.tools.toolkit import Toolkit

if TYPE_CHECKING:
    from agno.agent import Agent
    from agno.db.base import BaseDb
    from agno.registry import Registry


def _check_tools(source: Agent, rebuilt: Agent) -> None:
    """Match live entrypoints as well as names. A registry may have two tools with the same name."""
    if callable(source.tools) or callable(rebuilt.tools):
        raise ValueError("Cannot copy dynamically resolved tools.")
    expected: Dict[str, Any] = {}
    for tool in source.tools or []:
        if isinstance(tool, Toolkit):
            functions = tool.get_functions()
            if not functions or set(tool.get_async_functions()) - set(functions):
                raise ValueError(f"Cannot copy toolkit {tool.name!r} without matching sync functions.")
            for function in functions.values():
                expected.setdefault(function.name, function.entrypoint)
        elif isinstance(tool, Function):
            expected.setdefault(tool.name, tool.entrypoint)
        elif callable(tool) and hasattr(tool, "__name__"):
            expected.setdefault(tool.__name__, tool)
        else:
            raise ValueError("Copy requires named registry tools.")
    actual = {f.name: f.entrypoint for f in rebuilt.tools or [] if isinstance(f, Function)}
    if expected != actual:
        raise ValueError("Register the same tool implementations before copying this agent.")


def studio_agent_config(agent: Agent) -> Dict[str, Any]:
    """Keep model credentials and provider request options out of every Studio draft."""
    from agno.agent.followup import model_identity
    from agno.models.base import Model

    config = agent.to_dict()
    for key in ("model", "reasoning_model", "followup_model", "output_model", "parser_model"):
        model = getattr(agent, key)
        if key in config and isinstance(model, Model):
            config[key] = model_identity(model)
    return config


def copy_config(source: Agent, registry: Registry, db: BaseDb, agent_id: str, name: str) -> Dict[str, Any]:
    from agno.agent import Agent

    if source.dependencies:
        raise ValueError("Cannot copy runtime dependencies. Move them to registered tools first.")
    # Serialization prepares function schemas. Keep the served instance untouched.
    config = studio_agent_config(source.deep_copy())
    for key in ("user_id", "session_id", "session_state", "team_id", "workflow_id", "metadata"):
        config.pop(key, None)
    config.update(id=agent_id, name=name, metadata={"studio": {"source_agent_id": source.id}})
    revision = (source.metadata or {}).get("code_revision")
    if isinstance(revision, str) and revision:
        config["metadata"]["studio"]["source_revision"] = revision
    try:
        config = json.loads(json.dumps(config, allow_nan=False))
        restored = Agent.from_dict(config, registry=registry, strict=True, db=db)
    except ComponentRehydrationError as exc:
        raise ValueError(str(exc)) from exc
    except (TypeError, ValueError) as exc:
        raise ValueError("Cannot save and reload this agent. Check its registered dependencies.") from exc

    # Most Agent fields are plain configuration. Comparing them also catches settings
    # omitted by the serializer, such as executable hooks and callable instructions.
    skip = {"id", "name", "metadata", "tools", "user_id", "session_id", "session_state", "team_id", "workflow_id"}
    changed = []
    for field in fields(Agent):
        key = field.name
        if key.startswith("_") or key in skip:
            continue
        original = getattr(source, key, None)
        saved = getattr(restored, key, None)
        if key in ("filesystem", "enable_agentic_knowledge_filters") and original is None and saved is False:
            continue
        if key == "checkpoint" and original == "runs" and saved is None:
            continue
        if original is not saved and original != saved:
            changed.append(key)
    if changed:
        raise ValueError(f"Cannot faithfully restore agent settings: {', '.join(changed)}. Check registry references.")
    _check_tools(source, restored)
    return config
