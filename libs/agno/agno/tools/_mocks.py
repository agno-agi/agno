"""Private, task-local interception of admitted Function calls during evaluation."""

from __future__ import annotations

import asyncio
import inspect
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Mapping, get_type_hints

from pydantic import validate_call

if TYPE_CHECKING:
    from agno.tools.function import Function, FunctionCall


@dataclass
class ToolMocks:
    responses: Mapping[str, Any]
    allow_unmocked: bool
    calls: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def reject(self, message: str) -> None:
        self.errors.append(message)
        raise ValueError(message)

    def check(self, function: Function) -> None:
        if not self.allow_unmocked and function.name not in self.responses:
            self.reject(f"Unexpected unmocked tool: {function.name}")
        if function.requires_confirmation or function.requires_user_input or function.external_execution:
            self.reject(f"Cannot defer or resume {function.name} in a mocked evaluation")

    def bind(self, call: FunctionCall, *, asynchronous: bool) -> Function:
        function = call.function
        self.check(function)
        if function.name not in self.responses:
            return function
        original = function.entrypoint
        if original is None or getattr(original, "_agno_authorization_sensitive", False):
            self.reject(f"Cannot safely mock protected tool: {function.name}")
        assert original is not None
        response = self.responses[function.name]
        # Validate a no-op against the original signature. Never call the original,
        # even when a mock is invalid or middleware invokes next_func repeatedly.
        signature = inspect.signature(original)
        hints = get_type_hints(inspect.unwrap(original), include_extras=True)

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

        entrypoint: Callable[..., Any] = ainvoke if asynchronous else sync
        entrypoint.__signature__ = signature  # type: ignore[attr-defined]
        entrypoint.__annotations__ = hints
        local = function.model_copy()
        local.entrypoint = entrypoint
        local.cache_results = False
        return local


active_mocks: ContextVar[ToolMocks | None] = ContextVar("agno_eval_tool_mocks", default=None)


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
