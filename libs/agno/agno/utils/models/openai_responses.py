import copy
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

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
# Keywords whose meaning depends on other keywords in the same schema
_INTERACTING = frozenset(
    {
        "properties",
        "patternProperties",
        "additionalProperties",
        "unevaluatedProperties",
        "items",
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


def _conjoin(base: Any, extra: Any) -> Any:
    """A schema that requires both base and extra, using a single-item anyOf since OpenAI rejects allOf."""
    if extra is True:
        return base
    if not isinstance(base, dict) or not isinstance(extra, dict):
        return extra
    constraints = {key for key in extra if key not in _ANNOTATIONS}
    if not constraints & base.keys() and not (constraints & _INTERACTING and base.keys() & _INTERACTING):
        return {**base, **extra}
    if "anyOf" not in extra:
        return {"anyOf": [base], **extra}
    rest = {key: value for key, value in extra.items() if key != "anyOf"}
    return {"anyOf": [_conjoin(base, option) for option in extra["anyOf"]], **rest}


def _conflicts(root: dict, definition: dict) -> bool:
    """True when the root and definition set the same constraint to different values, which merging cannot keep."""
    return any(
        key not in _ANNOTATIONS and key not in ("$ref", "properties", "required") and key in root and root[key] != value
        for key, value in definition.items()
    )


def _merge_definition(root: dict, definition: dict) -> None:
    """Merge a definition into the root; keywords beside a $ref apply on top of it, so neither side's fields are lost."""
    for key, value in definition.items():
        current = root.get(key)
        if key == "properties" and isinstance(current, dict) and isinstance(value, dict):
            merged = dict(value)
            for name, extra in current.items():
                merged[name] = _conjoin(merged[name], extra) if name in merged else extra
            root[key] = merged
        elif key == "required" and isinstance(current, list) and isinstance(value, list):
            root[key] = value + [name for name in current if name not in value]
        else:
            root.setdefault(key, value)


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
    - A root "$ref" with sibling keywords (a RootModel) is replaced by its local definition,
      with the siblings kept on top, since the root must be an object schema. A property both
      sides constrain must satisfy both, so it becomes the definition's schema in a single-item
      "anyOf" with the root's constraints beside it.
    - Leaves values under "default", "examples", "const" and "enum" untouched: they are data.
    """
    # Follow a chain of root refs (a RootModel of a RootModel) to the object; seen stops a cycle
    seen = set()
    while isinstance(schema, dict) and _ref_siblings(schema) and schema["$ref"] not in seen:
        seen.add(schema["$ref"])
        definition = _local_definition(schema, schema["$ref"])
        if definition is None or _conflicts(schema, definition):
            break
        schema.pop("$ref")
        _merge_definition(schema, copy.deepcopy(definition))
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
