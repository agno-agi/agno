"""Validate a code-defined agent against the same registry that will serve its Studio copy."""

from __future__ import annotations

import json
from copy import copy
from dataclasses import fields
from typing import TYPE_CHECKING, Any, Dict, FrozenSet

from agno.exceptions import ComponentRehydrationError
from agno.models.base import _CLIENT_CACHE_FIELDS, Model
from agno.tools.function import RUNTIME_ONLY_FIELDS, Function
from agno.tools.toolkit import Toolkit

if TYPE_CHECKING:
    from agno.agent import Agent
    from agno.db.base import BaseDb
    from agno.registry import Registry


def _tool_behavior(agent: Agent, async_mode: bool) -> tuple:
    """Compare the functions a run would receive, without changing the served agent's instructions."""
    from agno.agent._init import chat_model
    from agno.agent._tools import parse_tools

    if callable(agent.tools):
        raise ValueError("Cannot copy dynamically resolved tools.")
    if not agent.tools:
        return ()
    probe = copy(agent)
    functions = parse_tools(probe, list(agent.tools), chat_model(probe), async_mode=async_mode)
    behavior = []
    for function in functions:
        if not isinstance(function, Function):
            raise ValueError("Copy requires named registry tools.")
        behavior.append(
            (
                function.name,
                function.entrypoint,
                bool(function.requires_confirmation),
                bool(function.external_execution),
                function.approval_type,
                *(getattr(function, key) for key in RUNTIME_ONLY_FIELDS),
            )
        )
    return behavior, probe._tool_instructions


def _check_tools(source: Agent, rebuilt: Agent) -> None:
    if not callable(source.tools):
        for tool in source.tools or []:
            if isinstance(tool, Toolkit) and not tool.get_functions():
                raise ValueError(f"Cannot copy toolkit {tool.name!r} without matching sync functions.")
    for async_mode in (False, True):
        if _tool_behavior(source, async_mode) != _tool_behavior(rebuilt, async_mode):
            mode = "async" if async_mode else "sync"
            raise ValueError(
                f"The registered {mode} tools differ from the agent's implementations or settings. "
                "For toolkits, pass the same toolkit instance to Registry(tools=[...]) and every agent that uses it."
            )


def _same_model_settings(source: Model, restored: Model) -> bool:
    """Compare configured values without constructing clients or resolving credentials."""
    if type(source) is not type(restored):
        return False
    defaults: FrozenSet[str] = getattr(source, "_unset_client_fields", frozenset()) & getattr(
        restored, "_unset_client_fields", frozenset()
    )
    for field in fields(source):
        key = field.name
        left, right = getattr(source, key), getattr(restored, key)
        if not field.compare or left is right:
            continue
        if key in _CLIENT_CACHE_FIELDS:
            # Only a shared injected client is known to use the same endpoint and transport.
            if key not in defaults:
                return False
            continue
        if key in defaults and (left is None or right is None):
            initialized = restored if left is None else source
            if any(getattr(initialized, field_name, None) is not None for field_name in _CLIENT_CACHE_FIELDS):
                continue
        if left != right:
            return False
    return True


def studio_agent_config(agent: Agent) -> Dict[str, Any]:
    """Store only model identities in Studio agent drafts."""
    from agno.agent.followup import model_identity

    config = agent.to_dict()
    for key in ("model", "reasoning_model", "followup_model", "output_model", "parser_model"):
        model = getattr(agent, key)
        if key in config and isinstance(model, Model):
            config[key] = model_identity(model)
    return config


def copy_config(source: Agent, registry: Registry, db: BaseDb, agent_id: str, name: str) -> Dict[str, Any]:
    from agno.agent import Agent
    from agno.agent.followup import FollowupConfig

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
        if original is saved:
            continue
        if isinstance(original, FollowupConfig) and isinstance(saved, FollowupConfig):
            if original.to_dict() != saved.to_dict():
                changed.append(key)
                continue
            original, saved = original.model, saved.model
            key = "followups.model"
        if isinstance(original, Model) and isinstance(saved, Model):
            if not _same_model_settings(original, saved):
                raise ValueError(
                    f"The {key} id {original.id!r} resolves to a model with different settings. "
                    "Use the same model configuration for this id across agents."
                )
            continue
        if key in ("filesystem", "enable_agentic_knowledge_filters") and original is None and saved is False:
            continue
        if key == "checkpoint" and original == "runs" and saved is None:
            continue
        if original != saved:
            changed.append(key)
    if changed:
        raise ValueError(f"Cannot faithfully restore agent settings: {', '.join(changed)}. Check registry references.")
    _check_tools(source, restored)
    return config
