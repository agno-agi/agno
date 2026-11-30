import copy
from pathlib import Path
from typing import AbstractSet, Any, Dict, List, Optional, Sequence, Union

from agno.media import Image
from agno.utils.log import logger
from agno.utils.media import resolve_image_mime_type


def _process_bytes_image(
    image: bytes, mime_type: Optional[str] = None, image_format: Optional[str] = None
) -> Dict[str, Any]:
    """Process bytes image data."""
    import base64

    base64_image = base64.b64encode(image).decode("utf-8")
    resolved_mime = resolve_image_mime_type(mime_type=mime_type, image_format=image_format, image_bytes=image)
    image_url = f"data:{resolved_mime};base64,{base64_image}"
    return {"type": "input_image", "image_url": image_url}


def _process_image_path(
    image_path: Union[Path, str], mime_type: Optional[str] = None, image_format: Optional[str] = None
) -> Dict[str, Any]:
    """Process image from file path."""
    import base64

    path = image_path if isinstance(image_path, Path) else Path(image_path)
    if not path.exists():
        raise FileNotFoundError(f"Image file not found: {image_path}")

    with open(path, "rb") as image_file:
        image_data = image_file.read()

    base64_image = base64.b64encode(image_data).decode("utf-8")
    resolved_mime = resolve_image_mime_type(
        mime_type=mime_type, image_format=image_format, file_path=path, image_bytes=image_data
    )
    image_url = f"data:{resolved_mime};base64,{base64_image}"
    return {"type": "input_image", "image_url": image_url}


def _process_image_url(image_url: str) -> Dict[str, Any]:
    """Process image (base64 or URL)."""
    if image_url.startswith("data:image") or image_url.startswith(("http://", "https://")):
        return {"type": "input_image", "image_url": image_url}
    else:
        raise ValueError("Image URL must start with 'data:image' or 'http(s)://'.")


def _process_image(image: Image) -> Optional[Dict[str, Any]]:
    """Process an image based on the format."""
    if image.url is not None:
        image_payload = _process_image_url(image.url)

    elif image.filepath is not None:
        image_payload = _process_image_path(image.filepath, mime_type=image.mime_type, image_format=image.format)

    elif image.content is not None:
        image_payload = _process_bytes_image(image.content, mime_type=image.mime_type, image_format=image.format)

    else:
        logger.warning(f"Unsupported image format: {image}")
        return None

    # Responses API puts detail at top level, not nested under image_url like Chat API
    if image_payload and image.detail:
        image_payload["detail"] = image.detail

    return image_payload


def images_to_message(images: Sequence[Image]) -> List[Dict[str, Any]]:
    """
    Add images to a message for the model. By default, we use the OpenAI image format but other Models
    can override this method to use a different image format.

    Args:
        images: Sequence of images in various formats:
            - str: base64 encoded image, URL, or file path
            - Dict: pre-formatted image data
            - bytes: raw image data

    Returns:
        Message content with images added in the format expected by the model
    """

    # Create a default message content with text
    image_messages: List[Dict[str, Any]] = []

    # Add images to the message content
    for image in images:
        try:
            image_data = _process_image(image)
            if image_data:
                image_messages.append(image_data)
        except Exception:
            logger.exception("Failed to process image")
            continue

    return image_messages


# Values under these keywords are data, not schemas
_DATA_KEYWORDS = frozenset({"default", "examples", "example", "const", "enum"})
# Values under these keywords map names to schemas
_SCHEMA_MAPS = frozenset({"properties", "patternProperties", "$defs", "definitions", "dependentSchemas"})
# Keywords that describe a value without constraining it
_ANNOTATIONS = frozenset(
    {"title", "description", "examples", "default", "deprecated", "readOnly", "writeOnly", "$comment"}
)
# Bounds where requiring both sides means keeping the tighter one
_LOWER_BOUNDS = frozenset({"minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties"})
_UPPER_BOUNDS = frozenset({"maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties"})
# Keywords whose meaning depends on sibling keywords in ways a merge cannot keep
_UNMERGEABLE = frozenset(
    {
        "patternProperties",
        "unevaluatedProperties",
        "propertyNames",
        "dependentSchemas",
        "dependentRequired",
        "prefixItems",
        "unevaluatedItems",
        "contains",
        "minContains",
        "maxContains",
        "if",
        "then",
        "else",
    }
)


class _Unmergeable(Exception):
    pass


def _ref_siblings(schema: dict) -> List[str]:
    """Keywords beside a $ref; $defs and definitions hold the referenced schemas and may stay."""
    if not isinstance(schema.get("$ref"), str):
        return []
    return [key for key in schema if not key.startswith("$") and key != "definitions"]


def _local_definition(root: dict, ref: str) -> Optional[dict]:
    for container in ("$defs", "definitions"):
        prefix = f"#/{container}/"
        if ref.startswith(prefix):
            definitions = root.get(container)
            target = definitions.get(ref[len(prefix) :]) if isinstance(definitions, dict) else None
            return target if isinstance(target, dict) else None
    return None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _conjoin_types(base: Any, extra: Any) -> Any:
    """The types both sides allow, or False when there are none; an integer is also a number."""
    left = set(base) if isinstance(base, list) else {base}
    right = set(extra) if isinstance(extra, list) else {extra}
    both = left & right
    if ("number" in left and "integer" in right) or ("integer" in left and "number" in right):
        both.add("integer")
    if not both:
        return False
    return next(iter(both)) if len(both) == 1 else sorted(both)


def _conjoin_objects(merged: dict, base: dict, extra: dict, root: dict) -> None:
    """Merge property maps; a name one side leaves out is held to that side's additionalProperties."""
    base_properties, extra_properties = base.get("properties", {}), extra.get("properties", {})
    base_rest, extra_rest = base.get("additionalProperties", True), extra.get("additionalProperties", True)
    properties = {}
    forbidden = set()
    for name in [*base_properties, *(name for name in extra_properties if name not in base_properties)]:
        value = _conjoin(base_properties.get(name, base_rest), extra_properties.get(name, extra_rest), root)
        if value is False:
            forbidden.add(name)
        else:
            properties[name] = value
    if forbidden & {*base.get("required", []), *extra.get("required", [])}:
        raise _Unmergeable
    if properties or "properties" in base or "properties" in extra:
        merged["properties"] = properties
    rest = _conjoin(base_rest, extra_rest, root)
    if rest is not True:
        merged["additionalProperties"] = rest


def _conjoin(base: Any, extra: Any, root: dict, wrap: bool = True, seen: AbstractSet[str] = frozenset()) -> Any:
    """
    A schema that requires both base and extra, since OpenAI rejects allOf. Objects merge field by field
    so the strict sanitizer can close them once; a conflict that cannot merge goes beside a single-item anyOf.
    """
    if extra is True or extra == {}:
        return base
    if base is True or base == {}:
        return extra
    if base is False or extra is False:
        return False
    if not isinstance(base, dict) or not isinstance(extra, dict):
        raise _Unmergeable
    constraints = [key for key in extra if key not in _ANNOTATIONS]
    if not constraints:
        return {**base, **extra}
    seen = set(seen)
    while isinstance(base, dict) and isinstance(base.get("$ref"), str):
        ref = base["$ref"]
        target = _local_definition(root, ref)
        if target is None or ref in seen:
            raise _Unmergeable
        seen.add(ref)
        siblings = {key: value for key, value in base.items() if key != "$ref"}
        base = _conjoin(copy.deepcopy(target), siblings, root, wrap=wrap, seen=seen)
    if base is False:
        return False
    if not isinstance(base, dict) or any(key in _UNMERGEABLE for key in [*base, *constraints]):
        raise _Unmergeable

    merged = dict(base)
    if any(key in schema for key in ("properties", "additionalProperties") for schema in (base, extra)):
        _conjoin_objects(merged, base, extra, root)
    outside = {}
    for key in constraints:
        value, current = extra[key], base.get(key)
        if key in ("properties", "additionalProperties") or (key in base and current == value):
            continue
        if key not in base:
            merged[key] = value
        elif key == "type":
            merged[key] = _conjoin_types(current, value)
            if merged[key] is False:
                return False
        elif key == "required" and isinstance(current, list) and isinstance(value, list):
            merged[key] = current + [name for name in value if name not in current]
        elif key in _LOWER_BOUNDS and _is_number(current) and _is_number(value):
            merged[key] = max(current, value)
        elif key in _UPPER_BOUNDS and _is_number(current) and _is_number(value):
            merged[key] = min(current, value)
        elif key == "items":
            merged[key] = _conjoin(current, value, root)
        elif key == "anyOf" and isinstance(current, list) and isinstance(value, list):
            options = [_conjoin(left, right, root) for left in current for right in value]
            merged[key] = [option for option in options if option is not False]
            if not merged[key]:
                return False
        else:
            outside[key] = value
    merged.update({key: value for key, value in extra.items() if key in _ANNOTATIONS})
    if not outside:
        return merged
    if not wrap:
        raise _Unmergeable
    return {"anyOf": [merged], **outside}


def sanitize_response_schema(schema: dict):
    """
    Recursively sanitize a Pydantic-generated JSON schema to comply with OpenAI's response_format rules:

    - Sets "additionalProperties": false for all object types to disallow extra fields,
      EXCEPT when additionalProperties is already defined with a schema (Dict types).
    - Removes "default": null from optional fields.
    - Ensures that all fields defined in "properties" are listed in "required",
      making every property explicitly required as per OpenAI's expectations,
      EXCEPT for Dict fields which should not be in the required array.
    - Moves a "$ref" that has sibling keywords (title, description, examples, default)
      into a single-item "anyOf", since OpenAI rejects any keyword beside "$ref" but
      accepts them beside "anyOf".
    - A root "$ref" with sibling keywords (a RootModel) is replaced by its local definition
      merged with those siblings, since the root must be an object schema. The merge keeps
      what both sides require; when it cannot, the root "$ref" is left for OpenAI to report.
    - Leaves values under "default", "examples", "const" and "enum" untouched: they are data.
    """
    # Follow a chain of root refs (a RootModel of a RootModel) to the object; seen stops a cycle
    seen = set()
    while isinstance(schema, dict) and _ref_siblings(schema) and schema["$ref"] not in seen:
        seen.add(schema["$ref"])
        definition = _local_definition(schema, schema["$ref"])
        if definition is None:
            break
        siblings = {key: schema[key] for key in _ref_siblings(schema)}
        try:
            merged = _conjoin(copy.deepcopy(definition), siblings, schema, wrap=False)
        except _Unmergeable:
            break
        if not isinstance(merged, dict):
            break
        for key in ["$ref", *siblings]:
            schema.pop(key)
        schema.update(merged)
    # An anyOf root is never valid, so an unresolved root $ref is left for OpenAI to report
    _sanitize_schema_node(schema, wrap_ref=False)


def _sanitize_schema_node(schema: Any, wrap_ref: bool = True) -> None:
    if isinstance(schema, dict):
        # Enforce additionalProperties: false for object types, but preserve Dict schemas
        if schema.get("type") == "object":
            # Only set additionalProperties to False if it's not already defined with a schema
            # This preserves Dict[str, T] fields which need additionalProperties to define value types
            if "additionalProperties" not in schema:
                schema["additionalProperties"] = False
            elif schema.get("additionalProperties") is True:
                # Convert True to False for strict mode, but preserve schema objects
                schema["additionalProperties"] = False

            # Ensure all properties are required, EXCEPT Dict fields
            if "properties" in schema:
                from agno.utils.models.schema_utils import is_dict_field

                required_fields = []
                for prop_name, prop_schema in schema["properties"].items():
                    # Use the utility function to check if this is a Dict field
                    if not is_dict_field(prop_schema):
                        required_fields.append(prop_name)

                schema["required"] = required_fields

        # Remove only default: null
        if "default" in schema and schema["default"] is None:
            schema.pop("default")

        if wrap_ref and _ref_siblings(schema) and "anyOf" not in schema:
            schema["anyOf"] = [{"$ref": schema.pop("$ref")}]

        for key, value in schema.items():
            if key in _DATA_KEYWORDS:
                continue
            if key in _SCHEMA_MAPS and isinstance(value, dict):
                for subschema in value.values():
                    _sanitize_schema_node(subschema)
            else:
                _sanitize_schema_node(value)

    elif isinstance(schema, list):
        for item in schema:
            _sanitize_schema_node(item)
