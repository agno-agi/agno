"""Request models and last-user-message extraction for AI SDK UI messages."""

import base64
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional, Tuple
from urllib.parse import unquote_to_bytes, urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agno.media import File, Image


class UIMessagePart(BaseModel):
    # Preserve tool/data parts without interpreting them as user input.
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    type: str
    text: Optional[str] = None
    url: Optional[str] = None
    media_type: Optional[str] = Field(default=None, alias="mediaType")
    filename: Optional[str] = None

    @model_validator(mode="after")
    def validate_part(self) -> "UIMessagePart":
        if self.type == "text" and self.text is None:
            raise ValueError("Text parts require text")
        if self.type == "file":
            if not self.url or not self.media_type:
                raise ValueError("File parts require url and mediaType")
            if self.url.startswith("data:"):
                _decode_data_url(self.url)
            else:
                parsed = urlsplit(self.url)
                if parsed.scheme not in ("http", "https") or not parsed.netloc:
                    raise ValueError("File URLs must use data, http or https")
        return self


class UIMessage(BaseModel):
    id: str
    role: Literal["system", "user", "assistant"]
    parts: List[UIMessagePart]


class ChatRequest(BaseModel):
    """Stock useChat body, with optional Agno run context fields."""

    id: str = Field(min_length=1)
    messages: List[UIMessage] = Field(min_length=1)
    trigger: Optional[Literal["submit-message", "regenerate-message"]] = None
    user_id: Optional[str] = None
    session_state: Optional[Dict[str, Any]] = None
    dependencies: Optional[Dict[str, Any]] = None


def _decode_data_url(url: str) -> bytes:
    """Decode inline media without opening URLs or fetching remote resources."""
    header, separator, data = url.partition(",")
    if not separator:
        raise ValueError("Invalid data URL")
    try:
        encoded = unquote_to_bytes(data)
        return base64.b64decode(encoded, validate=True) if header.endswith(";base64") else encoded
    except ValueError as exc:
        raise ValueError("Invalid base64 data URL") from exc


def extract_user_input(messages: List[UIMessage]) -> Tuple[str, List[Image], List[File]]:
    """Extract text and attachments from only the last user message."""
    images: List[Image] = []
    files: List[File] = []
    for message in reversed(messages):
        if message.role != "user":
            continue
        text = []
        for part in message.parts:
            if part.type == "text":
                text.append(part.text or "")
            elif part.type == "file" and part.url:
                content = _decode_data_url(part.url) if part.url.startswith("data:") else None
                url = None if content is not None else part.url
                mime = part.media_type
                if mime and mime.startswith("image/"):
                    images.append(Image(url=url, content=content, mime_type=mime))
                else:
                    safe_mime = mime if mime in File.valid_mime_types() else None
                    files.append(File(url=url, content=content, mime_type=safe_mime, filename=part.filename))
        return "\n".join(text), images, files
    return "", images, files


@dataclass
class ToolResult:
    """A completed UI tool part accepted by the shared continuation flow."""

    tool_call_id: str
    content: str
    error: Optional[str] = None


def extract_tool_results(messages: List[UIMessage]) -> List[ToolResult]:
    """Read completed tools from the trailing assistant message only."""
    if not messages or messages[-1].role != "assistant":
        return []
    results = []
    for part in messages[-1].parts:
        if part.type != "dynamic-tool" and not part.type.startswith("tool-"):
            continue
        data = part.model_dump()
        if data.get("state") not in ("output-available", "output-error"):
            continue
        call_id = data.get("toolCallId")
        if not isinstance(call_id, str) or not call_id:
            raise ValueError("Completed tool parts require toolCallId")
        if data["state"] == "output-available" and "output" not in data:
            raise ValueError("Completed tool parts require output")
        if data["state"] == "output-error" and not isinstance(data.get("errorText"), str):
            raise ValueError("Failed tool parts require errorText")
        output = data.get("output")
        results.append(
            ToolResult(
                tool_call_id=call_id,
                content=output if isinstance(output, str) else json.dumps(output),
                error=(data.get("errorText") or "Tool execution failed") if data["state"] == "output-error" else None,
            )
        )
    return results
