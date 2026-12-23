"""Private, task-local interception of admitted Function calls during evaluation."""

from __future__ import annotations

import asyncio
import inspect
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Mapping, NoReturn, Sequence, get_type_hints

from pydantic import validate_call

if TYPE_CHECKING:
    from agno.tools.function import Function, FunctionCall


def _is_team_tool(function: Function) -> bool:
    # The framework's own delegation and task tools route to members; mocks apply to the members' tools.
    if function.entrypoint is None:
        return False
    module = getattr(inspect.unwrap(function.entrypoint), "__module__", "")
    return module == "agno.team._task_tools" or (
        module == "agno.team._default_tools"
        and function.name in ("delegate_task_to_member", "delegate_task_to_members")
    )


@dataclass
class ToolMocks:
    responses: Mapping[str, Any]
    allow_unmocked: bool
    calls: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def reject(self, message: str) -> NoReturn:
        self.errors.append(message)
        raise ValueError(message)

    def check(self, function: Function) -> None:
        if not self.allow_unmocked and function.name not in self.responses and not _is_team_tool(function):
            self.reject(f"Unexpected unmocked tool: {function.name}")
        if function.requires_confirmation or function.requires_user_input or function.external_execution:
            self.reject(f"Cannot defer or resume {function.name} in a mocked evaluation")

    def bind(self, call: FunctionCall, *, async_mode: bool) -> Function:
        from agno.tools.function import _async_callable

        function = call.function
        self.check(function)
        if function.name not in self.responses:
            return function
        original = function.entrypoint
        if original is None or getattr(original, "_agno_authorization_sensitive", False):
            return self.reject(f"Cannot safely mock protected tool: {function.name}")
        response = self.responses[function.name]
        # Validate a no-op against the original signature. Never call the original,
        # even when a mock is invalid or middleware invokes next_func repeatedly.
        signature = inspect.signature(original)
        try:
            hints = get_type_hints(inspect.unwrap(original), include_extras=True)
        except (NameError, TypeError):
            # Hints imported only for type checking cannot be resolved at runtime.
            hints = {name: Any for name in signature.parameters}

        def capture(**kwargs: Any) -> dict[str, Any]:
            return kwargs

        capture.__signature__ = signature.replace(return_annotation=inspect.Signature.empty)  # type: ignore[attr-defined]
        capture.__annotations__ = {k: v for k, v in hints.items() if k in signature.parameters}
        validated = validate_call(config={"arbitrary_types_allowed": True})(capture)

        def invoke(**kwargs: Any) -> Any:
            arguments = validated(**kwargs)
            self.calls.append(function.name)
            if not callable(response):
                return deepcopy(response)
            return response(**{k: arguments[k] for k in call.arguments or {} if k in arguments})

        async def ainvoke(**kwargs: Any) -> Any:
            value = invoke(**kwargs)
            return await value if inspect.isawaitable(value) else value

        def sync(**kwargs: Any) -> Any:
            value = invoke(**kwargs)
            if inspect.iscoroutine(value):
                return asyncio.run(value)
            return value

        # Dispatch awaits only async entrypoints: keep the tool's mode unless the mock or a hook needs the loop.
        awaited = async_mode and any(
            _async_callable(fn) is not None for fn in (original, response, *(function.tool_hooks or []))
        )
        entrypoint: Callable[..., Any] = ainvoke if awaited else sync
        entrypoint.__signature__ = signature  # type: ignore[attr-defined]
        entrypoint.__annotations__ = hints
        local = function.model_copy()
        local.entrypoint = entrypoint
        local.cache_results = False
        return local


active_mocks: ContextVar[ToolMocks | None] = ContextVar("agno_eval_tool_mocks", default=None)


def check_tools(tools: Sequence[Function | dict]) -> None:
    mocks = active_mocks.get()
    # Provider-hosted tools run on the provider and never reach FunctionCall.
    if mocks is not None and any(isinstance(tool, dict) for tool in tools):
        mocks.reject("Provider-hosted tools cannot be intercepted in mocked evaluations")


@dataclass
class SearchOutage:
    target: object = None
    active: bool = True


active_outage: ContextVar[SearchOutage | None] = ContextVar("agno_eval_search_outage", default=None)


def check_search(knowledge: object) -> None:
    outage = active_outage.get()
    if outage is not None and outage.active and (outage.target is None or outage.target is knowledge):
        from agno.knowledge.page import SearchUnavailable

        # Never share exception tracebacks across calls or concurrent evaluations.
        raise SearchUnavailable()
