"""JSON serialization utilities for handling datetime and enum objects."""

import json
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel


def json_serializer(obj: Any) -> Any:
    """Custom JSON serializer for objects not serializable by default json module.

    Handles:
    - datetime, date, time objects -> ISO format strings
    - Enum objects -> their values (or names if values are not JSON-serializable)
    - All other objects -> string representation

    Args:
        obj: Object to serialize

    Returns:
        JSON-serializable representation of the object
    """
    # Datetime like
    if isinstance(obj, (datetime, date, time)):
        return obj.isoformat()

    # Enums
    if isinstance(obj, Enum):
        v = obj.value
        return v if isinstance(v, (str, int, float, bool, type(None))) else obj.name

    # Fallback to string
    return str(obj)


def to_json_types(value: Any) -> Any:
    """Convert a value to plain JSON types, serializing what JSON cannot hold with json_serializer."""
    return json.loads(json.dumps(value, default=json_serializer))


def to_json_safe_input(value: Any) -> Any:
    """Convert a run input to a form the JSON columns of a database can store.

    A run that holds a value json.dumps rejects is dropped by the database when it is saved,
    while the run itself still reports that it completed. This converts the values an input
    commonly carries and JSON cannot hold:
    - Pydantic models -> dicts dumped in JSON mode (Decimal, datetime, UUID and Enum fields become JSON types)
    - Decimal -> its string form, which keeps every digit; a float would not
    - tuples -> lists

    Models and Decimals are converted wherever they sit inside dicts, lists and tuples. Every
    other value is returned as is, so strings and plain JSON inputs come back equal to what went in.

    Args:
        value: The input of a run

    Returns:
        The input with models and Decimals converted
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, BaseModel):
        try:
            return value.model_dump(exclude_none=True, mode="json")
        except Exception:
            # A model with a field Pydantic cannot serialize to JSON still has to produce a dict.
            return value.model_dump(exclude_none=True)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: to_json_safe_input(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json_safe_input(item) for item in value]
    return value
