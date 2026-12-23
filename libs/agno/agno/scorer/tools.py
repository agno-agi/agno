"""ToolCallScorer: deterministic tool-call checking against executions."""

import hashlib
import inspect
import json
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence, Type, Union

from agno.models.response import ToolExecution
from agno.run.team import TeamRunOutput
from agno.scorer.base import AnyRunOutput, FingerprintError, Score
from agno.tools.function import ToolResult, _declared_output_keys, _public_json, _tool_output_schema


def _members_carry_tools(response: Any) -> bool:
    """True when any member -- at any nesting depth -- carries tool executions.

    A member can itself be a TeamRunOutput whose leader ran no tools while its own
    members did; the limitation note must fire for that shape too.
    """
    for member in getattr(response, "member_responses", None) or []:
        if getattr(member, "tools", None):
            return True
        if _members_carry_tools(member):
            return True
    return False


ResultPredicate = Callable[[ToolExecution], Union[bool, Awaitable[bool]]]


class ToolCallScorer:
    """Check tool calls against `RunOutput.tools` -- the executions, not the requests.

    Request-side matching counts a call that was refused, errored, or given junk
    arguments, which makes it satisfiable without the tool ever doing work. An
    expectation here is satisfied only by an execution whose `tool_call_error` is not
    true (`None` counts as clean: rehydrated runs carry `None` for success).

    Matching semantics: order-insensitive; an expectation is satisfied by at least one
    clean execution of that name; duplicate expected names are satisfied by a single
    call (set semantics). Argument specs match by subset -- every expected key present
    with an equal value in `ToolExecution.tool_args`, extra actual keys allowed, no
    type coercion. `value` is the fraction of checks satisfied (name expectations plus
    argument specs, equally weighted); `passed` requires every check satisfied and,
    under `allow_additional=False`, no additional clean calls.

    The per-task `expected` argument of `score`/`ascore` is not consulted: tool
    expectations live on the constructor as `expected_tools`. A task suite whose
    per-task expectations are answers can still use this scorer; they simply don't
    reach it.

    `validate_results` checks every call of an optional tool. Names use the
    live FunctionCall validation. For recorded JSON supply a mapping from tool
    names to trusted output types. Use `expected_tools` to require a call.

    For a `TeamRunOutput` only the top-level `tools` -- the leader's executions -- are
    inspected. Member tool matching is out of scope for 2.8.0; when member responses
    carry tools the `Score.reason` names the limitation.

    Name-only matching remains satisfiable by a successful call with junk arguments.
    For a strict check, set `arguments`.
    """

    def __init__(
        self,
        expected_tools: Sequence[str] = (),
        *,
        arguments: Optional[Dict[str, Union[Dict[str, Any], List[Dict[str, Any]]]]] = None,
        allow_additional: bool = True,
        result_predicate: Optional[ResultPredicate] = None,
        fail_on_error: Sequence[str] = (),
        forbidden_tools: Sequence[str] = (),
        result_predicates: Optional[Dict[str, ResultPredicate]] = None,
        validate_results: Union[Sequence[str], Mapping[str, Type[Any]]] = (),
        name: Optional[str] = None,
    ) -> None:
        self.name = name
        if isinstance(expected_tools, str):
            raise TypeError(f"expected_tools must be a sequence of tool names, not the bare string {expected_tools!r}")
        # Dedupe preserving declaration order: duplicate expected names are one check.
        self.expected_tools = list(dict.fromkeys(expected_tools))
        if isinstance(fail_on_error, str) or isinstance(forbidden_tools, str):
            raise TypeError("provide a sequence of tool names")
        self.fail_on_error = tuple(dict.fromkeys(fail_on_error))
        self.forbidden_tools = tuple(dict.fromkeys(forbidden_tools))
        self.result_predicates = dict(result_predicates or {})
        if isinstance(validate_results, str):
            raise TypeError("validate_results expects tool names or a mapping to output types")
        self.validate_results = tuple(dict.fromkeys(validate_results))
        self._schemas = dict(validate_results) if isinstance(validate_results, Mapping) else {}
        for schema in self._schemas.values():
            _tool_output_schema(schema)
        self.arguments = arguments
        self.result_predicate = result_predicate
        self.allow_additional = allow_additional
        # A scorer with zero checks would vacuously green every run. Count the checks
        # exactly as score() will: an arguments entry whose spec list is empty
        # contributes none, so it is rejected too.
        n_spec_checks = 0
        for tool_name, raw_specs in (arguments or {}).items():
            specs = raw_specs if isinstance(raw_specs, list) else [raw_specs]
            if not specs:
                raise ValueError(f"argument specs for {tool_name!r} are empty; an empty list checks nothing")
            n_spec_checks += len(specs)
        if not (
            self.expected_tools
            or n_spec_checks
            or self.fail_on_error
            or self.forbidden_tools
            or self.result_predicates
            or self.validate_results
        ):
            raise ValueError("ToolCallScorer needs expected_tools, arguments, or an optional or forbidden tool check")

    @staticmethod
    def _clean(run: AnyRunOutput) -> List[ToolExecution]:
        # A clean execution actually ran. Exclude rejected/errored calls
        # (tool_call_error) and still-paused calls that never executed (is_paused, true
        # only while awaiting confirmation/input/external-execution; cleared on resume).
        # A refused call never enters run.tools at all.
        return [t for t in run.tools or [] if not t.tool_call_error and not t.is_paused]

    def _predicates(self, tool: ToolExecution) -> List[ResultPredicate]:
        checks = [self.result_predicate] if self.result_predicate is not None else []
        if tool.tool_name and tool.tool_name in self.result_predicates:
            checks.append(self.result_predicates[tool.tool_name])
        return checks

    def score(self, run: AnyRunOutput, expected: Any = None) -> Score:
        clean = self._clean(run)
        rejected = []
        for tool in clean:
            for predicate in self._predicates(tool):
                accepted = predicate(tool)
                if inspect.isawaitable(accepted):
                    if inspect.iscoroutine(accepted):
                        accepted.close()
                    raise TypeError("Use ascore() with an async result_predicate")
                if not accepted:
                    rejected.append(tool.tool_name)
        return self._score(run, clean, rejected)

    def _validation_error(self, call: ToolExecution, name: str) -> Optional[str]:
        value: Any = call.result
        if call.tool_call_error or call.is_paused or call.confirmed is False:
            return "execution failed, was rejected or is paused"
        if isinstance(value, ToolResult):
            if value.is_error:
                return "tool returned an error"
            value = value.structured_content if value.structured_content is not None else value.content
        schema = self._schemas.get(name)
        if schema is None:
            if getattr(call, "_validated_output", None) == (name, call.result):
                return None
            return "missing or invalid output_schema result, supply the output type for recorded JSON"
        try:
            payload = _public_json(json.loads(value) if isinstance(value, str) else value)
            contract, find_problems = _tool_output_schema(schema)
            if isinstance(payload, dict) and _declared_output_keys(payload, contract) and not find_problems(payload):
                return None
        except json.JSONDecodeError:
            return "malformed JSON"
        except (ValueError, TypeError, RecursionError):
            pass
        return "result does not match output_schema"

    def _score(self, run: AnyRunOutput, clean: List[ToolExecution], rejected: List[Optional[str]]) -> Score:
        clean_names = {t.tool_name for t in clean if t.tool_name}

        notes: List[str] = []
        n_checks = 0
        n_satisfied = 0

        for name in self.fail_on_error:
            n_checks += 1
            if any(
                t.tool_name == name and (t.tool_call_error or t.is_paused or t.confirmed is False)
                for t in run.tools or []
            ):
                notes.append(f"tool {name!r} failed, was rejected or is paused")
            else:
                n_satisfied += 1

        for name in self.validate_results:
            n_checks += 1
            for index, call in enumerate(run.tools or [], 1):
                if call.tool_name == name:
                    error = self._validation_error(call, name)
                    if error:
                        notes.append(f"tool {name!r} (call {index}): {error}")
                        break
            else:
                n_satisfied += 1

        for name in self.forbidden_tools:
            n_checks += 1
            if any(t.tool_name == name for t in run.tools or []):
                notes.append(f"forbidden tool {name!r} was called")
            else:
                n_satisfied += 1

        for name in self.result_predicates:
            n_checks += 1
            if name not in rejected:
                n_satisfied += 1

        for name in self.expected_tools:
            n_checks += 1
            if name in clean_names:
                n_satisfied += 1
            else:
                notes.append(f"expected tool {name!r} has no clean execution")

        if self.arguments:
            for tool_name, raw_specs in self.arguments.items():
                specs = raw_specs if isinstance(raw_specs, list) else [raw_specs]
                candidates = [dict(t.tool_args or {}) for t in clean if t.tool_name == tool_name]
                for spec in specs:
                    n_checks += 1
                    if any(
                        all(key in args and args[key] == value for key, value in spec.items()) for args in candidates
                    ):
                        n_satisfied += 1
                    else:
                        notes.append(f"no clean {tool_name!r} execution matches arguments {spec!r}")

        # A call the scorer itself expects -- by name or through an argument spec --
        # is never "additional": an arguments-only strict scorer must be satisfiable.
        allowed_names = (
            set(self.expected_tools)
            | set(self.arguments or {})
            | set(self.fail_on_error)
            | set(self.result_predicates)
            | set(self.validate_results)
        )
        additional = [name for name in sorted(clean_names) if name not in allowed_names]
        all_satisfied = n_satisfied == n_checks
        passed = all_satisfied and not rejected
        if rejected:
            notes.append(f"tool results rejected: {rejected}")
        if not self.allow_additional and additional:
            passed = False
            notes.append(f"additional tool calls not allowed: {additional}")

        if not run.tools:
            notes.insert(0, "run has no tool executions")
        if isinstance(run, TeamRunOutput) and _members_carry_tools(run):
            notes.append("member tool executions were not inspected (member matching is out of scope for 2.8.0)")

        # The constructor guarantees at least one check.
        value = n_satisfied / n_checks
        return Score(value=value, passed=passed, reason="; ".join(notes) if notes else None)

    async def ascore(self, run: AnyRunOutput, expected: Any = None) -> Score:
        if self.result_predicate is None and not self.result_predicates:
            return self.score(run, expected)
        clean = self._clean(run)
        rejected = []
        for tool in clean:
            for predicate in self._predicates(tool):
                accepted = predicate(tool)
                if inspect.isawaitable(accepted):
                    accepted = await accepted
                if not accepted:
                    rejected.append(tool.tool_name)
        return self._score(run, clean, rejected)

    def digest(self) -> str:
        """sha256 hex over the scorer's expectations, for `env_fingerprint`."""
        if self.result_predicate is not None or self.result_predicates:
            raise FingerprintError("tool result predicates require an explicit fingerprint")
        payload: Dict[str, Any] = {
            "expected_tools": sorted(self.expected_tools),
            "arguments": self.arguments,
            "allow_additional": self.allow_additional,
        }
        if self.validate_results:
            payload["validate_results"] = {
                name: _tool_output_schema(self._schemas[name])[0] if name in self._schemas else None
                for name in self.validate_results
            }
        if self.fail_on_error:
            payload["fail_on_error"] = sorted(self.fail_on_error)
        if self.forbidden_tools:
            payload["forbidden_tools"] = sorted(self.forbidden_tools)
        try:
            canonical = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise FingerprintError(f"ToolCallScorer expectations are not JSON-serializable: {exc}") from exc
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
