import json
import re
from typing import Type, Union

from pydantic import BaseModel

from agno.utils.log import log_warning


def escape_xml_closing_tags(text: str, *tag_names: str) -> str:
    """Escape closing XML framing tags in untrusted text so interpolated content
    cannot prematurely terminate its enclosing prompt delimiter.

    Only matching closing tags (case-insensitive, allowing interior whitespace)
    are replaced with ``&lt;/...&gt;`` so normal prose, JSON, and unrelated
    markup remain unchanged.
    """
    if not text or not tag_names or "</" not in text:
        return text

    alternatives = [r"\s+".join(re.escape(part) for part in tag.split()) for tag in tag_names if tag.strip()]
    if not alternatives:
        return text

    pattern = "|".join(alternatives)
    return re.sub(
        rf"</(\s*(?:{pattern})\s*)>",
        lambda m: f"&lt;/{m.group(1)}&gt;",
        text,
        flags=re.IGNORECASE,
    )


def get_json_output_prompt(output_schema: Union[str, list, dict, BaseModel]) -> str:
    """Return the JSON output prompt for the Agent.

    This is added to the system prompt when the output_schema is set and structured_outputs is False.
    """

    json_output_prompt = "Provide your output as a JSON containing the following fields:"
    if output_schema is not None:
        if isinstance(output_schema, str):
            json_output_prompt += "\n<json_fields>"
            json_output_prompt += f"\n{output_schema}"
            json_output_prompt += "\n</json_fields>"
        elif isinstance(output_schema, list):
            json_output_prompt += "\n<json_fields>"
            json_output_prompt += f"\n{json.dumps(output_schema, ensure_ascii=False)}"
            json_output_prompt += "\n</json_fields>"
        elif isinstance(output_schema, dict):
            json_output_prompt += "\n<json_fields>"
            json_output_prompt += f"\n{json.dumps(output_schema, ensure_ascii=False)}"
            json_output_prompt += "\n</json_fields>"
        elif (isinstance(output_schema, type) and issubclass(output_schema, BaseModel)) or isinstance(
            output_schema, BaseModel
        ):
            json_schema = output_schema.model_json_schema()
            if json_schema is not None:
                response_model_properties = {}
                json_schema_properties = json_schema.get("properties")
                if json_schema_properties is not None:
                    for field_name, field_properties in json_schema_properties.items():
                        formatted_field_properties = {
                            prop_name: prop_value
                            for prop_name, prop_value in field_properties.items()
                            if prop_name != "title"
                        }
                        # Handle enum references
                        if "allOf" in formatted_field_properties:
                            ref = formatted_field_properties["allOf"][0].get("$ref", "")
                            if ref.startswith("#/$defs/"):
                                enum_name = ref.split("/")[-1]
                                formatted_field_properties["enum_type"] = enum_name

                        response_model_properties[field_name] = formatted_field_properties

                json_schema_defs = json_schema.get("$defs")
                if json_schema_defs is not None:
                    response_model_properties["$defs"] = {}
                    for def_name, def_properties in json_schema_defs.items():
                        # Handle both regular object definitions and enums
                        if "enum" in def_properties:
                            # Pydantic sets no type for an enum whose values mix JSON types
                            enum_def = {"type": def_properties["type"]} if "type" in def_properties else {}
                            enum_def["enum"] = def_properties["enum"]
                            enum_def["description"] = def_properties.get("description", "")
                            response_model_properties["$defs"][def_name] = enum_def
                        else:
                            # This is a regular object definition
                            def_fields = def_properties.get("properties")
                            formatted_def_properties = {}
                            if def_fields is not None:
                                for field_name, field_properties in def_fields.items():
                                    formatted_field_properties = {
                                        prop_name: prop_value
                                        for prop_name, prop_value in field_properties.items()
                                        if prop_name != "title"
                                    }
                                    formatted_def_properties[field_name] = formatted_field_properties
                            if len(formatted_def_properties) > 0:
                                response_model_properties["$defs"][def_name] = formatted_def_properties

                if len(response_model_properties) > 0:
                    json_output_prompt += "\n<json_fields>"
                    json_output_prompt += f"\n{json.dumps([key for key in response_model_properties.keys() if key != '$defs'], ensure_ascii=False)}"
                    json_output_prompt += "\n</json_fields>"
                    json_output_prompt += "\n\nHere are the properties for each field:"
                    json_output_prompt += "\n<json_field_properties>"
                    json_output_prompt += f"\n{json.dumps(response_model_properties, indent=2, ensure_ascii=False)}"
                    json_output_prompt += "\n</json_field_properties>"
        else:
            log_warning(f"Could not build json schema for {output_schema}")
    else:
        json_output_prompt += "Provide the output as JSON."

    json_output_prompt += "\nStart your response with `{` and end it with `}`."
    json_output_prompt += "\nYour output will be passed to json.loads() to convert it to a Python object."
    json_output_prompt += "\nMake sure it only contains valid JSON."
    return json_output_prompt


def get_response_model_format_prompt(output_schema: Type[BaseModel]) -> str:
    """Return the format prompt for the response model."""

    message = "Make sure your response is a valid string (NOT JSON) that mentions the following topics:"

    # Extract field names and descriptions
    for field_name, field_info in output_schema.model_fields.items():
        description = field_info.description or ""
        if description:
            message += f"\n- {field_name}: {description}"
        else:
            message += f"\n- {field_name}"

    return message
