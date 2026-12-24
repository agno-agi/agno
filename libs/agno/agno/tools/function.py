import collections.abc
import sys
import types
import weakref
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date
from datetime import time as datetime_time
from enum import Enum
from functools import cached_property, lru_cache, partial, wraps
from importlib.metadata import version
from inspect import Signature
from math import isfinite
from threading import RLock
from typing import (
    Annotated,
    Any,
    Awaitable,
    Callable,
    Dict,
    Iterator,
    List,
    Literal,
    Mapping,
    Optional,
    Sequence,
    Set,
    Tuple,
    Type,
    TypeVar,
    Union,
    get_args,
    get_origin,
    get_type_hints,
)

from docstring_parser import parse
from packaging.version import Version
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    field_validator,
    model_serializer,
    model_validator,
    validate_call,
)
from pydantic.fields import FieldInfo
from typing_extensions import is_typeddict

from agno.exceptions import AgentRunException, AgnoError, RunCancelledException
from agno.media import Audio, File, Image, Video
from agno.run import RunContext
from agno.tools._mocks import active_mocks
from agno.tools.annotations import validate_tool_annotations
from agno.utils.json_schema import is_origin_union_type
from agno.utils.log import log_debug, log_exception, log_warning
from agno.utils.schema import (
    AGNO_INJECTED_PARAMS,
    FRAMEWORK_INJECTED_PARAMS,
    IDENTITY_INJECTED_PARAMS,
    MEDIA_INJECTED_PARAMS,
    annotation_binds,
    annotation_reaches,
    is_bare_media_typed,
    is_framework_typed,
    is_schema_excluded,
    is_union,
    tool_return_hint,
    unwrap_annotation,
)

T = TypeVar("T")

# What a cache entry holds. Bump this whenever the meaning of a stored value
# changes: entries written under any other version are discarded unread, which
# costs one re-execution and keeps a stale reading from reaching a model.
# Version 2 stores the entrypoint's own return, where version 1 stored whatever
# the tool_hook chain made of it.
CACHE_FORMAT = 2


class _StaleCacheEntry(Exception):
    """A cache entry that no longer matches what the code returns."""


def _make_private_dir(directory: Any) -> None:
    """Create the cache directory, and refuse one somebody else can write.

    The default location is a shared temporary directory under a predictable
    name, so a directory already there may not be ours. Raising leaves the tool
    call itself alone: the caller treats an unusable cache directory as a
    reason to stop caching, not a reason to fail."""
    import os
    import stat

    missing = []
    probe = directory
    while not probe.exists():
        missing.append(probe)
        if probe.parent == probe:
            break
        probe = probe.parent
    for level in reversed(missing):
        try:
            level.mkdir(mode=0o700)
        except FileExistsError:
            pass

    if not hasattr(os, "geteuid"):
        # Ownership and permission bits mean nothing here: every directory
        # reports the same mode, so there is nothing to read them for.
        return

    owner = os.geteuid()
    for level in (directory, directory.parent, directory.parent.parent):
        info = level.stat()
        if info.st_uid != owner:
            raise PermissionError(f"Refusing a cache directory owned by another user: {level}")
        if info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            # These three levels are ours to keep, and an earlier release made
            # them with whatever the umask allowed. Close them rather than
            # refuse them, so upgrading does not cost a caller its caching.
            level.chmod(info.st_mode & ~(stat.S_IWGRP | stat.S_IWOTH))


def _has_injected_media(entrypoint_args: Dict[str, Any]) -> bool:
    """True when the call carries attached media.

    Media is the input the tool computes over, and it contributes nothing to
    the cache key, so two calls over different documents look identical to it.
    Such a call is neither served from the cache nor written to it."""
    return any(entrypoint_args.get(name) for name in MEDIA_INJECTED_PARAMS)


# Stands in for an entrypoint call that left no value the cache can keep: one
# that raised, and one whose return could not be copied. Recording it keeps the
# count of entrypoint calls honest while making the call uncacheable.
_NO_RESULT = object()


def _start_entrypoint_call(raw_results: List[Any]) -> int:
    """Count an entrypoint call that is about to run, and return its slot.

    The slot is claimed before the call, so a call that raises still counts. A
    hook that retried past a failure ran the tool twice, and what the retry
    returned does not stand for the call."""
    raw_results.append(_NO_RESULT)
    return len(raw_results) - 1


def _detached(value: Any) -> Any:
    """A copy of a cached value for one entrypoint call to keep.

    A hook may call the entrypoint more than once, and on a miss each call
    returns its own object. Handing every call the same stored object would let
    one call's edits show up in the next."""
    from copy import deepcopy

    try:
        return deepcopy(value)
    except Exception:
        return value


def _carries_media(value: Any, depth: int = 0) -> bool:
    """Whether a ToolResult holding media sits anywhere inside this value.

    Media never reaches a cache file, so a stored value that holds some did not
    come from here, and one about to be stored would lose it. The walk follows
    types rather than names, so an ordinary dict with an "images" key is not
    mistaken for one."""
    if depth > 32:
        return False
    if isinstance(value, ToolResult):
        if value.images or value.videos or value.audios or value.files:
            return True
    if isinstance(value, BaseModel):
        parts: Any = list(value.__dict__.values()) + list((value.__pydantic_extra__ or {}).values())
    elif isinstance(value, dict):
        parts = list(value.values())
    elif isinstance(value, (list, tuple, set)):
        parts = list(value)
    else:
        return False
    return any(_carries_media(part, depth + 1) for part in parts)


def _shares_a_reference(value: Any, seen: Optional[List[int]] = None, depth: int = 0) -> bool:
    """Whether one object sits in more than one place inside this value.

    JSON keeps no record of that sharing, so a value written with it comes back
    with as many separate objects as it had places."""
    if depth > 32:
        return False
    if isinstance(value, BaseModel):
        parts: Any = list(value.__dict__.values())
    elif isinstance(value, dict):
        parts = list(value.values())
    elif isinstance(value, (list, tuple, set)):
        parts = list(value)
    else:
        return False
    seen = [] if seen is None else seen
    if id(value) in seen:
        return True
    seen.append(id(value))
    return any(_shares_a_reference(part, seen, depth + 1) for part in parts)


def _faithful(original: Any, rebuilt: Any, depth: int = 0) -> bool:
    """Whether a value read back from the cache is the value that was stored.

    Equality alone is too weak: an IntEnum member equals the plain integer it
    was written as, and a hook that reads .name off it would work on the miss
    and fail on the hit. Every node has to come back as its own type."""
    if depth > 32:
        return original == rebuilt
    if type(original) is not type(rebuilt):
        return False
    if isinstance(original, BaseModel):
        return all(
            key in rebuilt.__dict__ and _faithful(value, rebuilt.__dict__[key], depth + 1)
            for key, value in original.__dict__.items()
        )
    if isinstance(original, dict):
        if set(map(type, original)) != set(map(type, rebuilt)) or original.keys() != rebuilt.keys():
            return False
        return all(_faithful(value, rebuilt[key], depth + 1) for key, value in original.items())
    if isinstance(original, (list, tuple)):
        if len(original) != len(rebuilt):
            return False
        return all(_faithful(a, b, depth + 1) for a, b in zip(original, rebuilt))
    return bool(original == rebuilt)


def _record_entrypoint_result(raw_results: List[Any], slot: int, result: Any) -> None:
    """Record what the entrypoint returned, detached from the caller.

    The hooks run after this and may edit the result in place, so the cache
    must keep a copy rather than the object itself."""
    from copy import deepcopy

    try:
        snapshot = deepcopy(result)
    except Exception as e:
        log_debug(f"Result could not be copied for the cache, so this call is not cacheable: {e}")
        return
    if snapshot is result and isinstance(result, (dict, list, set, BaseModel)):
        # A value may answer deepcopy with itself. The hooks run next and may
        # edit it, and those edits would reach what the cache keeps.
        log_debug(f"Result did not detach from a copy, so this call is not cacheable: {type(result).__name__}")
        return
    if _shares_a_reference(result):
        # Two fields backed by one object come back as two on the far side of a
        # JSON round trip, and a hook that edits one would then see a different
        # value from the one the miss gave it.
        log_debug("Result holds the same object in more than one place, so this call is not cacheable")
        return
    raw_results[slot] = snapshot


def _mentions_base_model(hint: Any, seen: Optional[List[Any]] = None) -> bool:
    """True when the annotation is a BaseModel or holds one, at any depth.

    Cached results are only rebuilt into a declared type when the code says it
    returns a model. A tool annotated str or dict keeps handing back exactly
    what the cache file holds, so an annotation the tool does not honour costs
    nothing.

    An alias may name itself (``type JSON = str | list[JSON]``), so the seen
    list stops the walk from following one round and round."""
    hint = unwrap_annotation(hint)
    if isinstance(hint, type):
        try:
            return issubclass(hint, BaseModel)
        except TypeError:
            return False
    seen = [] if seen is None else seen
    if any(hint is s for s in seen):
        return False
    seen.append(hint)
    return any(_mentions_base_model(arg, seen) for arg in get_args(hint))


def _dump_for_cache(model: BaseModel) -> Any:
    """What _save_to_cache writes for this model, as JSON gives it back.

    A round trip turns tuples into lists and dates into strings, so a rebuilt
    value can only be compared with a stored one on the far side of one."""
    import json

    return json.loads(json.dumps(model.model_dump(), default=str))


def _validate_by_field_name(adapter: Any, payload: Any) -> Any:
    """Rebuild a value this cache wrote.

    Entries are written with model_dump(), which emits field names, so a model
    whose fields carry aliases has to be validated by name or it would never be
    readable. Older pydantic releases take no such argument and accept field
    names anyway."""
    try:
        return adapter.validate_python(payload, by_name=True)
    except TypeError:
        return adapter.validate_python(payload)


@lru_cache(maxsize=256)
def _return_type_adapter(hint: Any) -> Any:
    """A validator for a return annotation, or None when one cannot be built."""
    from pydantic import TypeAdapter

    try:
        return TypeAdapter(hint)
    except Exception:
        return None


def _union_names_type(hint: Any, wanted: tuple) -> bool:
    """True when the annotation is a union with a member among the wanted types,
    nested unions and type aliases included. Asks whether the type is mentioned
    at all, unlike _union_is_only.

    Used to decide whether pydantic's validate_call can introspect the
    signature: one Agent/Team member anywhere in a union is enough to break it.
    """
    hint = unwrap_annotation(hint)
    if not is_union(hint):
        return False
    return any(_member_names_type(arg, wanted) for arg in get_args(hint) if arg is not type(None))


def _member_names_type(arg: Any, wanted: tuple) -> bool:
    """Whether one union member names a wanted type. The member is unwrapped first:
    a PEP 695 alias nested inside a union (``type C = RunContext; type M = C | None``)
    is a TypeAliasType, not a type, and would otherwise slip past both checks."""
    arg = unwrap_annotation(arg)
    return (isinstance(arg, type) and issubclass(arg, wanted)) or _union_names_type(arg, wanted)


def _union_is_only(hint: Any, wanted: tuple) -> bool:
    """True when the annotation is a union (Optional[...], X | None) whose every
    non-None member is one of the wanted types, nested unions and type aliases
    included.

    "Only" is the point. A union that also names an ordinary type
    (owner: Union[str, Agent]) keeps a half the model can legitimately fill --
    the model can send a string, never a live Agent -- so it stays in the
    schema. Optional[Agent] has no such half."""
    hint = unwrap_annotation(hint)
    if not is_union(hint):
        return False
    members = [arg for arg in get_args(hint) if arg is not type(None)]
    if not members:
        return False
    return all(_member_is_only(arg, wanted) for arg in members)


def _member_is_only(arg: Any, wanted: tuple) -> bool:
    """Whether one union member is a wanted type, unwrapping a nested PEP 695 alias
    first for the same reason as _member_names_type."""
    arg = unwrap_annotation(arg)
    return (isinstance(arg, type) and issubclass(arg, wanted)) or _union_is_only(arg, wanted)


_hidden_media_warned: Set[Tuple[str, str]] = set()


def _warn_hidden_media(function_name: str, param_name: str) -> None:
    # Schema processing runs on the per-run pipeline, not once at registration;
    # warn once per (function, param) or a long-lived process logs it forever.
    key = (function_name, param_name)
    if key in _hidden_media_warned:
        return
    _hidden_media_warned.add(key)
    log_warning(
        f"Parameter '{param_name}' of function '{function_name}' has a media type but not a "
        "reserved media name: the run's media never lands there, and it is hidden from the "
        "model-facing schema. Rename it to images/videos/audios/files to receive the run's media."
    )


@lru_cache(maxsize=1)
def _get_pydantic_version() -> Version:
    return Version(version("pydantic"))


def get_entrypoint_docstring(entrypoint: Callable) -> str:
    from inspect import getdoc

    if isinstance(entrypoint, partial):
        return str(entrypoint)

    docstring = getdoc(entrypoint)
    if not docstring:
        return ""

    parsed_doc = parse(docstring)

    # Combine short and long descriptions
    lines = []
    if parsed_doc.short_description:
        lines.append(parsed_doc.short_description)
    if parsed_doc.long_description:
        lines.extend(parsed_doc.long_description.split("\n"))

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Introspection caches
# ---------------------------------------------------------------------------
# Every run hands the model a fresh per-run Function for each registered tool,
# and deriving one from a callable -- inspect.signature, get_type_hints,
# docstring parsing, JSON-schema construction, pydantic validate_call -- costs
# two orders of magnitude more than the rest of the run's bookkeeping. The
# derivation is a pure function of the callable and the schema knobs, so it is
# computed once here and each run receives a cheap copy that owns the two
# structures later code writes into (parameters, user_input_schema).
#
# Keys hold the callable by IDENTITY, never by equality: two callables that
# compare equal (bound methods of equal objects, instances with a custom
# __eq__) may still dispatch to different objects, and a wrapped entrypoint
# must call the exact object it was built from. The caches are bounded so
# entries for short-lived callables (per-run closures over run state) are
# evicted rather than accumulated; changing a live callable's introspectable
# surface (its __doc__ or annotations) in place is not picked up -- register a
# new callable object instead.


def _copy_jsonish(value: Any) -> Any:
    # Exact types only: a dict or list SUBCLASS (OrderedDict, a user's mapping
    # type in a hand-authored schema) keeps its class by taking the deepcopy
    # branch, as the previous deep copy preserved it.
    if type(value) is dict:
        return {key: _copy_jsonish(val) for key, val in value.items()}
    if type(value) is list:
        return [_copy_jsonish(val) for val in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    from copy import deepcopy

    return deepcopy(value)


def _copy_schema(parameters: Dict[str, Any]) -> Dict[str, Any]:
    """A deep copy specialized for JSON-schema-shaped data.

    Parameters schemas are dicts, lists and scalars almost without exception;
    walking them directly skips deepcopy's per-object memo bookkeeping. Any
    other value falls back to deepcopy, and a self-referential schema (which
    deepcopy tolerates, though no model provider can serialize one) falls
    back whole.
    """
    try:
        return _copy_jsonish(parameters)
    except RecursionError:
        from copy import deepcopy

        return deepcopy(parameters)


class _CallableIdentity:
    """A cache key that stands for one callable object, by identity."""

    __slots__ = ("obj",)

    def __init__(self, obj: Callable):
        self.obj = obj

    def __hash__(self) -> int:
        return object.__hash__(self.obj)

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, _CallableIdentity) and self.obj is other.obj


_WRAPPED_WALK_CAP = 10


def _captures_state(c: Any, seen: List[Any], depth: int) -> bool:
    """Whether this single object closes over state that is unsafe to cache.

    A decorator wrapper closes over the function it forwards to (and, through
    pydantic's ``validate_call``, over further wrappers): those cells hold
    callables that live as long as the tool itself, so an entry keyed on the
    wrapper pins nothing the run owns. A per-run factory instead captures the
    run's own objects -- output, session, agent, a bound value -- and those
    are what must stay out of the caches.

    Callable cells are not automatically safe: a wrapper can close over an
    inner callable that itself captures a run's objects without publishing a
    ``__wrapped__`` link. Walk those cells recursively. Pydantic's known
    validation wrapper is the exception: its callable cell is an internal
    ``ValidateCallWrapper`` bound method, while ``__wrapped__`` is the actual
    tool whose lifetime we need to classify.

    Cells are read defensively: an empty cell (a recursive closure still being
    built) raises on access and counts as captured state, since it cannot be
    shown to be a plain callable.
    """
    wrapped = getattr(c, "__wrapped__", None)
    validation_wrapper = getattr(c, "_wrapped_for_validation", False)
    for cell in getattr(getattr(c, "__func__", c), "__closure__", None) or ():
        try:
            contents = cell.cell_contents
        except ValueError:
            return True
        if not callable(contents):
            return True
        cell_owner = getattr(contents, "__self__", None)
        is_pydantic_validator = validation_wrapper and getattr(cell_owner, "function", None) is wrapped
        if not is_pydantic_validator and not _cache_stable(contents, seen=seen, depth=depth + 1):
            return True
    return False


def _cache_stable(c: Callable, seen: Optional[List[Any]] = None, depth: int = 0) -> bool:
    """Whether this callable is safe and useful to hold in the module caches.

    A callable capturing non-callable state -- a closure cell anywhere on
    its wrapper/partial chain, or a bound partial argument -- is usually a
    per-run factory product. A module-owned identity cache would pin everything
    the closure captured (run output, session, agent) until eviction, so these
    use a cache attached to their own lifetime when possible. Module functions
    and decorator wrappers over them use the larger module cache. Bound methods
    are not provably long-lived: a callable factory can create an instance or
    class per run and return its method, so their cache belongs to the owner
    rather than retaining it from this module.

    Every link is tested, not just the one the walk ends on. A wrapper that
    closes over per-run state while forwarding ``__wrapped__`` to a
    closure-free base (``@wraps`` over a module function) would otherwise be
    read as stable through its base and pin whatever it captured; the walk
    exists to see PAST wrappers, so it must judge each one it passes.
    Cells holding callables are followed recursively. That preserves ordinary
    decorators while rejecting an unlabelled wrapper whose inner callable is
    itself a state-capturing closure.
    """
    if depth >= _WRAPPED_WALK_CAP:
        return False

    seen = [] if seen is None else seen
    if any(c is item for item in seen):
        # A cycle made entirely of callables adds no new state to inspect.
        return True
    seen.append(c)

    if isinstance(c, partial):
        # Bound arguments are captured state as surely as a cell is, and a
        # per-run partial is the usual way a factory pins a run's objects.
        if c.args or c.keywords:
            return False
        return _cache_stable(c.func, seen=seen, depth=depth + 1)

    owner = getattr(c, "__self__", None)
    if owner is not None and not isinstance(owner, types.ModuleType):
        return False

    function = getattr(c, "__func__", c)
    if not isinstance(function, (types.FunctionType, types.BuiltinFunctionType)):
        # Arbitrary callable instances can carry state in attributes that no
        # closure walk can see.
        return False

    if _captures_state(c, seen=seen, depth=depth):
        return False

    wrapped = getattr(c, "__wrapped__", None)
    if wrapped is not None:
        return _cache_stable(wrapped, seen=seen, depth=depth + 1)
    return True


@dataclass(frozen=True)
class _EntrypointSchema:
    """What ``process_entrypoint`` derives from an entrypoint by introspection.

    Pure with respect to (entrypoint, strict, requires_user_input,
    user_input_fields): one derivation serves every run. Values that later
    code writes into (the parameters schema, ``UserInputField`` objects) are
    copied at application time, never handed out by reference.
    """

    # Final derived schema, required list included. On a failed derivation
    # this is the default empty schema, which is what the pre-cache code
    # assigned after its except block.
    parameters: Dict[str, Any]
    # Names kept out of the model-facing schema, user_input_fields included.
    excluded_params: frozenset
    # Signature names without a default, in order, minus self and excluded
    # names. The required-list rebuild for a user-authored schema filters
    # these against that schema's own properties at application time.
    user_required_candidates: Tuple[str, ...]
    # (name, description, field_type) per user-input field. Fresh
    # UserInputField objects are built from these on every application
    # because the model layer writes the user's answers into them in place.
    # None when the derivation failed before reaching the build, so a partial
    # failure leaves the same fields untouched as an uncached run did.
    user_input_schema: Optional[Tuple[Tuple[str, Optional[str], Any], ...]]
    # Whether the derivation got past the schema build; the user-authored
    # parameters rebuild and the description only apply when it did.
    user_params_reached: bool
    description: Optional[str]
    description_computed: bool
    # Bare-media-typed parameter names, re-warned per Function name.
    hidden_media_params: Tuple[str, ...]
    error: Optional[str]


def _derive_entrypoint_schema(
    entrypoint: Callable,
    strict: bool,
    requires_user_input: bool,
    user_input_fields: Optional[Tuple[str, ...]],
) -> _EntrypointSchema:
    from inspect import getdoc, signature

    from agno.utils.json_schema import get_json_schema

    parameters: Dict[str, Any] = {"type": "object", "properties": {}, "required": []}
    excluded_params: List[str] = []
    user_required_candidates: Tuple[str, ...] = ()
    user_input_schema: Optional[Tuple[Tuple[str, Optional[str], Any], ...]] = None
    user_params_reached = False
    description: Optional[str] = None
    description_computed = False
    hidden_media_params: List[str] = []
    error: Optional[str] = None

    try:
        sig = signature(entrypoint)
        type_hints = get_type_hints(entrypoint)

        # If function has an the agent argument, remove the agent parameter from the type hints
        if "agent" in sig.parameters and "agent" in type_hints:
            del type_hints["agent"]
        if "team" in sig.parameters and "team" in type_hints:
            del type_hints["team"]
        if "run_context" in sig.parameters and "run_context" in type_hints:
            del type_hints["run_context"]
        if "images" in sig.parameters and "images" in type_hints:
            del type_hints["images"]
        if "videos" in sig.parameters and "videos" in type_hints:
            del type_hints["videos"]
        if "audios" in sig.parameters and "audios" in type_hints:
            del type_hints["audios"]
        if "files" in sig.parameters and "files" in type_hints:
            del type_hints["files"]

        # Filter out return type and only process parameters
        excluded_params = ["return", "self", *FRAMEWORK_INJECTED_PARAMS]
        excluded_params.extend(name for name in sig.parameters if name in AGNO_INJECTED_PARAMS)
        # Names in _agno_hidden_params stay out of the schema; a caller can still pass them.
        excluded_params.extend(getattr(entrypoint, "_agno_hidden_params", ()))

        # Also exclude parameters whose types are framework-injected,
        # even if the parameter name differs (e.g. my_agent: Agent). See issue #6344.
        try:
            for param_name, hint in list(type_hints.items()):
                # get_type_hints includes the return annotation under
                # "return"; it is not an injectable parameter.
                if param_name == "return":
                    continue
                if is_schema_excluded(hint):
                    del type_hints[param_name]
                    excluded_params.append(param_name)
                    if is_bare_media_typed(hint):
                        hidden_media_params.append(param_name)
        except Exception:
            pass

        # Snapshot excluded_params before user_input_fields are added,
        # so we can use it to filter user_input_schema later.
        if requires_user_input:
            _excluded_framework_params = list(excluded_params)

        if requires_user_input and user_input_fields:
            excluded_params.extend(user_input_fields)

        # Preserve Annotated metadata for schemas after filtering injected types.
        schema_type_hints = get_type_hints(entrypoint, include_extras=True)
        param_type_hints = {name: schema_type_hints.get(name) for name in sig.parameters if name not in excluded_params}

        # Parse docstring for parameters
        param_descriptions: Dict[str, Any] = {}
        param_descriptions_clean: Dict[str, str] = {}
        if docstring := getdoc(entrypoint):
            parsed_doc = parse(docstring)
            param_docs = parsed_doc.params

            if param_docs is not None:
                for param in param_docs:
                    param_name = param.arg_name
                    param_type = param.type_name

                    if param_type:
                        param_descriptions[param_name] = f"({param_type}) {param.description or ''}"
                    else:
                        param_descriptions[param_name] = param.description or ""
                    param_descriptions_clean[param_name] = param.description or ""

        # If the function requires user input, capture all parameters except
        # framework-injected ones (using the snapshot taken before
        # user_input_fields were added, since those stay in the schema).
        if requires_user_input:
            user_input_schema = tuple(
                (name, param_descriptions_clean.get(name), type_hints.get(name, str))
                for name in sig.parameters
                if name not in _excluded_framework_params
            )

        # Get JSON schema for parameters only
        parameters = get_json_schema(type_hints=param_type_hints, param_descriptions=param_descriptions, strict=strict)

        # If strict=True mark all fields as required
        # See: https://platform.openai.com/docs/guides/structured-outputs/supported-schemas#all-fields-must-be-required
        if strict:
            parameters["required"] = [name for name in parameters["properties"] if name not in excluded_params]
        else:
            # Mark a field as required if it has no default value
            parameters["required"] = [
                name
                for name, param in sig.parameters.items()
                if param.default == param.empty and name != "self" and name not in excluded_params
            ]

        # A param whose type has no JSON schema (e.g. `fc: FunctionCall`) is skipped by
        # get_json_schema, so requiring it would describe a property that does not exist.
        parameters["required"] = [name for name in parameters["required"] if name in parameters["properties"]]

        user_params_reached = True
        if not strict:
            # Only the non-strict user-schema rebuild reads these, and the
            # strict path never compared defaults before -- a default whose
            # __eq__ misbehaves (a numpy array) must not fail a strict
            # derivation that used to succeed.
            user_required_candidates = tuple(
                name
                for name, param in sig.parameters.items()
                if param.default == param.empty and name != "self" and name not in excluded_params
            )

        description = get_entrypoint_docstring(entrypoint)
        description_computed = True
    except Exception as e:
        error = str(e)

    return _EntrypointSchema(
        parameters=parameters,
        excluded_params=frozenset(excluded_params),
        user_required_candidates=user_required_candidates,
        user_input_schema=user_input_schema,
        user_params_reached=user_params_reached,
        description=description,
        description_computed=description_computed,
        hidden_media_params=tuple(hidden_media_params),
        error=error,
    )


# Sized for multi-agent servers: per-tool demand is one entry per cache, and
# an LRU over a cyclically-revisited working set larger than the cache decays
# to zero hits, so the bound sits far above any realistic count of distinct
# long-lived tools. Entries only hold stable callables (see _cache_stable),
# whose object graphs are alive in the registering agent anyway.
_INTROSPECTION_CACHE_SIZE = 4096
_LIFETIME_INTROSPECTION_CACHE_SIZE = 32
# Larger than the broadest built-in Toolkit surface, but finite when one
# persistent owner dynamically binds a new closure function on every run.
_LIFETIME_OWNER_CACHE_SIZE = 64
_LIFETIME_CACHE_ATTRIBUTE = "_agno_tool_introspection_caches"
_lifetime_cache_lock = RLock()
_lifetime_caches: "weakref.WeakSet[_CallableLifetimeCache]" = weakref.WeakSet()


class _DerivationFailed(Exception):
    """Carries a derivation that raised partway, so the failure is replayed on
    the next call instead of being frozen into a cache. A failure can be
    transient -- a forward reference whose name is defined after the tool --
    and the pre-cache code healed on the next run, so the caches must too:
    lru_cache never stores a call that raises."""

    def __init__(self, payload: Any):
        self.payload = payload


class _CallableLifetimeCache:
    """Introspection cached no longer than the callable that owns it.

    Some useful, long-lived tools are not safe to put in the module caches:
    toolkit methods are bound to an instance, while closures and partials can
    own per-run state. Attaching this cache to the callable (or, for a bound
    method, its owner) gives those tools repeated-run hits without making this
    module a second owner. The resulting owner -> cache -> callable cycle is
    collectable when the owner is.
    """

    def __init__(self, entrypoint: Callable):
        @lru_cache(maxsize=_LIFETIME_INTROSPECTION_CACHE_SIZE)
        def entrypoint_schema(
            strict: bool,
            requires_user_input: bool,
            user_input_fields: Optional[Tuple[str, ...]],
        ) -> _EntrypointSchema:
            record = _derive_entrypoint_schema(entrypoint, strict, requires_user_input, user_input_fields)
            if record.error is not None:
                raise _DerivationFailed(record)
            return record

        @lru_cache(maxsize=1)
        def wrapped_entrypoint() -> Callable:
            return Function._wrap_callable_uncached(entrypoint)

        @lru_cache(maxsize=1)
        def framework_params() -> frozenset:
            params, failed = _compute_framework_params(entrypoint)
            if failed:
                raise _DerivationFailed(params)
            return frozenset(params)

        @lru_cache(maxsize=_LIFETIME_INTROSPECTION_CACHE_SIZE)
        def from_callable_template(cls: type, name: Optional[str], strict: bool) -> "Function":
            template, error = cls._build_from_callable(entrypoint, name=name, strict=strict)  # type: ignore[attr-defined]
            if error is not None:
                raise _DerivationFailed(template)
            return template

        @lru_cache(maxsize=1)
        def entrypoint_accepts_media() -> bool:
            from inspect import signature

            parameters = signature(entrypoint).parameters
            return any(name in parameters for name in MEDIA_INJECTED_PARAMS)

        self.entrypoint_schema = entrypoint_schema
        self.wrapped_entrypoint = wrapped_entrypoint
        self.framework_params = framework_params
        self.from_callable_template = from_callable_template
        self.entrypoint_accepts_media = entrypoint_accepts_media

    def clear(self) -> None:
        self.entrypoint_schema.cache_clear()
        self.wrapped_entrypoint.cache_clear()
        self.framework_params.cache_clear()
        self.from_callable_template.cache_clear()
        self.entrypoint_accepts_media.cache_clear()


class _CallableLifetimeCacheStore:
    """Bounded caches for methods that share one bound owner, keyed by function."""

    def __init__(self, owner: Any):
        self.owner_id = id(owner)
        self.entries: OrderedDict[Any, _CallableLifetimeCache] = OrderedDict()

    def __copy__(self) -> "_CallableLifetimeCacheStore":
        # A copied callable/Toolkit gets an empty store on first use. Reusing
        # this store would keep wrappers bound to the original owner.
        return type(self)(None)

    def __deepcopy__(self, memo: Dict[int, Any]) -> "_CallableLifetimeCacheStore":
        return type(self)(None)

    def __reduce__(self) -> Tuple[Any, tuple]:
        # Introspection caches are process-local optimization state and their
        # lru_cache closures are intentionally not serialized.
        return (type(self), (None,))


def _get_lifetime_cache(entrypoint: Callable) -> Optional[_CallableLifetimeCache]:
    """Return a cache whose ownership follows ``entrypoint``'s lifetime.

    Accessing ``toolkit.method`` creates a fresh bound-method object each time,
    so method caches live on the toolkit and are keyed by ``__func__``. Other
    callables own their cache directly. Objects that disallow private
    attributes simply keep the original uncached behavior.
    """
    owner = getattr(entrypoint, "__self__", None)
    function = getattr(entrypoint, "__func__", None)
    if owner is not None and function is not None and not isinstance(owner, types.ModuleType):
        target = owner
        cache_key = function
    else:
        target = entrypoint
        cache_key = None

    with _lifetime_cache_lock:
        try:
            namespace = vars(target)
            store = namespace.get(_LIFETIME_CACHE_ATTRIBUTE)
        except (TypeError, AttributeError):
            store = getattr(target, _LIFETIME_CACHE_ATTRIBUTE, None)

        if store is None or (isinstance(store, _CallableLifetimeCacheStore) and store.owner_id != id(target)):
            # functools.wraps copies a function's __dict__, and deepcopy copies
            # a Toolkit's. Never let that copied attribute share the original
            # owner's cache.
            store = _CallableLifetimeCacheStore(target)
            try:
                setattr(target, _LIFETIME_CACHE_ATTRIBUTE, store)
            except Exception:
                return None
        elif not isinstance(store, _CallableLifetimeCacheStore):
            # Do not overwrite an application attribute, however unlikely the
            # private-name collision is.
            return None

        try:
            cache = store.entries.pop(cache_key)
        except KeyError:
            cache = _CallableLifetimeCache(entrypoint)
            _lifetime_caches.add(cache)
        store.entries[cache_key] = cache
        if len(store.entries) > _LIFETIME_OWNER_CACHE_SIZE:
            store.entries.popitem(last=False)
        return cache


@lru_cache(maxsize=_INTROSPECTION_CACHE_SIZE)
def _cached_entrypoint_schema(
    key: _CallableIdentity,
    strict: bool,
    requires_user_input: bool,
    user_input_fields: Optional[Tuple[str, ...]],
) -> _EntrypointSchema:
    record = _derive_entrypoint_schema(key.obj, strict, requires_user_input, user_input_fields)
    if record.error is not None:
        raise _DerivationFailed(record)
    return record


@lru_cache(maxsize=_INTROSPECTION_CACHE_SIZE)
def _cached_wrapped_entrypoint(key: _CallableIdentity) -> Callable:
    return Function._wrap_callable_uncached(key.obj)


@lru_cache(maxsize=_INTROSPECTION_CACHE_SIZE)
def _cached_framework_params(key: _CallableIdentity) -> frozenset:
    params, failed = _compute_framework_params(key.obj)
    if failed:
        raise _DerivationFailed(params)
    return frozenset(params)


@lru_cache(maxsize=_INTROSPECTION_CACHE_SIZE)
def _cached_from_callable_template(cls: type, key: _CallableIdentity, name: Optional[str], strict: bool) -> "Function":
    template, error = cls._build_from_callable(key.obj, name=name, strict=strict)  # type: ignore[attr-defined]
    if error is not None:
        raise _DerivationFailed(template)
    return template


@lru_cache(maxsize=_INTROSPECTION_CACHE_SIZE)
def _cached_entrypoint_accepts_media(key: _CallableIdentity) -> bool:
    from inspect import signature

    parameters = signature(key.obj).parameters
    return any(name in parameters for name in MEDIA_INJECTED_PARAMS)


def _clear_tool_introspection_caches() -> None:
    """Drop every cached tool derivation.

    For tests and live-editing sessions (a notebook redefining a tool's
    docstring or annotations in place); the caches otherwise treat a callable
    object's introspectable surface as immutable."""
    _cached_entrypoint_schema.cache_clear()
    _cached_wrapped_entrypoint.cache_clear()
    _cached_framework_params.cache_clear()
    _cached_from_callable_template.cache_clear()
    _cached_entrypoint_accepts_media.cache_clear()
    with _lifetime_cache_lock:
        for cache in list(_lifetime_caches):
            cache.clear()


def entrypoint_accepts_media(entrypoint: Callable) -> bool:
    """Whether the entrypoint declares a reserved media parameter
    (images/videos/audios/files), so the run's media must be collected for it."""
    if not _cache_stable(entrypoint):
        cache = _get_lifetime_cache(entrypoint)
        if cache is not None:
            return cache.entrypoint_accepts_media()
        from inspect import signature

        parameters = signature(entrypoint).parameters
        return any(name in parameters for name in MEDIA_INJECTED_PARAMS)
    return _cached_entrypoint_accepts_media(_CallableIdentity(entrypoint))


def _compute_framework_params(entrypoint: Callable) -> Tuple[Set[str], bool]:
    """Names in the entrypoint signature that the framework supplies, not the model,
    plus whether the resolution FAILED partway.

    Covers both rules process_entrypoint uses to hide a parameter from the
    schema: the reserved names, and the framework-typed annotations of issue #6344.
    A partial result from a failed signature or type-hint resolution feeds the
    injection guard for this call but is not cached: the failure may be
    transient, and freezing it would leave type-owned parameters unguarded for
    the process lifetime. The per-annotation fallback below is not a failure --
    it fails closed (the parameter is treated as owned) and may be cached.
    """
    from inspect import signature

    try:
        sig = signature(entrypoint)
    except Exception:
        return set(), True

    reserved = {"return", "self", *FRAMEWORK_INJECTED_PARAMS, *AGNO_INJECTED_PARAMS}
    found = {name for name in sig.parameters if name in reserved}
    try:
        hints = get_type_hints(entrypoint)
    except Exception:
        return found, True
    for param_name, hint in hints.items():
        if param_name not in sig.parameters:
            continue
        # Per parameter, not per signature. One annotation this walk cannot
        # read used to abort the loop, so a recursive alias sitting BEFORE
        # `ctx: RunContext` left ctx unclassified and model-facing -- the
        # parameter's own protection undone by an unrelated neighbour.
        try:
            # Identity only, not is_schema_excluded. A bare media parameter is
            # hidden from the schema, but dropping a value supplied for it
            # displaces nothing: media is injected by reserved name alone, so the
            # caller's own media never lands there under any behaviour. Dropping
            # would only make the parameter unfillable by anything, which v2.8.7
            # did not do.
            owned = is_framework_typed(hint)
        except Exception:
            owned = True  # Cannot classify it, so do not hand it to the model.
        if owned:
            found.add(param_name)
    return found, False


_FIELD_TYPE_NAMES: Dict[str, Type] = {"str": str, "int": int, "float": float, "bool": bool, "list": list, "dict": dict}
_NONE_NAMES = {"None", "NoneType"}


def _field_type_from_name(name: str) -> Type:
    """The type a stored field_type name stands for; ``str`` when it cannot be read.

    An optional field is stored as its annotation's text ("typing.Optional[int]", "int | None",
    "typing.Union[int, NoneType]"), and reads back as the type it wraps, so a reloaded paused run
    still asks for an integer rather than for text.
    """
    name = name.strip()
    for prefix in ("typing.Optional[", "Optional["):
        if name.startswith(prefix) and name.endswith("]"):
            return _field_type_from_name(name[len(prefix) : -1])
    members: Optional[List[str]] = None
    for prefix in ("typing.Union[", "Union["):
        if name.startswith(prefix) and name.endswith("]"):
            members = name[len(prefix) : -1].split(",")
    if members is None and "|" in name:
        members = name.split("|")
    if members is not None:
        kept = [member.strip() for member in members if member.strip() not in _NONE_NAMES]
        return _field_type_from_name(kept[0]) if len(kept) == 1 else str
    return _FIELD_TYPE_NAMES.get(name, str)


@dataclass
class UserInputField:
    name: str
    field_type: Type
    description: Optional[str] = None
    value: Optional[Any] = None
    # An optional field may stay empty: it does not hold the requirement open
    required: bool = True

    @property
    def is_filled(self) -> bool:
        return self.value is not None or not self.required

    def to_dict(self) -> Dict[str, Any]:
        if isinstance(self.field_type, type):
            # Plain classes expose __name__ (e.g. "int").
            serialized_field_type = self.field_type.__name__
        else:
            # PEP 604 unions (e.g. `int | None`) and typing special forms have no
            # __name__; fall back to str() so serialization never crashes.
            serialized_field_type = str(self.field_type)
        data = {
            "name": self.name,
            "field_type": serialized_field_type,
            "description": self.description,
            "value": self.value,
        }
        # Written only when False, so a required field serializes as it always has
        if not self.required:
            data["required"] = False
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "UserInputField":
        field_type_raw = data["field_type"]
        if isinstance(field_type_raw, str):
            field_type = _field_type_from_name(field_type_raw)
        elif isinstance(field_type_raw, type):
            field_type = field_type_raw
        else:
            field_type = str
        return cls(
            name=data["name"],
            field_type=field_type,
            description=data["description"],
            value=data["value"],
            required=data.get("required", True),
        )


@dataclass
class UserFeedbackOption:
    """An option for a user feedback question."""

    label: str
    description: Optional[str] = None
    selected: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "description": self.description,
            "selected": self.selected,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "UserFeedbackOption":
        return cls(
            label=data["label"],
            description=data.get("description"),
            selected=data.get("selected", False),
        )


@dataclass
class UserFeedbackQuestion:
    """A structured question with predefined options for user feedback."""

    question: str
    header: Optional[str] = None
    options: Optional[List["UserFeedbackOption"]] = None
    multi_select: bool = False
    selected_options: Optional[List[str]] = None

    def to_dict(self) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "question": self.question,
            "header": self.header,
            "multi_select": self.multi_select,
            "selected_options": self.selected_options,
        }
        if self.options is not None:
            result["options"] = [opt.to_dict() for opt in self.options]
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "UserFeedbackQuestion":
        options = None
        if data.get("options") is not None:
            options = [UserFeedbackOption.from_dict(opt) if isinstance(opt, dict) else opt for opt in data["options"]]
        return cls(
            question=data["question"],
            header=data.get("header"),
            options=options,
            multi_select=data.get("multi_select", False),
            selected_options=data.get("selected_options"),
        )


def _params_left_out_as_none(entrypoint: Optional[Callable]) -> Iterator[Tuple[str, Any]]:
    """Each parameter that is None when the model leaves it out, with its type as written.

    That is a default of None (including `Field(default=None)`) or no default; leaving out
    `max_results: Optional[int] = 5` means 5, so it does not qualify.
    """
    from inspect import signature

    if entrypoint is None:
        return
    try:
        hints = _declared_type_hints(entrypoint)
        params = signature(entrypoint).parameters
    except Exception:
        return
    for name, param in params.items():
        default = param.default
        if isinstance(default, FieldInfo):
            if default.default_factory is not None:
                continue
            default = param.empty if default.is_required() else default.default
        # Identity checks: a default whose __eq__ misbehaves (a numpy array) must not raise here.
        if default is param.empty or default is None:
            yield name, hints.get(name)


def _add_null_branches(parameters: Dict[str, Any], entrypoint: Optional[Callable]) -> None:
    """Give a null branch to each required property that the callable can leave as None."""
    properties = parameters.get("properties")
    required = parameters.get("required") or []
    if not isinstance(properties, dict):
        return
    for name, hint in _params_left_out_as_none(entrypoint):
        schema = properties.get(name)
        if name not in required or not isinstance(schema, dict):
            continue
        if not _admits_none(hint) or _schema_accepts_null(schema):
            continue
        nullable: Dict[str, Any] = {
            "anyOf": [{k: v for k, v in schema.items() if k != "description"}, {"type": "null"}]
        }
        if "description" in schema:
            nullable["description"] = schema["description"]
        properties[name] = nullable


def _declared_type_hints(entrypoint: Callable) -> Dict[str, Any]:
    """The parameter types as written.

    Python 3.9 and 3.10 read `version: int = None` as `Optional[int]`, but pydantic validates it as `int`.
    """
    if sys.version_info >= (3, 11):
        return get_type_hints(entrypoint)
    from inspect import unwrap

    # get_type_hints adds that Optional from the defaults it reads off `__code__`; this object has none.
    annotations_only = types.SimpleNamespace(__annotations__=getattr(entrypoint, "__annotations__", {}))
    return get_type_hints(annotations_only, globalns=getattr(unwrap(entrypoint), "__globals__", {}))


def _admits_none(hint: Any) -> bool:
    return hint is type(None) or (is_origin_union_type(get_origin(hint)) and type(None) in get_args(hint))


def _schema_accepts_null(schema: Dict[str, Any]) -> bool:
    schema_type = schema.get("type")
    if schema_type == "null" or (isinstance(schema_type, list) and "null" in schema_type):
        return True
    return any(
        isinstance(branch, dict) and _schema_accepts_null(branch)
        for key in ("anyOf", "oneOf")
        for branch in schema.get(key) or []
    )


# What Function.to_dict() writes and from_dict() reads back: the choices that
# belong to the saved component, so a later registry edit must not rewrite them.
SERIALIZED_FIELDS = (
    "name",
    "description",
    "parameters",
    "strict",
    "requires_confirmation",
    "external_execution",
    "approval_type",
)

# Fields Function.to_dict() deliberately omits and from_dict() cannot rebuild.
# They describe how the tool behaves rather than what the saved component chose,
# and several hold callables that do not serialize at all. Registry rehydration
# copies them back from the live Function, so a reloaded component behaves like
# the tool it was built from and picks up registry-side edits. The fields
# to_dict() *does* carry stay as persisted: the saved config owns those.
# Consumed by Registry._rehydrate_function.
RUNTIME_ONLY_FIELDS = (
    "instructions",
    "add_instructions",
    # Entrypoints built for a fixed schema (e.g. MCP call proxies) must not be
    # re-introspected at run time: processing would rebuild the schema's
    # `required` list from the proxy's signature.
    "skip_entrypoint_processing",
    "show_result",
    "stop_after_tool_call",
    # Decides whether the other calls of the same model response run, so it comes back with the tool
    "skip_other_tool_calls",
    "prepare_confirmation",
    "pre_hook",
    "post_hook",
    "tool_hooks",
    # Without these, process_entrypoint stops excluding the user-supplied
    # fields, so `required` lists a property the schema never defines and the
    # gate that would have collected it is gone.
    "requires_user_input",
    "user_input_fields",
    "user_input_schema",
    "external_execution_silent",
    "cache_results",
    "cache_dir",
    "cache_ttl",
    # A code-declared trait that discovery reports; the live registry Function
    # owns it, not the persisted config.
    "has_side_effects",
    # Restore the public tool contract from the live Function on component reload.
    "title",
    "annotations",
    "output_schema",
)


def isolated_runtime_value(value: Any) -> Any:
    """A per-component copy of a value restored from a live registry Function.

    Restoring by reference would let every component that loaded the same tool
    share the registry Function's mutable state. ``user_input_schema`` is the
    one that bites: the model layer writes the user's answer straight into its
    ``UserInputField`` objects, so one run's input would be visible to every
    other component holding that tool, and to the registry itself.

    Containers are rebuilt one level deep rather than deep-copied, so callables
    such as tool hooks stay the same objects; only dataclass elements are copied,
    because those are the ones written in place. Both list and dict entries are
    handled -- ``annotations`` is a dict, and sharing it would let one component's
    edit change what every other component and the registry itself publish.
    """
    from copy import copy
    from dataclasses import is_dataclass

    if isinstance(value, list):
        return [copy(item) if is_dataclass(item) else item for item in value]
    if isinstance(value, dict):
        # Shallow is enough: annotation values are bools and strings, enforced by
        # validate_tool_annotations at construction.
        return dict(value)
    return value


def _release_validator_frame_namespace(wrapped: Callable) -> None:
    """Drop the caller-frame namespace pydantic keeps on a ``validate_call`` wrapper.

    ``validate_call`` records the locals of the frame that called it so forward
    references can be resolved, and builds its validators eagerly, so the
    namespace is dead weight once the wrapper exists. On Python 3.13
    ``frame.f_locals`` is a proxy that keeps the frame, and through ``f_back``
    the whole call chain, alive. The wrappers built here are cached for the
    life of the process (or of the tool's owner), so every cached tool pinned
    the Agent, session and run state that happened to be on the stack when it
    was first wrapped. The async-generator shim closes over a second wrapper,
    hence the recursion.
    """
    for cell in getattr(wrapped, "__closure__", None) or ():
        try:
            contents = cell.cell_contents
        except ValueError:  # empty cell
            continue
        holder = getattr(contents, "__self__", contents)
        if hasattr(holder, "ns_resolver") and hasattr(holder, "__pydantic_validator__"):
            holder.ns_resolver = None
        elif callable(contents) and hasattr(contents, "__closure__"):
            _release_validator_frame_namespace(contents)


def _async_callable(fn: Optional[Callable]) -> Optional[Callable]:
    """inspect recognises async functions and methods, but misses instances with async __call__."""
    from inspect import isasyncgenfunction, iscoroutinefunction

    if iscoroutinefunction(fn) or isasyncgenfunction(fn):
        return fn
    method = getattr(fn, "__call__", None)
    if iscoroutinefunction(method) or isasyncgenfunction(method):
        return method
    return None


class Function(BaseModel):
    """Model for storing functions that can be called by an agent."""

    # The name of the function to be called.
    # Must be a-z, A-Z, 0-9, or contain underscores and dashes, with a maximum length of 64.
    name: str
    # A description of what the function does, used by the model to choose when and how to call the function.
    description: Optional[str] = None
    # Human-facing display name, shown by clients that render tools to people (an MCP
    # server, an assistant marketplace listing). Never sent to the model, which reads
    # name/description/parameters: to_dict() serializes an explicit allowlist.
    title: Optional[str] = None
    # MCP behaviour hints (readOnlyHint, destructiveHint, idempotentHint, openWorldHint)
    # published alongside the tool. Marketplace submission scans reject tools that carry
    # none, and reviewers test the hints against what the tool actually does.
    # readOnlyHint is the published form of has_side_effects below: set one, or keep the
    # two consistent -- a tool that declares side effects and claims read-only is making
    # opposite claims to agno's own discovery and to an MCP client.
    annotations: Optional[Dict[str, Any]] = None
    # The public type of ToolResult.structured_content. Restored from the live function.
    output_schema: Optional[Type[Any]] = Field(default=None, exclude=True)
    # The parameters the functions accepts, described as a JSON Schema object.
    # To describe a function that accepts no parameters, provide the value {"type": "object", "properties": {}}.
    parameters: Dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}, "required": []},
        description="JSON Schema object describing function parameters",
    )
    strict: Optional[bool] = None

    instructions: Optional[str] = None
    # If True, add instructions to the Agent's system message
    add_instructions: bool = True

    # The function to be called.
    entrypoint: Optional[Callable] = None
    # Whether calling this function changes external state. None = undeclared,
    # which is what every toolkit shipped here reports: the trait is opt-in and
    # is declared on the Function object, so discovery labels capability only
    # for the tools whose author set it.
    has_side_effects: Optional[bool] = None

    # If True, the entrypoint processing is skipped and the Function is used as is.
    skip_entrypoint_processing: bool = False
    # If True, the function call will show the result along with sending it to the model.
    show_result: bool = False
    # If True, the agent will stop after the function call.
    stop_after_tool_call: bool = False
    # A terminal opt-out must take precedence over other calls in the same model response.
    skip_other_tool_calls: bool = Field(default=False, exclude=True, repr=False)
    # Hook that runs before the function is executed.
    # If defined, can accept the FunctionCall instance as a parameter.
    pre_hook: Optional[Callable] = None
    # Hook that runs after the function is executed, regardless of success/failure.
    # If defined, can accept the FunctionCall instance as a parameter.
    post_hook: Optional[Callable] = None

    # A list of hooks to run around tool calls.
    tool_hooks: Optional[List[Callable]] = None

    # If True, the function will require confirmation before execution
    requires_confirmation: Optional[bool] = None

    # Resolve the arguments shown for confirmation before pausing. A string refuses the call.
    prepare_confirmation: Optional[
        Callable[[Dict[str, Any], Optional[RunContext]], Awaitable[Union[Dict[str, Any], str]]]
    ] = Field(default=None, exclude=True, repr=False)

    # If True, the function will require user input before execution
    requires_user_input: Optional[bool] = None
    # List of fields that the user will provide as input and that should be ignored by the agent (empty list means all fields are provided by the user)
    user_input_fields: Optional[List[str]] = None
    # This is set during parsing, not by the user
    user_input_schema: Optional[List[UserInputField]] = None

    # If True, the function will be executed outside the agent's control.
    external_execution: Optional[bool] = None

    # If True (and external_execution=True), the function will not produce verbose paused messages (e.g., "I have tools to execute...")
    external_execution_silent: Optional[bool] = None

    # Approval type: "required" (blocking) or "audit" (non-blocking audit trail).
    # Set via the @approval decorator, not directly via @tool().
    approval_type: Optional[str] = None

    # Name of the Toolkit this function was flattened from, if any. Set by
    # Registry.rehydrate_function and read by the agent/team storage serializers
    # so toolkit attribution survives load -> save round trips. Also set on the
    # per-run copy of each Toolkit function so its ToolExecution records the
    # toolkit. Excluded from to_dict: it is persisted via the storage layer's
    # "toolkit" key and never sent to models.
    owning_toolkit: Optional[str] = None
    # Live Toolkit this function was flattened from during registry
    # rehydration. It restores toolkit-level behavior without persisting the
    # Toolkit or its instructions in component configs.
    source_toolkit: Optional[Any] = Field(default=None, exclude=True, repr=False)
    # Live Toolkit that owns the entrypoint registry rehydration bound, set
    # even when source_toolkit is not (the recorded toolkit is gone, so the
    # function was bound by its flat name). The per-run copy records its name.
    bound_toolkit: Optional[Any] = Field(default=None, exclude=True, repr=False)

    # Caching configuration
    cache_results: bool = False
    cache_dir: Optional[str] = None
    cache_ttl: int = 3600

    # --*-- FOR INTERNAL USE ONLY --*--
    # The agent that the function is associated with
    _agent: Optional[Any] = None
    # The team that the function is associated with
    _team: Optional[Any] = None
    # The run context that the function is associated with
    _run_context: Optional[RunContext] = None

    # Parameters process_entrypoint kept out of the model-facing schema because the
    # framework supplies them, by name or by type annotation (e.g. `ctx: RunContext`).
    _framework_params: Optional[Set[str]] = None

    # Media context that the function is associated with
    _images: Optional[Sequence[Image]] = None
    _videos: Optional[Sequence[Video]] = None
    _audios: Optional[Sequence[Audio]] = None
    _files: Optional[Sequence[File]] = None

    @field_validator("output_schema")
    @classmethod
    def _validate_output_schema(cls, schema: Optional[Type[Any]]) -> Optional[Type[Any]]:
        if schema is not None:
            _tool_output_schema(schema)
        return schema

    @model_validator(mode="after")
    def _validate_output_schema_return(self) -> "Function":
        # Without this, the mismatch only shows once the tool has run, after its side effects.
        if self.output_schema is not None and self.entrypoint is not None:
            hint = tool_return_hint(self.entrypoint)
            if not _may_return_tool_result(hint):
                raise ValueError(
                    f"Tool {self.name!r} sets output_schema but is annotated to return "
                    f"{getattr(hint, '__name__', hint)}. Return a ToolResult with structured_content, "
                    "and annotate the function with -> ToolResult"
                )
        return self

    @field_validator("annotations")
    @classmethod
    def _validate_annotations(cls, annotations: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        # The MCP annotations model accepts unknown keys, so a misspelled hint would
        # travel all the way to a client as "no such annotation". Reject it here, where
        # the developer wrote it.
        return validate_tool_annotations(annotations, "Function(annotations=...)")

    def to_dict(self) -> Dict[str, Any]:
        return self.model_dump(exclude_none=True, include=set(SERIALIZED_FIELDS))

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Function":
        """Reconstruct a Function from a dictionary."""

        return cls(
            name=data.get("name"),
            description=data.get("description"),
            parameters=data.get("parameters"),
            strict=data.get("strict"),
            requires_confirmation=data.get("requires_confirmation", False),
            external_execution=data.get("external_execution", False),
            approval_type=data.get("approval_type"),
        )

    def __deepcopy__(self, memo: Optional[Dict[int, Any]] = None) -> "Function":
        """Deep-copy runtime state while retaining the live source and bound Toolkits.

        ``memo`` is optional because ``BaseModel.model_copy(deep=True)`` calls
        ``__deepcopy__()`` with no argument.
        """
        if memo is None:
            memo = {}
        for toolkit in (self.source_toolkit, self.bound_toolkit):
            if toolkit is None:
                continue
            # AgentOS deep-copies each Function independently for request
            # isolation. Sharing the registry Toolkit keeps its connections and
            # current instructions, and keeps the entrypoint bound to the live
            # toolkit rather than to a detached clone of it.
            #
            # setdefault, not assignment: the memo belongs to the in-progress
            # copy. Overwriting an entry it already made would leave one
            # original with two stand-ins in the same object graph.
            memo.setdefault(id(toolkit), toolkit)
        return super().__deepcopy__(memo)

    def model_copy(self, *, deep: bool = False) -> "Function":
        """
        Override model_copy to handle callable fields that can't be deep copied (pickled).
        Callables should always be shallow copied (referenced), not deep copied.
        """
        # For deep copy, we need to handle callable fields specially
        if deep:
            # Fields that should NOT be deep copied (callables and complex objects)
            shallow_fields = {
                "entrypoint",
                "pre_hook",
                "post_hook",
                "tool_hooks",
                "_agent",
                "_team",
            }

            # Create a copy with shallow references to callable fields
            copied_data = {}
            for field_name, field_value in self.__dict__.items():
                if field_name in shallow_fields:
                    # Shallow copy - just reference the same object
                    copied_data[field_name] = field_value
                elif field_name in ("parameters", "user_input_schema"):
                    # Deep copy the mutable run state. parse_tools hands the
                    # model a per-run copy of each Function; the model layer
                    # then writes the user's answers into user_input_schema in
                    # place, so an aliased schema carries one run's input into
                    # every later run of the same component.
                    from copy import deepcopy

                    copied_data[field_name] = deepcopy(field_value)
                else:
                    # For simple types, just copy the value
                    copied_data[field_name] = field_value

            # Create new instance with copied data
            new_instance = self.__class__.model_construct(**copied_data)

            # model_construct does not carry private attributes. The per-run ones
            # (_agent, _run_context, media) are reassigned by the caller, but the
            # framework-param set describes the shared entrypoint, and a @tool-decorated
            # Function is copied without being reprocessed -- so carry it across.
            new_instance._framework_params = set(self._framework_params) if self._framework_params is not None else None

            return new_instance
        else:
            # For shallow copy, use the default Pydantic behavior
            return super().model_copy(deep=False)

    def _per_run_copy(self) -> "Function":
        """The per-run Function handed to one run's model.

        Same isolation contract as ``model_copy(deep=True)``, built for the
        per-run hot path: the copy owns the two structures later code writes
        into -- ``parameters`` (rebuilt in place for a user-authored schema)
        and ``user_input_schema`` (the model layer writes the user's answers
        into its fields) -- shares everything else by reference, and starts
        with no per-run state, so nothing one run writes can reach another
        run's copy.
        """
        copied = self.model_copy(deep=False)
        copied.parameters = _copy_schema(self.parameters)
        if self.user_input_schema is not None:
            from copy import deepcopy

            copied.user_input_schema = deepcopy(self.user_input_schema)
        # Every private attribute -- subclass-declared ones included -- starts
        # from its class default, as the model_construct-based copy used to
        # guarantee; only the shared-entrypoint description survives, as a set
        # of the caller's own.
        for private_name, private_attr in type(self).__private_attributes__.items():
            setattr(copied, private_name, private_attr.get_default())
        copied._framework_params = set(self._framework_params) if self._framework_params is not None else None
        return copied

    def _requires_async(self) -> bool:
        return any(
            _async_callable(fn) is not None
            for fn in (self.entrypoint, self.pre_hook, self.post_hook, *(self.tool_hooks or ()))
        )

    @cached_property
    def _standalone_cache_namespace(self) -> str:
        from hashlib import sha256
        from uuid import uuid4

        # Only module functions have a reusable identity across registrations.
        # Bound methods and closures may have different backends even with identical names.
        if (
            isinstance(self.entrypoint, types.FunctionType)
            and "<" not in self.entrypoint.__qualname__
            and _cache_stable(self.entrypoint)
        ):
            return sha256(f"{self.entrypoint.__module__}:{self.entrypoint.__qualname__}".encode()).hexdigest()
        return uuid4().hex

    def _invocation_call(self, arguments: Dict[str, Any]) -> "FunctionCall":
        from agno.tools.toolkit import _is_connectable

        if getattr(self.entrypoint, "_agno_run_bound", False) is True:
            raise AgnoError(f"Tool '{self.name}' is bound to a run. Use the original unbound tool for direct calls.")
        if (
            self.requires_confirmation
            or self.prepare_confirmation is not None
            or self.requires_user_input
            or self.external_execution
            or self.approval_type is not None
            or getattr(self.entrypoint, "_agno_approval_type", None) is not None
        ):
            raise AgnoError(
                f"Tool '{self.name}' requires an Agent or Team for approval, user input or external execution."
            )
        if any(
            _is_connectable(owner)
            for owner in (self.source_toolkit, self.bound_toolkit, getattr(self.entrypoint, "__self__", None))
        ):
            raise AgnoError(f"Tool '{self.name}' requires a managed connection. Use an Agent or Team.")

        function = self._per_run_copy()
        function.entrypoint = _async_callable(function.entrypoint) or function.entrypoint
        function.pre_hook = _async_callable(function.pre_hook) or function.pre_hook
        function.post_hook = _async_callable(function.post_hook) or function.post_hook
        if function.tool_hooks:
            function.tool_hooks = [_async_callable(hook) or hook for hook in function.tool_hooks]
        function.process_entrypoint(strict=bool(function.strict))
        if function.cache_results:
            from pathlib import Path
            from tempfile import gettempdir

            from agno.run.authorization import current_authorization

            # Agent and Team identities do not always contribute to the cache key.
            # Keep standalone entries separate and never share a scoped caller's results.
            function.cache_results = current_authorization() is None
            function.cache_dir = str(
                Path(function.cache_dir or Path(gettempdir()) / "agno_cache")
                / "standalone"
                / self._standalone_cache_namespace
            )
        if function.entrypoint is not None:
            from inspect import signature

            parameters = signature(function.entrypoint).parameters
            for name in MEDIA_INJECTED_PARAMS:
                if name in parameters and name in arguments:
                    setattr(function, f"_{name}", arguments.pop(name))
        call = FunctionCall(function=function, arguments=arguments)
        reserved = sorted((call._identity_owned_params() | {"fc"}) & set(arguments))
        if reserved:
            raise AgnoError(
                f"Tool '{self.name}' cannot accept {', '.join(reserved)}: reserved for the Agent or Team running it."
            )
        call._standalone = True
        return call

    def invoke(self, /, **kwargs: Any) -> Any:
        """Run this tool without a run owner. Return its value, including explicit ToolResult errors."""
        if self._requires_async():
            raise AgnoError(f"Tool '{self.name}' requires async execution. Use await tool.ainvoke(...).")
        return self._invocation_result(self._invocation_call(kwargs).execute())

    async def ainvoke(self, /, **kwargs: Any) -> Any:
        """Invoke asynchronously. Synchronous tools run in a worker thread."""
        import asyncio

        if not self._requires_async():
            return await asyncio.to_thread(self.invoke, **kwargs)
        return await self._ainvoke(kwargs, in_worker=False)

    async def _ainvoke(self, arguments: Dict[str, Any], *, in_worker: bool) -> Any:
        import asyncio

        call = self._invocation_call(arguments)
        entrypoint = call.function.entrypoint
        if not in_worker and entrypoint is not None and _async_callable(entrypoint) is None:
            # Async hooks need aexecute, which otherwise runs a sync entrypoint inline.
            @wraps(entrypoint)
            async def offload(**arguments: Any) -> Any:
                return await asyncio.to_thread(entrypoint, **arguments)

            call.function.entrypoint = offload
        return self._invocation_result(await call.aexecute())

    def _invocation_result(self, outcome: "FunctionExecutionResult") -> Any:
        if outcome.status == "failure" and not isinstance(outcome.result, ToolResult):
            raise AgnoError(f"Tool '{self.name}' failed: {outcome.error or 'no result'}")
        return outcome.result

    @classmethod
    def from_callable(cls, c: Callable, name: Optional[str] = None, strict: bool = False) -> "Function":
        """A Function derived from a plain callable.

        The derivation is cached per (class, callable identity, name, strict);
        every call returns an isolated copy of the cached template, so callers
        can mutate the result freely and nothing a run writes into one copy
        can reach another run's. A callable carrying captured state uses a
        cache tied to its own lifetime instead of the module cache (see
        _cache_stable); a callable whose introspection failed replays the
        failure on the next call because it may be transient.
        """
        if not _cache_stable(c):
            cache = _get_lifetime_cache(c)
            if cache is None:
                return cls._build_from_callable(c, name=name, strict=strict)[0]
            try:
                template = cache.from_callable_template(cls, name, strict)
            except _DerivationFailed as failed:
                return failed.payload
            return template._per_run_copy()
        try:
            template = _cached_from_callable_template(cls, _CallableIdentity(c), name, strict)
        except _DerivationFailed as failed:
            return failed.payload
        return template._per_run_copy()

    @classmethod
    def _build_from_callable(
        cls, c: Callable, name: Optional[str] = None, strict: bool = False
    ) -> Tuple["Function", Optional[str]]:
        from inspect import getdoc, signature

        from agno.utils.json_schema import get_json_schema

        function_name = name or c.__name__
        parameters = {"type": "object", "properties": {}, "required": []}
        resolved_framework_params: Set[str] = set()
        build_error: Optional[str] = None
        try:
            sig = signature(c)
            type_hints = get_type_hints(c)

            # Params the framework injects by TYPE, not just by reserved name (e.g.
            # ctx: RunContext, my_agent: Agent). from_callable does not run
            # process_entrypoint, so record them here too: they are excluded from the
            # model schema below and stored on the Function so FunctionCall's injection
            # guard rejects a model-supplied value for them on this path too. See #6344.
            framework_typed_params: Set[str] = set()
            try:
                # Identity only, not is_schema_excluded: v2.8.7's from_callable never
                # hid media by type, so a bare media param on a plain callable stays
                # the model's to fill (pydantic coerces the dict) -- unlike the
                # process_entrypoint path, which hid it then and hides it now.
                for _pname in sig.parameters:
                    _hint = type_hints.get(_pname)
                    if _hint is not None and is_framework_typed(_hint):
                        framework_typed_params.add(_pname)
            except Exception:
                pass
            _reserved_names = {"return", "self", *FRAMEWORK_INJECTED_PARAMS, *AGNO_INJECTED_PARAMS}
            resolved_framework_params = {n for n in sig.parameters if n in _reserved_names} | framework_typed_params

            # If function has an the agent argument, remove the agent parameter from the type hints
            if "agent" in sig.parameters and "agent" in type_hints:
                del type_hints["agent"]
            if "team" in sig.parameters and "team" in type_hints:
                del type_hints["team"]
            if "run_context" in sig.parameters and "run_context" in type_hints:
                del type_hints["run_context"]

            # Remove media parameters from type hints as they are injected automatically
            if "images" in sig.parameters and "images" in type_hints:
                del type_hints["images"]
            if "videos" in sig.parameters and "videos" in type_hints:
                del type_hints["videos"]
            if "audios" in sig.parameters and "audios" in type_hints:
                del type_hints["audios"]
            if "files" in sig.parameters and "files" in type_hints:
                del type_hints["files"]
            # log_info(f"Type hints for {function_name}: {type_hints}")

            # Preserve Annotated metadata for schemas after filtering injected types.
            schema_type_hints = get_type_hints(c, include_extras=True)
            param_type_hints = {
                name: schema_type_hints.get(name)
                for name in sig.parameters
                if name not in ("return", "self")
                and name not in FRAMEWORK_INJECTED_PARAMS
                and name not in AGNO_INJECTED_PARAMS
                and name not in framework_typed_params
                and name not in getattr(c, "_agno_hidden_params", ())
            }

            # Parse docstring for parameters
            param_descriptions: Dict[str, Any] = {}
            if docstring := getdoc(c):
                parsed_doc = parse(docstring)
                param_docs = parsed_doc.params

                if param_docs is not None:
                    for param in param_docs:
                        param_name = param.arg_name
                        param_type = param.type_name
                        if param_type is None:
                            param_descriptions[param_name] = param.description
                        else:
                            param_descriptions[param_name] = f"({param_type}) {param.description}"

            # Get JSON schema for parameters only
            parameters = get_json_schema(
                type_hints=param_type_hints, param_descriptions=param_descriptions, strict=strict
            )

            # If strict=True mark all fields as required
            # See: https://platform.openai.com/docs/guides/structured-outputs/supported-schemas#all-fields-must-be-required
            if strict:
                parameters["required"] = [
                    name
                    for name in parameters["properties"]
                    if name not in ("return", "self")
                    and name not in FRAMEWORK_INJECTED_PARAMS
                    and name not in AGNO_INJECTED_PARAMS
                ]
            else:
                # Mark a field as required if it has no default value (this would include optional fields)
                parameters["required"] = [
                    name
                    for name, param in sig.parameters.items()
                    if param.default == param.empty
                    and name not in ("return", "self")
                    and name not in FRAMEWORK_INJECTED_PARAMS
                    and name not in AGNO_INJECTED_PARAMS
                ]

            # A param whose type has no JSON schema (e.g. `fc: FunctionCall`) is skipped by
            # get_json_schema, so requiring it would describe a property that does not exist.
            parameters["required"] = [name for name in parameters["required"] if name in parameters["properties"]]

            # log_debug(f"JSON schema for {function_name}: {parameters}")
        except Exception as e:
            build_error = str(e)
            log_warning(f"Could not parse args for {function_name}: {build_error}")

        entrypoint = cls._wrap_callable(c)

        func = cls(
            name=function_name,
            description=get_entrypoint_docstring(entrypoint=c),
            parameters=parameters,
            entrypoint=entrypoint,
        )
        # process_entrypoint sets this on the paths that run it; from_callable does not,
        # so set it here or the injection guard is inert for framework-typed params.
        func._framework_params = resolved_framework_params
        return func, build_error

    def _resolve_framework_params(self) -> Set[str]:
        """Names in the entrypoint signature that the framework supplies, not the model.

        Read by FunctionCall._drop_injected_overrides to reject model-supplied values for
        them. Covers both rules process_entrypoint uses to hide a parameter from the
        schema: the reserved names, and the framework-typed annotations of issue #6344.
        Resolved once per entrypoint object; the returned set is the caller's own.
        """
        if self.entrypoint is None:
            return set()
        if not _cache_stable(self.entrypoint):
            cache = _get_lifetime_cache(self.entrypoint)
            if cache is None:
                return _compute_framework_params(self.entrypoint)[0]
            try:
                return set(cache.framework_params())
            except _DerivationFailed as failed:
                return failed.payload
        try:
            return set(_cached_framework_params(_CallableIdentity(self.entrypoint)))
        except _DerivationFailed as failed:
            return failed.payload

    def process_entrypoint(self, strict: bool = False):
        """Process the entrypoint and make it ready for use by an agent."""
        # Record which parameters the framework owns before the early returns below:
        # Toolkit rebuilds each @tool method as a skip_entrypoint_processing Function, and
        # registry rehydration does the same, so this has to run on those paths too.
        self._framework_params = self._resolve_framework_params()

        if self.skip_entrypoint_processing:
            if strict:
                self.process_schema_for_strict()
            return

        if self.entrypoint is None:
            return

        params_set_by_user = False
        # If the user set the parameters (i.e. they are different from the default), we should keep them
        if self.parameters != {"type": "object", "properties": {}, "required": []}:
            params_set_by_user = True

        if self.requires_user_input:
            self.user_input_schema = self.user_input_schema or []

        # The introspection is derived once per (entrypoint, strict,
        # requires_user_input, user_input_fields) and applied to this
        # Function; only the pieces that depend on this instance's own state
        # (a user-authored schema, the description, fresh UserInputFields)
        # are (re)built here. Entrypoints carrying captured state use a cache
        # attached to their own lifetime instead of the module cache (see
        # _cache_stable).
        derive_key = (
            strict,
            bool(self.requires_user_input),
            tuple(self.user_input_fields) if self.user_input_fields else None,
        )
        if not _cache_stable(self.entrypoint):
            cache = _get_lifetime_cache(self.entrypoint)
            if cache is None:
                derived = _derive_entrypoint_schema(self.entrypoint, *derive_key)
            else:
                try:
                    derived = cache.entrypoint_schema(*derive_key)
                except _DerivationFailed as failed:
                    derived = failed.payload
        else:
            try:
                derived = _cached_entrypoint_schema(_CallableIdentity(self.entrypoint), *derive_key)
            except _DerivationFailed as failed:
                derived = failed.payload

        for param_name in derived.hidden_media_params:
            _warn_hidden_media(self.name, param_name)

        try:
            # Fresh UserInputField objects every time: the model layer writes
            # the user's answers into them in place.
            if derived.user_input_schema is not None and self.requires_user_input:
                self.user_input_schema = [
                    UserInputField(name=name, description=field_description, field_type=field_type)
                    for name, field_description, field_type in derived.user_input_schema
                ]

            if derived.user_params_reached and params_set_by_user:
                self.parameters["additionalProperties"] = False
                # The user-supplied schema may omit "properties"; read it
                # defensively so a required-list rebuild degrades to empty rather
                # than raising a KeyError that the broad except would swallow
                # (dropping the description with it).
                user_properties = self.parameters.get("properties") or {}
                if strict:
                    self.parameters["required"] = [
                        name for name in user_properties if name not in derived.excluded_params
                    ]
                else:
                    # Mark a field as required if it has no default value
                    self.parameters["required"] = [
                        name for name in derived.user_required_candidates if name in user_properties
                    ]

            if derived.description_computed:
                self.description = self.description or derived.description
        except Exception as e:
            log_warning(f"Could not parse args for {self.name}: {str(e)}")

        if derived.error is not None:
            log_warning(f"Could not parse args for {self.name}: {derived.error}")

        if not params_set_by_user:
            self.parameters = _copy_schema(derived.parameters)

        if strict:
            self.process_schema_for_strict()

        try:
            self.entrypoint = self._wrap_callable(self.entrypoint)
        except Exception as e:
            log_warning(f"Failed to add validate decorator to entrypoint: {str(e)}")

    @staticmethod
    def _wrap_callable(func: Callable) -> Callable:
        """Wrap a callable with Pydantic's validate_call decorator, if relevant.

        One wrapper per callable object: building one runs pydantic schema
        generation, and the wrapper holds no per-call state, so every run
        shares it. Callables carrying captured state use a cache attached to
        their own lifetime instead of the module cache (see _cache_stable).
        """
        if not _cache_stable(func):
            cache = _get_lifetime_cache(func)
            if cache is None:
                return Function._wrap_callable_uncached(func)
            return cache.wrapped_entrypoint()
        return _cached_wrapped_entrypoint(_CallableIdentity(func))

    @staticmethod
    def _wrap_callable_uncached(func: Callable) -> Callable:
        wrapped = Function._validate_callable(func)
        if wrapped is not func:
            _release_validator_frame_namespace(wrapped)
        return wrapped

    @staticmethod
    def _validate_callable(func: Callable) -> Callable:
        from inspect import isasyncgenfunction, iscoroutinefunction, signature

        pydantic_version = _get_pydantic_version()

        # Async generators need special handling: validate_call turns an `async def ... yield`
        # into a plain function that returns an async_generator, which makes
        # inspect.isasyncgenfunction return False. Downstream dispatch (models/base.py,
        # FunctionCall.aexecute) uses that predicate to route the call, so we wrap the
        # validated callable in an outer `async def ... yield` shim that preserves the
        # async-generator identity while still coercing arguments through Pydantic.
        if isasyncgenfunction(func):
            if getattr(func, "_wrapped_for_validation", False):
                return func
            validated = validate_call(func, config=dict(arbitrary_types_allowed=True))  # type: ignore

            @wraps(func)
            async def async_gen_wrapper(*args, **kwargs):
                inner = validated(*args, **kwargs)
                try:
                    async for item in inner:
                        yield item
                finally:
                    await inner.aclose()

            async_gen_wrapper._wrapped_for_validation = True  # type: ignore[attr-defined]
            return async_gen_wrapper

        # Don't wrap coroutines with validate_call if pydantic version is less than 2.10.0
        if iscoroutinefunction(func) and pydantic_version < Version("2.10.0"):
            log_debug(
                f"Skipping validate_call for {func.__name__} because pydantic version is less than 2.10.0, please consider upgrading to pydantic 2.10.0 or higher"
            )
            return func

        # Don't wrap callables that are already wrapped with validate_call
        elif getattr(func, "_wrapped_for_validation", False):
            return func

        # Don't wrap functions with framework-injected parameters
        # These parameters (agent, team) are
        # injected by the framework at runtime and shouldn't be validated by Pydantic
        sig = signature(func)
        framework_params = {"agent", "team"}
        if framework_params & set(sig.parameters.keys()):
            return func

        # Also skip validation when a PARAMETER's type is Agent or Team, even
        # if the parameter name differs (e.g. my_agent: Agent) or the annotation
        # is a union (owner: Optional[Agent]).
        # validate_call uses get_type_hints() which fails to resolve types
        # from Agent/Team class hierarchies (like BaseDb) in the user's module globals.
        # The return annotation is not a parameter: validate_call is called
        # without validate_return, so it never introspects one.
        try:
            hints = get_type_hints(func)
            from agno.agent.agent import Agent
            from agno.team.team import Team

            framework_types = (Agent, Team)
            for name, hint in hints.items():
                if name == "return" or name not in sig.parameters:
                    continue
                # The same structural search the schema rule uses. Reading only
                # a bare annotation or a direct union left `Union[str,
                # list[Agent]]` to validate_call, which then failed to resolve
                # Agent's own forward references and took registration of the
                # whole tool down.
                if annotation_reaches(hint, framework_types):
                    return func
        except Exception:
            pass

        # Wrap the callable with validate_call
        wrapped = validate_call(func, config=dict(arbitrary_types_allowed=True))  # type: ignore
        wrapped._wrapped_for_validation = True  # Mark as wrapped to avoid infinite recursion
        return wrapped

    def process_schema_for_strict(self):
        """Process the schema to make it strict mode compliant."""

        def make_nested_strict(schema):
            """Recursively ensure all object schemas have additionalProperties: false"""
            if not isinstance(schema, dict):
                return schema

            # Make a copy to avoid modifying the original
            result = schema.copy()

            # If this is an object schema, ensure additionalProperties: false
            if result.get("type") == "object" or "properties" in result:
                result["additionalProperties"] = False

            # If schema has no type but has other schema properties, give it a type
            if "type" not in result:
                if "properties" in result:
                    result["type"] = "object"
                    result["additionalProperties"] = False
                elif result.get("title") and not any(
                    key in result for key in ["properties", "items", "anyOf", "oneOf", "allOf", "enum"]
                ):
                    result["type"] = "string"

            # Recursively process nested schemas
            for key, value in result.items():
                if key == "properties" and isinstance(value, dict):
                    result[key] = {k: make_nested_strict(v) for k, v in value.items()}
                elif key == "items" and isinstance(value, dict):
                    # This handles array items like List[KnowledgeFilter]
                    result[key] = make_nested_strict(value)
                elif isinstance(value, dict):
                    result[key] = make_nested_strict(value)

            return result

        # Apply strict mode to the entire schema
        self.parameters = make_nested_strict(self.parameters)

        # `parameters` can arrive straight from a tool provider rather than from
        # `get_json_schema`: an MCP server advertises an argument-free tool as
        # `{"type": "object"}`, with no `properties` key at all. Normalise it to the
        # same empty map the no-parameter default uses, so strict mode emits a
        # complete schema instead of raising on the rewrite below.
        properties = self.parameters.get("properties")
        if not isinstance(properties, dict):
            properties = {}
            self.parameters["properties"] = properties

        self.parameters["required"] = [
            name
            for name in properties
            if name not in ("return", "self")
            and name not in FRAMEWORK_INJECTED_PARAMS
            and name not in AGNO_INJECTED_PARAMS
        ]

    def parameters_with_nullable_optionals(self) -> Dict[str, Any]:
        """A copy of the parameters where each required one that the function can leave as None also accepts null.

        Strict mode requires every parameter, and this is how OpenAI expresses an optional one.
        """
        parameters = _copy_schema(self.parameters)
        _add_null_branches(parameters, self.entrypoint)
        return parameters

    @staticmethod
    def _get_run_context_identity(entrypoint_args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Stable identity fields a run context contributes to the cache key.

        Both injection channels ("run_context" and "_agno_run_context", the
        latter used by internal wrappers such as the MCP entrypoints)
        contribute user_id and session_id. For the "run_context" spelling,
        run_id stays out so a result cached for a user and session is reusable
        across their runs. For the "_agno_run_context" spelling (MCP tools),
        run_id is part of the identity: MCP entries stay scoped to their run
        because a header provider may read the agent, the team or run-context
        metadata, and one run's result must never be served to another (see
        #9380). Returns None when the entrypoint takes no run context, so key
        composition for run-context-free tools is unchanged.

        Only those identity fields enter the key. A run context also carries
        metadata, dependencies, session_state, knowledge_filters and the run's
        live message list, and none of them scope an entry: two calls that
        differ only there share one. A tool that reads them, rather than taking
        the same information as an argument the model supplies, is not safely
        cacheable.

        The injected objects themselves never enter the key material:
        _get_cache_key drops every framework-injected channel ("run_context",
        "agent", "team", media and the "_agno_" spellings) before serializing.
        The run context is a live object whose repr() carries run_id and the
        run's current message list, so serializing it would change the key
        after every model turn and the cache would never hit (see #9570).
        """
        run_context = entrypoint_args.get("run_context") or entrypoint_args.get("_agno_run_context")
        if run_context is None:
            return None
        identity = {
            "user_id": getattr(run_context, "user_id", None),
            "session_id": getattr(run_context, "session_id", None),
        }
        # The run context reached the entrypoint through the `_agno_` channel
        # when the plain "run_context" spelling is absent. MCP entrypoints are
        # deliberately scoped to their run (#9380): the identity keeps run_id
        # so a later run of the same user and session is not served the earlier
        # run's cached result.
        if entrypoint_args.get("run_context") is None and entrypoint_args.get("_agno_run_context") is not None:
            identity["run_id"] = getattr(run_context, "run_id", None)
        return identity

    def _get_cache_key(self, entrypoint_args: Dict[str, Any], call_args: Optional[Dict[str, Any]] = None) -> str:
        """Generate a cache key based on function name, caller identity and arguments."""
        import json
        from hashlib import md5

        identity = self._get_run_context_identity(entrypoint_args)

        copy_entrypoint_args = entrypoint_args.copy()
        # Injected framework objects are not part of a call's identity for caching
        # purposes; a run context contributes the caller's identity below. An
        # injected agent or team contributes none, so a cache_results tool that
        # reads agent.user_id still shares entries across users. Tracked as a
        # follow-up.
        for param_name in (*FRAMEWORK_INJECTED_PARAMS, *AGNO_INJECTED_PARAMS):
            copy_entrypoint_args.pop(param_name, None)
        # Use json.dumps with sort_keys=True to ensure consistent ordering regardless of dict key order
        args_str = json.dumps(copy_entrypoint_args, sort_keys=True, default=str)

        kwargs_str = str(sorted((call_args or {}).items()))
        if identity is not None:
            # A run context contributes the caller's identity instead of being
            # dropped: results cached for one user or session must never be
            # served to another.
            identity_str = json.dumps(identity, sort_keys=True, default=str)
            key_str = f"{self.name}:{identity_str}:{args_str}:{kwargs_str}"
        else:
            key_str = f"{self.name}:{args_str}:{kwargs_str}"
        if self.output_schema is not None:
            # A text-only entry or a payload from an earlier contract must
            # not turn every call into a validation failure until its TTL.
            schema, _ = _tool_output_schema(self.output_schema)
            key_str += ":output_schema:" + json.dumps(schema, sort_keys=True)
        return md5(key_str.encode()).hexdigest()

    def _get_cache_file_path(self, cache_key: str) -> str:
        """Get the full path for the cache file."""
        from pathlib import Path
        from tempfile import gettempdir

        base_cache_dir = self.cache_dir or Path(gettempdir()) / "agno_cache"
        # The version names the directory, not just the payload. A stored value
        # means different things to different versions of this code, and a
        # reader that predates a change would otherwise find an entry it cannot
        # read correctly and would have no way to tell.
        func_cache_dir = Path(base_cache_dir) / "functions" / f"v{CACHE_FORMAT}" / self.name
        _make_private_dir(func_cache_dir)
        return str(func_cache_dir / f"{cache_key}.json")

    def _get_cached_result(self, cache_file: str) -> Optional[Any]:
        """Retrieve cached result if valid."""
        import json
        import os
        from pathlib import Path
        from time import time

        cache_path = Path(cache_file)
        if not cache_path.exists():
            return None

        try:
            # Never follow a link out of the cache directory. The path is
            # predictable, so a symlink planted there would otherwise choose
            # the file a cache hit reads.
            fd = os.open(cache_file, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, "r", encoding="utf-8") as f:
                entry_id = os.fstat(f.fileno()).st_ino
                cache_data = json.load(f)

            timestamp = cache_data.get("timestamp", 0)

            if time() - timestamp <= self.cache_ttl:
                try:
                    if cache_data.get("cache_format") != CACHE_FORMAT:
                        raise _StaleCacheEntry("the entry was written in an earlier cache format")
                    return self._cached_value(cache_data.get("result"), cache_data.get("result_type"))
                except _StaleCacheEntry as e:
                    log_debug(f"Discarding the cache entry for {self.name}: {e}")

            # Remove the entry that was read, not whatever stands at that
            # name now: a writer replaces the file whole, and unlinking by name
            # alone would throw away an entry written since the read.
            if cache_path.stat().st_ino == entry_id:
                cache_path.unlink()
        except Exception:
            log_exception("Error reading cache")

        return None

    def _survives_the_cache(self, cache_data: Dict[str, Any], result: Any) -> bool:
        """Whether reading this entry back gives what the tool just returned."""
        try:
            return _faithful(result, self._cached_value(cache_data.get("result"), cache_data.get("result_type")))
        except Exception:
            return False

    def _cached_value(self, payload: Any, result_type: Optional[str]) -> Any:
        """The cached payload as the type the entrypoint declares it returns.

        The class comes from the code's return annotation, never from the cache
        file, so an entry cannot choose which class gets built. Raises
        _StaleCacheEntry when the payload no longer matches what the code
        returns, so the caller re-executes rather than hand back a value of the
        wrong shape.
        """
        value = payload
        return_type = self._declared_return_type()

        if return_type is not None and _mentions_base_model(return_type):
            try:
                adapter = _return_type_adapter(return_type)
            except TypeError:  # an annotation that cannot be memoised
                adapter = None
            if adapter is not None:
                try:
                    value = _validate_by_field_name(adapter, payload)
                except Exception as e:
                    raise _StaleCacheEntry(f"the payload no longer rebuilds into {return_type}: {e}")
                if isinstance(value, BaseModel) and _dump_for_cache(value) != payload:
                    raise _StaleCacheEntry(
                        f"{return_type} cannot hold everything the entry carries, so the entry no longer stands "
                        "for what the tool returns"
                    )
        elif result_type == "ToolResult":
            if return_type is not None:
                raise _StaleCacheEntry(f"the entry holds a ToolResult but the tool returns {return_type}")
            # Nothing in the code says what this tool returns, so the entry's
            # own tag is the only thing left to go on.
            try:
                value = ToolResult.model_validate(payload)
            except Exception as e:
                raise _StaleCacheEntry(f"the payload is not a valid ToolResult: {e}")

        if isinstance(value, ToolResult) and value.is_error:
            raise _StaleCacheEntry("a cached result must not be an execution error")
        if _carries_media(value):
            # Media is never written to the cache, so an entry carrying it did
            # not come from here. Rebuilding it would hand the model media that
            # a cache file chose.
            raise _StaleCacheEntry("a cached result must not carry media")

        return value

    def _declared_return_type(self) -> Any:
        """The entrypoint's return annotation, or None when it declares none."""
        if self.entrypoint is None:
            return None
        try:
            hint = get_type_hints(self.entrypoint).get("return")
        except Exception:
            return None
        if hint is None or hint is type(None):
            return None
        return unwrap_annotation(hint)

    def _save_to_cache(self, cache_file: str, result: Any):
        """Save result to cache."""
        import json
        import os
        from tempfile import mkstemp
        from time import time

        try:
            cache_data: Dict[str, Any] = {"timestamp": time(), "cache_format": CACHE_FORMAT}
            if _carries_media(result):
                # The cache holds JSON, and it excludes media by design: media
                # is forwarded from the live result rather than rebuilt from a
                # file. Skipping the write keeps the media intact on every call
                # at the cost of re-executing.
                log_debug(f"Skipping cache for {self.name}: a result carrying media is not cacheable")
                return
            if isinstance(result, ToolResult):
                if result.is_error:
                    return
                # Tag the entry so a cache hit restores a ToolResult instead of
                # handing the model loop a plain dict.
                cache_data["result"] = result.model_dump()
                cache_data["result_type"] = "ToolResult"
            elif isinstance(result, BaseModel):
                cache_data["result"] = result.model_dump()
            else:
                cache_data["result"] = result
            # Serialize before writing anything: a result that cannot be
            # encoded must leave no half-written file for the next call to read.
            payload = json.dumps(cache_data)
            checks_round_trip = bool(self.tool_hooks) or self._declared_return_type() is not None
            if checks_round_trip and not self._survives_the_cache(json.loads(payload), result):
                # A hit hands this value back in the tool's place, so what
                # comes back has to be what the tool returned: a tuple comes
                # back a list, and a union picks its first matching member
                # rather than the one the tool chose. A tool that says nothing
                # about what it returns, and has no hooks to read it, keeps the
                # older behaviour of handing the model whatever was stored.
                log_debug(f"Skipping cache for {self.name}: the result does not survive being stored")
                return
            # Write a new file and move it into place. The cache path is
            # predictable and the default directory is shared, so writing
            # through the target would follow a symlink someone else planted
            # and would keep whatever mode that file already had. mkstemp
            # creates with 0600, and the rename is atomic, so a reader sees
            # either the previous entry or this one.
            fd, tmp_path = mkstemp(dir=os.path.dirname(cache_file), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    f.write(payload)
                os.replace(tmp_path, cache_file)
            except Exception:
                os.unlink(tmp_path)
                raise
            self._evict_expired_entries(cache_file)
        except Exception:
            log_exception("Error writing cache")

    def _evict_expired_entries(self, cache_file: str) -> None:
        """Remove expired entries from this function's cache directory.

        A stale entry is normally removed when a read finds it expired. Entries
        whose key is never produced again are never read: a per-run key (the
        MCP channel keeps run_id in the identity) stops being produced once the
        run ends, so without this sweep every run would leave files behind that
        nothing ever removes. Sweep on write, so the directory stays bounded by
        the entries written within one TTL.
        """
        import os
        from pathlib import Path
        from time import time

        try:
            cache_dir = Path(os.path.dirname(cache_file))
            cutoff = time() - self.cache_ttl
            for entry in cache_dir.glob("*.json"):
                if entry.name == Path(cache_file).name:
                    continue  # The entry just written is never expired
                try:
                    # stat is enough: the file is written atomically right
                    # before, so its mtime is the moment it was stored.
                    if entry.stat().st_mtime < cutoff:
                        entry.unlink()
                except FileNotFoundError:
                    pass  # Another caller removed it first
        except Exception:
            log_exception("Error evicting expired cache entries")


class FunctionExecutionResult(BaseModel):
    # Live only. A successful call can still have no declared output contract.
    output_validated: bool = Field(default=False, exclude=True, repr=False)
    status: Literal["success", "failure"]
    result: Optional[Any] = None
    error: Optional[str] = None

    updated_session_state: Optional[Dict[str, Any]] = None

    # New fields for media artifacts
    images: Optional[List[Image]] = None
    videos: Optional[List[Video]] = None
    audios: Optional[List[Audio]] = None
    files: Optional[List[File]] = None


class FunctionCall(BaseModel):
    """Model for Function Calls"""

    # Direct invocation must stop if a pre-hook cannot establish the caller's permissions.
    _standalone: bool = False
    # Authorization checks the tool as registered, never the evaluation mock bound in its place.
    _original: Optional[Function] = None

    # The function to be called.
    function: Function
    # The arguments to call the function with.
    arguments: Optional[Dict[str, Any]] = None
    # The result of the function call.
    result: Optional[Any] = None
    # The ID of the function call.
    call_id: Optional[str] = None

    # Error while parsing arguments or running the function.
    error: Optional[str] = None

    def get_call_str(self) -> str:
        """Returns a string representation of the function call."""
        import shutil

        # Get terminal width, default to 80 if it can't be determined
        term_width = shutil.get_terminal_size().columns or 80
        max_arg_len = max(20, (term_width - len(self.function.name) - 4) // 2)

        if self.arguments is None:
            return f"{self.function.name}()"

        trimmed_arguments = {}
        for k, v in self.arguments.items():
            if isinstance(v, str) and len(str(v)) > max_arg_len:
                trimmed_arguments[k] = "..."
            else:
                trimmed_arguments[k] = v

        call_str = f"{self.function.name}({', '.join([f'{k}={v}' for k, v in trimmed_arguments.items()])})"

        # If call string is too long, truncate arguments
        if len(call_str) > term_width:
            return f"{self.function.name}(...)"

        return call_str

    def _safe_hook_call(self, hook: Callable, hook_args: Dict[str, Any]) -> Any:
        """Call a hook with list-structure-safe messages.

        Temporarily replaces run_context.messages with a shallow copy so the
        hook cannot corrupt the live message list (e.g. .clear(), .append()).
        Individual Message objects are still shared references — this protects
        list structure only, not message contents. The live reference is
        restored after the hook returns (or raises).
        """
        rc = self.function._run_context
        if rc is not None and rc.messages is not None:
            live_ref = rc.messages
            rc.messages = list(live_ref)
            try:
                return hook(**hook_args)
            finally:
                rc.messages = live_ref
        else:
            return hook(**hook_args)

    async def _safe_hook_call_async(self, hook: Callable, hook_args: Dict[str, Any]) -> Any:
        """Async variant of _safe_hook_call."""
        rc = self.function._run_context
        if rc is not None and rc.messages is not None:
            live_ref = rc.messages
            rc.messages = list(live_ref)
            try:
                return await hook(**hook_args)
            finally:
                rc.messages = live_ref
        else:
            return await hook(**hook_args)

    def _standalone_failure(self, error: Exception) -> AgnoError:
        """Direct callers get the original exception as the cause."""
        failure = AgnoError(f"Tool '{self.function.name}' failed: {str(error) or type(error).__name__}")
        failure.__cause__ = error
        return failure

    def _handle_pre_hook(self):
        """Handles the pre-hook for the function call."""
        if self.function.pre_hook is not None:
            try:
                from inspect import signature

                pre_hook_args = {}
                # Check if the pre-hook has an agent argument
                if "agent" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["agent"] = self.function._agent
                # Check if the pre-hook has a team argument
                if "team" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["team"] = self.function._team
                # Check if the pre-hook has a run_context argument
                if "run_context" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["run_context"] = self.function._run_context
                # Check if the pre-hook has an fc argument
                if "fc" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["fc"] = self
                result = self._safe_hook_call(self.function.pre_hook, pre_hook_args)
                if self._standalone:
                    from inspect import isasyncgen, isawaitable, iscoroutine, isgenerator

                    # A sync wrapper can hide an async check from signature inspection.
                    if isawaitable(result) or isasyncgen(result) or isgenerator(result):
                        if iscoroutine(result):
                            result.close()
                        raise TypeError("The pre-hook did not run to completion. Use async def for async checks.")
            except AgentRunException as e:
                log_debug(f"{e.__class__.__name__}: {e}")
                self.error = str(e)
                raise
            except RunCancelledException:
                raise
            except Exception as e:
                if self._standalone:
                    raise AgnoError(f"Tool '{self.function.name}' pre-hook failed: {e}") from e
                log_warning(f"Error in pre-hook callback: {str(e)}")
                log_exception(e)

    def _handle_post_hook(self):
        """Handles the post-hook for the function call."""
        if self.function.post_hook is not None:
            try:
                from inspect import signature

                post_hook_args = {}
                # Check if the post-hook has an agent argument
                if "agent" in signature(self.function.post_hook).parameters:
                    post_hook_args["agent"] = self.function._agent
                # Check if the post-hook has a team argument
                if "team" in signature(self.function.post_hook).parameters:
                    post_hook_args["team"] = self.function._team
                # Check if the post-hook has a run_context argument
                if "run_context" in signature(self.function.post_hook).parameters:
                    post_hook_args["run_context"] = self.function._run_context
                # Check if the post-hook has an fc argument
                if "fc" in signature(self.function.post_hook).parameters:
                    post_hook_args["fc"] = self
                self._safe_hook_call(self.function.post_hook, post_hook_args)
            except AgentRunException as e:
                log_debug(f"{e.__class__.__name__}: {e}")
                self.error = str(e)
                raise
            except RunCancelledException:
                raise
            except Exception as e:
                log_warning(f"Error in post-hook callback: {str(e)}")
                log_exception(e)

    def _build_entrypoint_args(self) -> Dict[str, Any]:
        """Builds the arguments for the entrypoint."""
        from inspect import signature

        sig = signature(self.function.entrypoint)  # type: ignore
        entrypoint_args: Dict[str, Any] = {}

        # Check if the entrypoint has an agent argument (by name)
        if "agent" in sig.parameters:
            entrypoint_args["agent"] = self.function._agent
        # Check if the entrypoint has a team argument (by name)
        if "team" in sig.parameters:
            entrypoint_args["team"] = self.function._team
        # Check if the entrypoint has a run_context argument
        if "run_context" in sig.parameters:
            entrypoint_args["run_context"] = self.function._run_context
        # Check if the entrypoint has an fc argument
        if "fc" in sig.parameters:
            entrypoint_args["fc"] = self

        # `_agno_`-prefixed variants are used by internal wrappers so framework
        # objects can be injected without colliding with user-facing tool
        # arguments that happen to be named "agent", "team" and "run_context".
        if "_agno_agent" in sig.parameters:
            entrypoint_args["_agno_agent"] = self.function._agent
        if "_agno_team" in sig.parameters:
            entrypoint_args["_agno_team"] = self.function._team
        if "_agno_run_context" in sig.parameters:
            entrypoint_args["_agno_run_context"] = self.function._run_context

        # Check if the entrypoint has media arguments
        if "images" in sig.parameters:
            entrypoint_args["images"] = self.function._images
        if "videos" in sig.parameters:
            entrypoint_args["videos"] = self.function._videos
        if "audios" in sig.parameters:
            entrypoint_args["audios"] = self.function._audios
        if "files" in sig.parameters:
            entrypoint_args["files"] = self.function._files

        # Also inject the identity objects based on TYPE, not just name, for
        # cases like `my_agent: Agent`, `custom_team: Team` or `ctx: RunContext`.
        # See issue #6344.
        #
        # Every identity annotation is_framework_typed hides from the model-facing
        # schema is bound here, union spellings included (owner: Optional[Agent],
        # ctx: Union[str, RunContext]). A wielder without the object binds None --
        # a tool registered on a Team has no Agent, and a required `owner: Agent`
        # must not raise a missing-argument error the model can neither see nor
        # fix -- except when the parameter carries its own default, which then
        # stands (an explicit None would stomp it, and validate_call rejects an
        # explicit None for a bare non-Optional annotation). Bare media
        # annotations are hidden too but never filled by type: media arrives
        # through the reserved names alone (images/videos/audios/files).
        try:
            from inspect import Parameter

            from agno.agent.agent import Agent
            from agno.team.team import Team

            hints = get_type_hints(self.function.entrypoint)  # type: ignore
            for param_name, hint in hints.items():
                # get_type_hints reports the return annotation under "return"; it is
                # not a parameter, and passing it as a keyword would raise.
                if param_name not in sig.parameters or param_name in entrypoint_args:
                    continue  # Not a parameter, or already handled by name-based injection
                param = sig.parameters[param_name]
                # A variadic parameter can never take a keyword bind (*rest: Agent
                # binds rest=() by itself; **extra: RunContext binds {}), and a
                # positional-only one cannot be passed by name either.
                if param.kind in (Parameter.VAR_POSITIONAL, Parameter.VAR_KEYWORD, Parameter.POSITIONAL_ONLY):
                    continue
                if not is_framework_typed(hint):
                    continue
                hint = unwrap_annotation(hint)
                # The same resolver that decided to hide it. Matching only a
                # bare type or a direct union left the shapes the schema rule
                # newly recognised -- a TypeVar bound to RunContext, an aliased
                # or wrapped one -- hidden from the model AND never injected,
                # so the tool failed on a missing argument every call.
                matches = [
                    injected
                    for wanted, injected in (
                        ((Agent,), self.function._agent),
                        ((Team,), self.function._team),
                        ((RunContext,), self.function._run_context),
                    )
                    if annotation_binds(hint, wanted)
                ]
                if not matches:
                    continue
                # Take the first type the framework can actually supply, not the first
                # one the annotation mentions: `Union[Agent, Team]` on a team names
                # Agent first, and stopping there would leave it unfilled.
                injected = next((m for m in matches if m is not None), None)
                if injected is not None or param.default is Parameter.empty:
                    entrypoint_args[param_name] = injected
        except Exception:
            pass

        return entrypoint_args

    def _identity_owned_params(self) -> Set[str]:
        """Parameter names whose value the model may never choose.

        The reserved identity names, plus every name the framework claimed by
        ANNOTATION. Both paths that populate ``_framework_params``
        (``Function._resolve_framework_params`` and ``from_callable``) add a
        typed parameter only when ``is_framework_typed`` says it is
        identity-bearing, never for media, so anything there that is not a
        reserved name got there by being identity-typed.

        Media is deliberately not included: it is injected by reserved name
        alone, so a schema that declares ``images`` is the only way such a
        parameter can be filled at all."""
        typed = set(self.function._framework_params or ()) - set(FRAMEWORK_INJECTED_PARAMS) - {"return", "self"}
        return set(IDENTITY_INJECTED_PARAMS) | typed

    def _drop_injected_overrides(self, entrypoint_args: Dict[str, Any]) -> None:
        """Drop tool-call arguments that collide with framework-injected parameters.

        A parameter the framework owns and keeps out of the model-facing schema
        (run_context, agent, team, media, the `_agno_` channels, and params
        excluded by type annotation such as ``ctx: RunContext``) can never
        legitimately be model-supplied -- at worst the value is an attempt to
        override the caller's identity on an identity-threading tool. Without
        this, the tool-hooks execution chain merges model arguments over the
        injected ones. The call runs with the injected object, with the
        parameter's own default when the wielder has no such object, or with
        an explicit None when it has neither.

        A name that does appear in the tool's schema is left alone: an MCP
        server is free to expose an argument called "files", and the schema is
        what says so. Identity is the exception -- no schema can hand the model
        a say over whose data a tool reads -- and identity is decided by the
        annotation as well as the name, so ``ctx: RunContext`` is as protected
        as ``run_context`` is.
        """
        if not self.arguments:
            return
        # A tool's schema is not always framework-built: an MCP server can hand over an
        # arbitrary (even JSON-Schema-invalid) parameters dict verbatim. Coerce a
        # non-dict `properties` to empty so the membership/`set()` uses below cannot
        # raise -- this method runs before execute()'s try block, so a raise here would
        # abort the whole run instead of failing just the tool call.
        schema_properties = (self.function.parameters or {}).get("properties")
        if not isinstance(schema_properties, dict):
            schema_properties = {}
        # A name is framework-owned if this entrypoint declares it as one, or if we injected
        # it. Being in the schema releases it back to the model, except for identity.
        reserved = set(self.function._framework_params or ()) | set(entrypoint_args)
        identity_owned = self._identity_owned_params()
        dropped = {
            key
            for key in self.arguments
            if key in AGNO_INJECTED_PARAMS
            or (key in reserved and (key not in schema_properties or key in identity_owned))
        }
        if dropped:
            # The pre-drop dict is already referenced by the ToolExecution emitted on
            # tool_call_started, which keeps what the model sent; a new dict leaves it intact.
            self.arguments = {key: value for key, value in self.arguments.items() if key not in dropped}
            log_warning(
                f"{self.function.name}: ignored tool-call arguments that name framework-injected "
                f"parameters: {sorted(dropped)}"
            )

        # A name the schema does declare belongs to the model. Withdraw the injected value
        # so the no-hooks call does not receive that parameter twice.
        for key in set(self.arguments) & set(entrypoint_args) & set(schema_properties):
            del entrypoint_args[key]

    def _build_hook_args(self, hook: Callable, name: str, func: Callable, args: Dict[str, Any]) -> Dict[str, Any]:
        """Build the arguments for the hook."""
        from inspect import signature

        hook_args = {}
        # Check if the hook has an agent argument
        if "agent" in signature(hook).parameters:
            hook_args["agent"] = self.function._agent
        # Check if the hook has a team argument
        if "team" in signature(hook).parameters:
            hook_args["team"] = self.function._team
        # Check if the hook has a run_context argument
        if "run_context" in signature(hook).parameters:
            hook_args["run_context"] = self.function._run_context
        if "name" in signature(hook).parameters:
            hook_args["name"] = name
        if "function_name" in signature(hook).parameters:
            hook_args["function_name"] = name
        if "function" in signature(hook).parameters:
            hook_args["function"] = func
        if "func" in signature(hook).parameters:
            hook_args["func"] = func
        if "function_call" in signature(hook).parameters:
            hook_args["function_call"] = func
        if "args" in signature(hook).parameters:
            hook_args["args"] = args
        if "arguments" in signature(hook).parameters:
            hook_args["arguments"] = args
        return hook_args

    def _build_nested_execution_chain(
        self,
        entrypoint_args: Dict[str, Any],
        cached_result: Optional[Any] = None,
        raw_results: Optional[List[Any]] = None,
        cache_key: Optional[str] = None,
    ):
        """Build a nested chain of hook executions with the entrypoint at the center.

        This creates a chain where each hook wraps the next one, with the function call
        at the innermost level. Returns bubble back up through each hook.

        On a cache hit, cached_result stands in for the entrypoint call only
        while the call still asks what the key names: a hook may rewrite an
        argument before the entrypoint is reached, and the stored value answers
        the earlier question. When that happens the tool runs for real, so the
        hooks run over the value the entrypoint gave them on the miss and what
        the caller gets back is what the miss produced. Entrypoint returns are
        recorded in raw_results, detached so a hook that edits one in place
        cannot reach the copy the cache keeps, and the caller stores that value
        rather than the chain's: the hooks run again on a hit, and storing their
        output would apply a result-transforming hook twice.
        """
        from functools import reduce
        from inspect import iscoroutinefunction

        def execute_entrypoint(name, func, args):
            """Execute the entrypoint function."""
            if cached_result is not None and not self._moved_its_key(cache_key, entrypoint_args):
                return _detached(cached_result)
            arguments = entrypoint_args.copy()
            if self.arguments is not None:
                arguments.update(self.arguments)
            slot = _start_entrypoint_call(raw_results) if raw_results is not None else -1
            result = self.function.entrypoint(**arguments)  # type: ignore
            if raw_results is not None:
                _record_entrypoint_result(raw_results, slot, result)
            return result

        # If no hooks, just return the entrypoint execution function
        if not self.function.tool_hooks:
            return execute_entrypoint

        def create_hook_wrapper(inner_func, hook):
            """Create a nested wrapper for the hook."""

            def wrapper(name, func, args):
                # Pass the inner function as next_func to the hook
                # The hook will call next_func to continue the chain
                def next_func(**kwargs):
                    return inner_func(name, func, kwargs)

                hook_args = self._build_hook_args(hook, name, next_func, args)

                return self._safe_hook_call(hook, hook_args)

            return wrapper

        # Remove coroutine hooks
        final_hooks = []
        for hook in self.function.tool_hooks:
            if iscoroutinefunction(hook):
                log_warning(f"Cannot use async hooks with sync function calls. Skipping hook: {hook.__name__}")
            else:
                final_hooks.append(hook)

        # Build the chain from inside out - reverse the hooks to start from the innermost
        hooks = list(reversed(final_hooks))
        chain = reduce(create_hook_wrapper, hooks, execute_entrypoint)
        return chain

    def _moved_its_key(self, cache_key: Optional[str], entrypoint_args: Dict[str, Any]) -> bool:
        """Whether anything the key is built from changed since the lookup.

        Hooks hold the live arguments and the run context, so by the time the
        entrypoint is reached the call may be asking something other than what
        the key names. Such a call is neither answered from the entry under
        that key nor stored under it.
        """
        if cache_key is None:
            return False
        return self.function._get_cache_key(entrypoint_args, self.arguments) != cache_key

    def _execution_result(self, updated_session_state: Optional[Dict[str, Any]]) -> FunctionExecutionResult:
        """Record an expected failure before post hooks and the model see the call."""
        output_validated = False
        if self.function.output_schema is not None:
            self.result, output_validated = _validated_tool_result(self.result, self.function.output_schema)
        self.error = self.result.content if isinstance(self.result, ToolResult) and self.result.is_error else None
        if self.error is not None:
            return FunctionExecutionResult(
                status="failure", result=self.result, error=self.error, updated_session_state=updated_session_state
            )
        return FunctionExecutionResult(
            status="success",
            result=self.result,
            updated_session_state=updated_session_state,
            output_validated=output_validated,
        )

    def _save_entrypoint_result(
        self, cache_key: str, cache_file: str, entrypoint_args: Dict[str, Any], raw_results: List[Any]
    ) -> None:
        """Store what the entrypoint returned, so a hit replays the hooks over
        the same value the miss handed them.

        A chain that called the entrypoint anything but once leaves no such
        value: a hook that retried produced several and a hook that answered by
        itself produced none, and replaying over either would not reproduce the
        miss. Those calls stay uncached.

        The caller passes the key and file the lookup used. The tool and its
        hooks can reach the run context and the arguments the key is built
        from, and a hook that rewrites an argument in place changes what the
        tool was actually asked. Storing under the key the lookup used would
        then answer a later call from a different question, and storing under a
        key worked out afterwards would file the result under whatever the call
        left behind. Neither is safe, so a call that moved its own key is not
        cached at all.
        """
        from inspect import isasyncgen, isgenerator

        if self.function.tool_hooks is not None:
            if len(raw_results) != 1:
                log_debug(
                    f"Skipping cache for {self.function.name}: its hooks ran the tool "
                    f"{len(raw_results)} times, so no single result stands for the call"
                )
                return
            result_to_cache = raw_results[0]
            if result_to_cache is _NO_RESULT:
                return
        else:
            result_to_cache = self.result

        if isgenerator(result_to_cache) or isasyncgen(result_to_cache):
            return

        if self._moved_its_key(cache_key, entrypoint_args):
            log_debug(
                f"Skipping cache for {self.function.name}: the call changed what it was asked, "
                "so the result does not answer the question the key names"
            )
            return

        self.function._save_to_cache(cache_file, result_to_cache)

    def _prepare(self, *, async_mode: bool) -> None:
        """Bind the active evaluation tool mocks to a call-local Function, once per call."""
        mocks = active_mocks.get()
        if mocks is None or self._original is not None:
            return
        function = mocks.bind(self, async_mode=async_mode)
        self._original, self.function = self.function, function

    def execute(self) -> FunctionExecutionResult:
        """Run the function with the caller authority appropriate to its owning component."""
        from agno.run.authorization import _authorized_tool_result, _tool_authorization

        self._prepare(async_mode=False)
        with _tool_authorization(self._original or self.function) as authority:
            outcome = self._execute()
            if outcome.status == "success":
                original_result = outcome.result
                outcome.result = _authorized_tool_result(original_result, authority)
                if self.result is original_result:
                    self.result = outcome.result
            return outcome

    def _execute(self) -> FunctionExecutionResult:
        """Runs the function call."""
        from inspect import isgenerator, isgeneratorfunction

        if self.function.entrypoint is None:
            return FunctionExecutionResult(status="failure", error="Entrypoint is not set")

        log_debug(f"Running: {self.get_call_str()}")

        entrypoint_args = self._build_entrypoint_args()
        # Sanitize before any hook runs, so a hook used as an authorization gate cannot
        # read an identity the call will not actually execute with.
        self._drop_injected_overrides(entrypoint_args)

        # Execute pre-hook if it exists
        self._handle_pre_hook()

        # Check cache if enabled and not a generator function
        cached_result = None
        cacheable = self.function.cache_results and not isgeneratorfunction(self.function.entrypoint)
        if cacheable and getattr(self.function.entrypoint, "_agno_authorization_sensitive", False):
            from agno.run.authorization import authorization_for

            # Re-decide permission before serving a result after grants change.
            # An entrypoint cache hit would otherwise skip its authorization check.
            cacheable = authorization_for(self.function._run_context) is None
        if cacheable and _has_injected_media(entrypoint_args):
            log_debug(f"Skipping cache for {self.function.name}: the call carries attached media")
            cacheable = False
        if cacheable:
            try:
                cache_key = self.function._get_cache_key(entrypoint_args, self.arguments)
                cache_file = self.function._get_cache_file_path(cache_key)
                cached_result = self.function._get_cached_result(cache_file)
                if cached_result is not None:
                    log_debug(f"Cache hit for: {self.get_call_str()}")
            except Exception:
                # An unusable cache directory must cost the tool its caching,
                # not the run.
                log_exception("Error reading cache")
                cacheable = False
        # A cache hit still runs tool_hooks and post_hook, so audit hooks see
        # every tool call.
        from_cache = cached_result is not None

        # Execute function
        execution_result: FunctionExecutionResult
        exception_to_raise: Optional[Exception] = None

        raw_results: List[Any] = []
        try:
            # Build and execute the nested chain of hooks
            if self.function.tool_hooks is not None:
                execution_chain = self._build_nested_execution_chain(
                    entrypoint_args=entrypoint_args,
                    cached_result=cached_result,
                    raw_results=raw_results if cacheable else None,
                    cache_key=cache_key if cacheable else None,
                )
                result = execution_chain(self.function.name, self.function.entrypoint, self.arguments or {})
            elif from_cache:
                result = cached_result
            else:
                if self.arguments is None or self.arguments == {}:
                    result = self.function.entrypoint(**entrypoint_args)
                else:
                    result = self.function.entrypoint(**entrypoint_args, **self.arguments)

            # Handle generator case
            if isgenerator(result):
                self.result = result  # Store generator directly, can't cache
                # For generators, don't capture updated_session_state yet -
                # session_state is passed by reference, so mutations made during
                # generator iteration are already reflected in the original dict.
                # Returning None prevents stale state from being merged later.
                execution_result = self._execution_result(updated_session_state=None)
            else:
                self.result = result

                updated_session_state = None
                run_context = entrypoint_args.get("run_context") or entrypoint_args.get("_agno_run_context")
                if run_context is not None:
                    session_state = getattr(run_context, "session_state", None)
                    updated_session_state = session_state if isinstance(session_state, dict) else None

                execution_result = self._execution_result(updated_session_state)
                if cacheable and not from_cache and execution_result.status == "success":
                    self._save_entrypoint_result(cache_key, cache_file, entrypoint_args, raw_results)

        except AgentRunException as e:
            log_debug(f"{e.__class__.__name__}: {e}")
            self.error = str(e)
            exception_to_raise = e
            execution_result = FunctionExecutionResult(status="failure", error=str(e))
        except RunCancelledException:
            raise
        except Exception as e:
            log_warning(f"Could not run function {self.get_call_str()}: {str(e)}")
            log_exception(e)
            self.error = str(e)
            execution_result = FunctionExecutionResult(status="failure", error=str(e))
            if self._standalone:
                exception_to_raise = self._standalone_failure(e)

        finally:
            self._handle_post_hook()

        if exception_to_raise is not None:
            raise exception_to_raise

        return execution_result

    async def _handle_pre_hook_async(self):
        """Handles the async pre-hook for the function call."""
        if self.function.pre_hook is not None:
            try:
                from inspect import signature

                pre_hook_args = {}
                # Check if the pre-hook has an agent argument
                if "agent" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["agent"] = self.function._agent
                # Check if the pre-hook has a team argument
                if "team" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["team"] = self.function._team
                # Check if the pre-hook has a run_context argument
                if "run_context" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["run_context"] = self.function._run_context
                # Check if the pre-hook has an fc argument
                if "fc" in signature(self.function.pre_hook).parameters:
                    pre_hook_args["fc"] = self

                await self._safe_hook_call_async(self.function.pre_hook, pre_hook_args)
            except AgentRunException as e:
                log_debug(f"{e.__class__.__name__}: {e}")
                self.error = str(e)
                raise
            except RunCancelledException:
                raise
            except Exception as e:
                if self._standalone:
                    raise AgnoError(f"Tool '{self.function.name}' pre-hook failed: {e}") from e
                log_warning(f"Error in pre-hook callback: {str(e)}")
                log_exception(e)

    async def _handle_post_hook_async(self):
        """Handles the async post-hook for the function call."""
        if self.function.post_hook is not None:
            try:
                from inspect import signature

                post_hook_args = {}
                # Check if the post-hook has an agent argument
                if "agent" in signature(self.function.post_hook).parameters:
                    post_hook_args["agent"] = self.function._agent
                # Check if the post-hook has a team argument
                if "team" in signature(self.function.post_hook).parameters:
                    post_hook_args["team"] = self.function._team
                # Check if the post-hook has a run_context argument
                if "run_context" in signature(self.function.post_hook).parameters:
                    post_hook_args["run_context"] = self.function._run_context
                # Check if the post-hook has an fc argument
                if "fc" in signature(self.function.post_hook).parameters:
                    post_hook_args["fc"] = self

                await self._safe_hook_call_async(self.function.post_hook, post_hook_args)
            except AgentRunException as e:
                log_debug(f"{e.__class__.__name__}: {e}")
                self.error = str(e)
                raise
            except RunCancelledException:
                raise
            except Exception as e:
                log_warning(f"Error in post-hook callback: {str(e)}")
                log_exception(e)

    async def _build_nested_execution_chain_async(
        self,
        entrypoint_args: Dict[str, Any],
        cached_result: Optional[Any] = None,
        raw_results: Optional[List[Any]] = None,
        cache_key: Optional[str] = None,
    ):
        """Build a nested chain of async hook executions with the entrypoint at the center.

        Similar to _build_nested_execution_chain but for async execution, and
        with the same treatment of cached_result and raw_results.
        """
        from functools import reduce
        from inspect import isasyncgenfunction, isawaitable, iscoroutinefunction

        async def execute_entrypoint_async(name, func, args):
            """Execute the entrypoint function asynchronously."""
            if cached_result is not None and not self._moved_its_key(cache_key, entrypoint_args):
                return _detached(cached_result)
            arguments = entrypoint_args.copy()
            if self.arguments is not None:
                arguments.update(self.arguments)

            slot = _start_entrypoint_call(raw_results) if raw_results is not None else -1
            result = self.function.entrypoint(**arguments)  # type: ignore
            if iscoroutinefunction(self.function.entrypoint) and not isasyncgenfunction(self.function.entrypoint):
                result = await result
            if raw_results is not None:
                _record_entrypoint_result(raw_results, slot, result)
            return result

        def execute_entrypoint(name, func, args):
            """Execute the entrypoint function synchronously."""
            if cached_result is not None and not self._moved_its_key(cache_key, entrypoint_args):
                return _detached(cached_result)
            arguments = entrypoint_args.copy()
            if self.arguments is not None:
                arguments.update(self.arguments)
            slot = _start_entrypoint_call(raw_results) if raw_results is not None else -1
            result = self.function.entrypoint(**arguments)  # type: ignore
            if raw_results is not None:
                _record_entrypoint_result(raw_results, slot, result)
            return result

        # If no hooks, just return the async entrypoint execution function
        if not self.function.tool_hooks:
            return execute_entrypoint_async

        def create_hook_wrapper(inner_func, hook):
            """Create a nested wrapper for the hook."""

            async def wrapper(name, func, args):
                """Create a nested wrapper for the hook."""

                # Pass the inner function as next_func to the hook
                # The hook will call next_func to continue the chain
                async def next_func(**kwargs):
                    if iscoroutinefunction(inner_func):
                        return await inner_func(name, func, kwargs)
                    else:
                        return inner_func(name, func, kwargs)

                hook_args = self._build_hook_args(hook, name, next_func, args)

                if iscoroutinefunction(hook):
                    result = await self._safe_hook_call_async(hook, hook_args)
                else:
                    result = self._safe_hook_call(hook, hook_args)
                # Sync middleware commonly returns ``next_func(...)``
                # directly. In an async execution chain that value is a
                # coroutine and remains this wrapper's responsibility.
                if isawaitable(result):
                    result = await result
                return result

            return wrapper

        # Build the chain from inside out - reverse the hooks to start from the innermost
        hooks = list(reversed(self.function.tool_hooks))

        # Handle async and sync entrypoints
        if iscoroutinefunction(self.function.entrypoint):
            chain = reduce(create_hook_wrapper, hooks, execute_entrypoint_async)
        else:
            chain = reduce(create_hook_wrapper, hooks, execute_entrypoint)
        return chain

    async def aexecute(self) -> FunctionExecutionResult:
        """Run the function asynchronously with its owning component's caller authority."""
        from agno.run.authorization import _authorized_tool_result, _tool_authorization

        self._prepare(async_mode=True)
        with _tool_authorization(self._original or self.function) as authority:
            outcome = await self._aexecute()
            if outcome.status == "success":
                original_result = outcome.result
                outcome.result = _authorized_tool_result(original_result, authority)
                if self.result is original_result:
                    self.result = outcome.result
            return outcome

    async def _aexecute(self) -> FunctionExecutionResult:
        """Runs the function call asynchronously."""
        from inspect import isasyncgen, isasyncgenfunction, iscoroutinefunction, isgenerator, isgeneratorfunction

        if self.function.entrypoint is None:
            return FunctionExecutionResult(status="failure", error="Entrypoint is not set")

        log_debug(f"Running: {self.get_call_str()}")

        entrypoint_args = self._build_entrypoint_args()
        # Sanitize before any hook runs, so a hook used as an authorization gate cannot
        # read an identity the call will not actually execute with.
        self._drop_injected_overrides(entrypoint_args)

        # Execute pre-hook if it exists
        if iscoroutinefunction(self.function.pre_hook):
            await self._handle_pre_hook_async()
        else:
            self._handle_pre_hook()

        # Check cache if enabled and not a generator function
        cached_result = None
        cacheable = self.function.cache_results and not (
            isasyncgenfunction(self.function.entrypoint) or isgeneratorfunction(self.function.entrypoint)
        )
        if cacheable and getattr(self.function.entrypoint, "_agno_authorization_sensitive", False):
            from agno.run.authorization import authorization_for

            # Re-decide permission before serving a result after grants change.
            # An entrypoint cache hit would otherwise skip its authorization check.
            cacheable = authorization_for(self.function._run_context) is None
        if cacheable and _has_injected_media(entrypoint_args):
            log_debug(f"Skipping cache for {self.function.name}: the call carries attached media")
            cacheable = False
        if cacheable:
            try:
                cache_key = self.function._get_cache_key(entrypoint_args, self.arguments)
                cache_file = self.function._get_cache_file_path(cache_key)
                cached_result = self.function._get_cached_result(cache_file)
                if cached_result is not None:
                    log_debug(f"Cache hit for: {self.get_call_str()}")
            except Exception:
                # An unusable cache directory must cost the tool its caching,
                # not the run.
                log_exception("Error reading cache")
                cacheable = False
        # A cache hit still runs tool_hooks and post_hook, so audit hooks see
        # every tool call.
        from_cache = cached_result is not None

        # Execute function
        execution_result: FunctionExecutionResult
        exception_to_raise: Optional[Exception] = None

        raw_results: List[Any] = []
        try:
            # Build and execute the nested chain of hooks
            if self.function.tool_hooks is not None:
                execution_chain = await self._build_nested_execution_chain_async(
                    entrypoint_args,
                    cached_result=cached_result,
                    raw_results=raw_results if cacheable else None,
                    cache_key=cache_key if cacheable else None,
                )
                self.result = await execution_chain(self.function.name, self.function.entrypoint, self.arguments or {})
            elif from_cache:
                self.result = cached_result
            else:
                if self.arguments is None or self.arguments == {}:
                    result = self.function.entrypoint(**entrypoint_args)
                else:
                    result = self.function.entrypoint(**entrypoint_args, **self.arguments)

                # Handle both sync and async entrypoints
                if isasyncgenfunction(self.function.entrypoint):
                    self.result = result  # Store async generator directly
                elif iscoroutinefunction(self.function.entrypoint):
                    self.result = await result  # Await coroutine result
                elif isgeneratorfunction(self.function.entrypoint):
                    self.result = result  # Store sync generator directly
                else:
                    self.result = result  # Sync function, result is already computed

            # For generators, don't capture updated_session_state -
            # session_state is passed by reference, so mutations made during
            # generator iteration are already reflected in the original dict.
            # Returning None prevents stale state from being merged later.
            if isgenerator(self.result) or isasyncgen(self.result):
                updated_session_state = None
            else:
                updated_session_state = None
                run_context = entrypoint_args.get("run_context") or entrypoint_args.get("_agno_run_context")
                if run_context is not None:
                    session_state = getattr(run_context, "session_state", None)
                    updated_session_state = session_state if isinstance(session_state, dict) else None

            execution_result = self._execution_result(updated_session_state)
            if cacheable and not from_cache and execution_result.status == "success":
                self._save_entrypoint_result(cache_key, cache_file, entrypoint_args, raw_results)

        except AgentRunException as e:
            log_debug(f"{e.__class__.__name__}: {e}")
            self.error = str(e)
            exception_to_raise = e
            execution_result = FunctionExecutionResult(status="failure", error=str(e))
        except RunCancelledException:
            raise
        except Exception as e:
            log_warning(f"Could not run function {self.get_call_str()}: {str(e)}")
            log_exception(e)
            self.error = str(e)
            execution_result = FunctionExecutionResult(status="failure", error=str(e))
            if self._standalone:
                exception_to_raise = self._standalone_failure(e)

        finally:
            if iscoroutinefunction(self.function.post_hook):
                await self._handle_post_hook_async()
            else:
                self._handle_post_hook()

        if exception_to_raise is not None:
            raise exception_to_raise

        return execution_result


class ToolResult(BaseModel):
    """A tool's readable answer and optional media.

    Set ``is_error=True`` for an expected failure. Agents and teams receive
    ``content`` and record a failed call, allowing the model to recover. MCP
    clients receive the same text unless you supply a separate ``mcp_error``.
    Only include information safe to share with the caller.

    ``structured_content`` is a public object, separate from model-facing text.
    Pass a dictionary or Pydantic model. MCP publishes it directly, including
    an empty object. Without it, successful results retain the original MCP
    payload containing ``content`` and any nonempty ``metadata``. Declare
    ``@tool(output_schema=...)`` to validate and publish the successful shape.
    """

    model_config = ConfigDict(hide_input_in_errors=True)

    content: str
    # Holds extra MCP tool data, stored as "meta" and "structured_content". Can be used for any other provider's extra data.
    metadata: Optional[Dict[str, Any]] = None
    images: Optional[List[Image]] = None
    videos: Optional[List[Video]] = None
    audios: Optional[List[Audio]] = None
    files: Optional[List[File]] = None

    is_error: bool = Field(default=False, repr=False)
    mcp_error: Optional[str] = Field(default=None, repr=False)
    structured_content: Optional[Union[Mapping[str, Any], BaseModel]] = Field(default=None, repr=False)

    @field_validator("structured_content", mode="before")
    @classmethod
    def _public_object(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, (dict, BaseModel)):
            raise ValueError("structured_content must be a dictionary or a Pydantic model")
        payload = _public_json(value)
        if not isinstance(payload, dict):
            raise ValueError("structured_content must serialize to a JSON object")
        return payload

    @model_serializer(mode="wrap")
    def _serialize(self, handler: SerializerFunctionWrapHandler):
        # Leave the return type inferred so nested Pydantic schemas retain the model's fields.
        # Old cache entries must still match their restored model's dump exactly.
        data = handler(self)
        if not self.is_error:
            data.pop("is_error", None)
        if self.structured_content is None:
            data.pop("structured_content", None)
        if self.mcp_error is None:
            data.pop("mcp_error", None)
        return data


def _may_return_tool_result(hint: Any) -> bool:
    """False only when a return annotation rules a ToolResult out. Anything unreadable is allowed."""
    hint = unwrap_annotation(hint)
    if hint is None or is_typeddict(hint):
        return False
    if is_union(hint):
        return any(_may_return_tool_result(arg) for arg in get_args(hint))
    origin = get_origin(hint)
    if origin is Annotated:
        return _may_return_tool_result(get_args(hint)[0])
    if origin in (collections.abc.Awaitable, collections.abc.Coroutine):
        return _may_return_tool_result(get_args(hint)[-1])
    declared = origin or hint
    # Any is a class from Python 3.11 on.
    if not isinstance(declared, type) or declared in (Any, Signature.empty):
        return True
    try:
        return issubclass(declared, ToolResult) or issubclass(ToolResult, declared)
    except TypeError:
        return True


def _public_json(value: Any) -> Any:
    """Normalize typed leaves once, without silently stringifying keys or non-finite numbers."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json", by_alias=True)
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise ValueError("structured_content requires string keys")
        return {key: _public_json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_public_json(item) for item in value]
    if isinstance(value, Enum):
        return _public_json(value.value)
    if isinstance(value, (date, datetime_time)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int)) or (isinstance(value, float) and isfinite(value)):
        return value
    raise ValueError("structured_content must contain JSON-compatible values")


def _tool_output_schema(output_type: Any) -> Tuple[Dict[str, Any], Callable[[Any], List[str]]]:
    adapter = _return_type_adapter(output_type)
    if adapter is None:
        raise ValueError("output_schema must be a Pydantic model or TypedDict supported by Pydantic")
    return _compile_tool_output(adapter)


@lru_cache(maxsize=128)
def _compile_tool_output(adapter: Any) -> Tuple[Dict[str, Any], Callable[[Any], List[str]]]:
    """Compile the public contract once, with a check that lists where an object breaks it.

    The check does not rebuild the object. It names fields and rules, never values.
    """
    from pydantic.json_schema import GenerateJsonSchema

    class PublicOutputSchema(GenerateJsonSchema):
        def model_schema(self, schema: Any) -> Dict[str, Any]:
            # A subclass or raw dictionary can carry fields a public model
            # would discard on input. Reject them instead of publishing them.
            public = super().model_schema(schema)
            if "properties" in public:
                public.setdefault("additionalProperties", False)
            return public

    schema = adapter.json_schema(mode="serialization", schema_generator=PublicOutputSchema)
    if schema.get("type") != "object":
        raise ValueError("output_schema must describe a JSON object")
    try:
        from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
    except ImportError:
        # A bare SDK install has Pydantic but no MCP dependencies. Prefer
        # the original type for strict JSON validation (including dates and
        # NotRequired). Serialization-only aliases and excluded fields can
        # make the public shape different from the constructor's inputs.
        import json

        # Pydantic normally discards extra keys in nested models, but the
        # original payload is what we publish. Enforce the closed objects in
        # the public schema too, including models inside arrays and mappings.
        same_shape = adapter.json_schema(mode="validation", schema_generator=PublicOutputSchema) == schema
        validators = [adapter] if same_shape else []
        if not same_shape or any(d.get("additionalProperties") is False for d in schema.get("$defs", {}).values()):
            from pydantic import TypeAdapter

            from agno.utils.models.json_schema_model import json_schema_to_model

            validators.append(TypeAdapter(json_schema_to_model(schema)))

        def model_problems(payload: Any) -> List[str]:
            if schema.get("additionalProperties") is False:
                undeclared = sorted(payload.keys() - schema.get("properties", {}).keys())
                if undeclared:
                    return [f"undeclared fields {undeclared}"]
            data = json.dumps(payload)
            for validator in validators:
                try:
                    validator.validate_json(data, strict=True)
                except ValidationError as e:
                    # The type, not the message: a custom validator can put the input in its message.
                    return [
                        f"{'.'.join(map(str, error['loc'])) or '<root>'}: {error['type']}"
                        for error in e.errors(include_url=False, include_context=False, include_input=False)
                    ]
            return []

        return schema, model_problems

    schema_validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)

    def schema_problems(payload: Any) -> List[str]:
        problems = []
        for error in schema_validator.iter_errors(payload):
            if error.validator in ("required", "additionalProperties"):
                rule = error.message  # These two name fields only. Other messages quote the value.
            elif isinstance(error.validator_value, (str, int, float)):
                rule = f"does not satisfy {error.validator} {error.validator_value!r}"
            else:
                rule = f"does not satisfy {error.validator}"
            problems.append(f"{'.'.join(map(str, error.absolute_path)) or '<root>'}: {rule}")
        return problems

    return schema, schema_problems


def _declared_output_keys(payload: Mapping[str, Any], schema: Dict[str, Any]) -> bool:
    # TypedDict allows unknown keys. When scoring a success, reject extra
    # fields unless the tool explicitly declares an open result object.
    return (
        "properties" not in schema
        or bool(schema.get("additionalProperties"))
        or payload.keys() <= schema["properties"].keys()
    )


def _validated_tool_result(result: Any, output_type: Type[Any]) -> Tuple[ToolResult, bool]:
    """Return the safe result and whether its structured output meets the scoring contract."""
    if not isinstance(result, ToolResult):
        problems = [f"the tool returned {type(result).__name__}, not a ToolResult"]
    elif result.is_error:
        return result, False
    elif result.structured_content is None:
        problems = ["structured_content is missing"]
    else:
        schema, find_problems = _tool_output_schema(output_type)
        try:
            problems = find_problems(result.structured_content)
        except Exception as e:
            problems = [f"the check raised {type(e).__name__}"]
        if not problems:
            # TypedDict can accept extra keys at runtime. Keep that behavior while
            # withholding the stricter verdict for undeclared result fields.
            payload = result.structured_content
            return result, isinstance(payload, dict) and _declared_output_keys(payload, schema)
    shown = "; ".join(problems[:5]) + (f"; and {len(problems) - 5} more" if len(problems) > 5 else "")
    log_warning(f"Tool result does not match output_schema {getattr(output_type, '__name__', output_type)}: {shown}")
    return ToolResult(content="Tool structured_content does not match its output_schema.", is_error=True), False
