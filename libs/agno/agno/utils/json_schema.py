from enum import Enum
from typing import Annotated, Any, Dict, Literal, Optional, Union, get_args, get_origin

from pydantic import BaseModel

from agno.utils.log import logger


def is_origin_union_type(origin: Any) -> bool:
    import sys

    if sys.version_info.minor >= 10:
        from types import UnionType  # type: ignore

        return origin in [Union, UnionType]

    return origin is Union


def get_json_type_for_py_type(arg: str) -> str:
    """
    Get the JSON schema type for a given type.
    :param arg: The type to get the JSON schema type for.
    :return: The JSON schema type.
    """
    # log_info(f"Getting JSON type for: {arg}")
    if arg == "int":
        return "integer"
    elif arg in ("float", "complex", "Decimal"):
        return "number"
    elif arg in ("str", "string"):
        return "string"
    elif arg in ("bool", "boolean"):
        return "boolean"
    elif arg in ("NoneType", "None"):
        return "null"
    elif arg in ("list", "tuple", "set", "frozenset"):
        return "array"
    elif arg in ("dict", "mapping"):
        return "object"

    # If the type is not recognized, return "object"
    return "object"


def inline_pydantic_schema(schema: Dict[str, Any]) -> Dict[str, Any]:
    """
    Recursively inline Pydantic model schemas by replacing $ref with actual schema.

    Handles self-referential models: a $ref whose definition is already being
    inlined on the current path becomes a plain object stub carrying the model
    name in its description, so recursive schemas (for example a workflow step
    whose nested steps are steps) stay finite and JSON-serializable instead of
    turning into a Python-level cycle.
    """
    if not isinstance(schema, dict):
        return schema

    definitions = schema.pop("$defs", {})

    def process_schema(s: Dict[str, Any], active_refs: frozenset) -> Any:
        if isinstance(s, list):
            return [process_schema(item, active_refs) for item in s]
        if not isinstance(s, dict):
            return s

        if "$ref" in s:
            ref = s["$ref"]
            if not ref.startswith("#/$defs/"):
                return {"type": "object"}
            def_name = ref.split("/")[-1]
            if def_name in active_refs:
                return {
                    "type": "object",
                    "description": f"A nested {def_name} object of this same shape.",
                }
            definition = definitions.get(def_name)
            if definition is None:
                return {"type": "object"}
            return process_schema(definition, active_refs | {def_name})

        result = dict(s)
        for key in ("items", "additionalProperties", "propertyNames"):
            if key in result:
                result[key] = process_schema(result[key], active_refs)
        if "properties" in result:
            result["properties"] = {
                name: process_schema(prop, active_refs) for name, prop in result["properties"].items()
            }
        for key in ("anyOf", "allOf", "oneOf"):
            if key in result:
                result[key] = [process_schema(sub, active_refs) for sub in result[key]]
        result.pop("$defs", None)
        return result

    return process_schema(schema, frozenset())


def get_json_schema_for_arg(type_hint: Any) -> Optional[Dict[str, Any]]:
    # log_info(f"Getting JSON schema for arg: {t}")
    type_args = get_args(type_hint)
    # log_info(f"Type args: {type_args}")
    type_origin = get_origin(type_hint)
    # log_info(f"Type origin: {type_origin}")
    if type_origin is not None:
        if type_origin is Annotated:
            # Unwrap Annotated[T, ...] so dataclass Field-constrained fields and
            # include_extras type hints map to T instead of the empty-object stub.
            if not type_args:
                return None
            return get_json_schema_for_arg(type_args[0])
        if type_origin is Literal:
            # Handle Literal types - check all values to determine the appropriate JSON type
            # Order matters: check bool before int since bool is a subclass of int in Python
            if type_args:
                if all(isinstance(arg, str) for arg in type_args):
                    return {"type": "string", "enum": list(type_args)}
                elif all(isinstance(arg, bool) for arg in type_args):
                    return {"type": "boolean", "enum": list(type_args)}
                elif all(isinstance(arg, int) and not isinstance(arg, bool) for arg in type_args):
                    return {"type": "integer", "enum": list(type_args)}
                elif all(isinstance(arg, (int, float)) and not isinstance(arg, bool) for arg in type_args):
                    # Mixed int/float or pure float - use "number" which covers both
                    return {"type": "number", "enum": list(type_args)}
                else:
                    # Fallback for mixed or other types - just provide enum without type
                    return {"enum": list(type_args)}
            return {"type": "string"}
        elif type_origin in (list, tuple, set, frozenset):
            json_schema_for_items = get_json_schema_for_arg(type_args[0]) if type_args else {"type": "string"}
            return {"type": "array", "items": json_schema_for_items}
        elif type_origin is dict:
            # Dict[K, V] with type args — use typed additionalProperties
            key_schema = get_json_schema_for_arg(type_args[0]) if type_args else {"type": "string"}
            value_schema = get_json_schema_for_arg(type_args[1]) if len(type_args) > 1 else {"type": "string"}
            return {"type": "object", "propertyNames": key_schema, "additionalProperties": value_schema}
        elif is_origin_union_type(type_origin):
            types = []
            for arg in type_args:
                try:
                    schema = get_json_schema_for_arg(arg)
                    if schema:
                        types.append(schema)
                except Exception:
                    continue
            return {"anyOf": types} if types else None

    if isinstance(type_hint, type) and issubclass(type_hint, Enum):
        enum_values = [member.value for member in type_hint]
        return {"type": "string", "enum": enum_values}

    if isinstance(type_hint, type) and issubclass(type_hint, BaseModel):
        # Get the schema and inline it
        schema = type_hint.model_json_schema()
        return inline_pydantic_schema(schema)  # type: ignore

    if hasattr(type_hint, "__dataclass_fields__"):
        # Convert dataclass to JSON schema
        properties = {}
        required = []

        for field_name, field in type_hint.__dataclass_fields__.items():
            field_type = field.type
            field_schema = get_json_schema_for_arg(field_type)

            if (
                field_schema
                and "anyOf" in field_schema
                and any(schema.get("type") == "null" for schema in field_schema["anyOf"])
            ):
                non_null_type = next(
                    (schema["type"] for schema in field_schema["anyOf"] if schema.get("type") not in (None, "null")),
                    None,
                )
                if non_null_type is not None:
                    field_schema["type"] = non_null_type
                    field_schema.pop("anyOf")
            else:
                required.append(field_name)

            if field_schema:
                properties[field_name] = field_schema

        arg_json_schema = {"type": "object", "properties": properties, "additionalProperties": False}

        if required:
            arg_json_schema["required"] = required
        return arg_json_schema

    # Bare dict means "arbitrary key-value pairs" — allow any properties
    if type_hint is dict:
        return {"type": "object", "additionalProperties": True}

    json_schema: Dict[str, Any] = {"type": get_json_type_for_py_type(type_hint.__name__)}
    if json_schema["type"] == "object":
        json_schema["properties"] = {}
        json_schema["additionalProperties"] = False
    return json_schema


def get_json_schema(
    type_hints: Dict[str, Any], param_descriptions: Optional[Dict[str, str]] = None, strict: bool = False
) -> Dict[str, Any]:
    """Build a JSON schema for a function's parameters.

    Top-level optional parameters are unwrapped to the non-None type's schema
    for ``typing.Optional[T]``, PEP 604 ``T | None``, and ``Annotated``
    wrappers of either. Nested optionals (for example ``list[int | None]``)
    keep their ``anyOf`` branch with ``null``. When ``strict`` is true, the
    object schema sets ``additionalProperties`` to false.
    """
    json_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {},
    }
    if strict:
        json_schema["additionalProperties"] = False

    # We only include the fields in the type_hints dict
    for parameter_name, type_hint in type_hints.items():
        # log_info(f"Parsing arg: {k} | {v}")
        if parameter_name == "return":
            continue

        try:
            # Unwrap Annotated[T, ...] first so Annotated[int | None, ...] and
            # Annotated[Optional[int], ...] also go through the optional path.
            type_origin = get_origin(type_hint)
            type_args = get_args(type_hint)
            if type_origin is Annotated and type_args:
                type_hint = type_args[0]
                type_origin = get_origin(type_hint)
                type_args = get_args(type_hint)

            # Check if type is Optional (typing.Union or PEP 604 UnionType with NoneType)
            is_optional = (
                is_origin_union_type(type_origin)
                and len(type_args) == 2
                and any(arg is type(None) for arg in type_args)
            )

            # Get the actual type if it's Optional
            if is_optional:
                type_hint = next(arg for arg in type_args if arg is not type(None))

            if type_hint:
                arg_json_schema = get_json_schema_for_arg(type_hint)
            else:
                arg_json_schema = {}

            if arg_json_schema is not None:
                # Add description
                if param_descriptions and parameter_name in param_descriptions and param_descriptions[parameter_name]:
                    arg_json_schema["description"] = param_descriptions[parameter_name]

                json_schema["properties"][parameter_name] = arg_json_schema

            else:
                logger.warning(f"Could not parse argument {parameter_name} of type {type_hint}")
        except Exception:
            logger.exception(f"Error processing argument {parameter_name}")
            continue

    return json_schema
