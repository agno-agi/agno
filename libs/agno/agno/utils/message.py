import json
from copy import deepcopy
from typing import Any, Dict, List, Optional, Sequence, Union

from pydantic import BaseModel

from agno.models.message import Message
from agno.utils.log import log_debug


def is_message_dict(data: Any) -> bool:
    """True when a dict validates as a chat Message. Any other dict is a payload of data."""
    if not isinstance(data, dict):
        return False
    try:
        Message.model_validate(data)
        return True
    except Exception:
        return False


def dict_to_json_content(data: Dict[str, Any]) -> str:
    """Serialize a dict of data to the JSON text a model reads as message content."""
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


def message_from_dict(data: Dict[str, Any], role: str = "user") -> Message:
    """Build the input Message for a dict.

    A dict that validates as a Message is used as one. A dict that does not is
    data, and is sent as JSON content under `role` so it still reaches the model.
    """
    try:
        return Message.model_validate(data)
    except Exception:
        return Message(role=role, content=dict_to_json_content(data))


def message_input_to_dict(message: Message) -> Dict[str, Any]:
    """Every field set on a run's input Message, with media content encoded as text."""
    data = message.model_dump(exclude_none=True)
    for field in ("images", "audio", "videos", "files", "image_output", "audio_output", "video_output", "file_output"):
        media = getattr(message, field)
        if not media:
            continue
        # Message.to_dict() is not used: it leaves out citations and extra fields.
        pairs = zip(media, data[field]) if isinstance(media, (list, tuple)) else [(media, data[field])]
        for item, dumped in pairs:
            encoded = item.to_dict()
            for key in ("content", "filepath"):
                dumped.pop(key, None)
                if key in encoded:
                    dumped[key] = encoded[key]
    return data


def copy_history_message(msg: Message) -> Message:
    """Copy a history message and tag the copy with from_history=True.

    Messages take a shallow copy: downstream consumers (tool-call filtering,
    compression, scrubbing, provider formatting) rebind attributes on the
    copy rather than mutating nested state, so the session's cached messages
    stay untouched. Deep-copying every message costs ~11us per message per
    turn, which compounds quadratically over a conversation.

    Two shapes keep the deep copy because their nested state can be written
    in place downstream: media-carrying messages (the media-offload refresh
    writes fresh URLs and downloaded bytes into the media objects), and
    messages whose content is a list of provider blocks (provider request
    builders may alias the same list).
    """
    if msg.images or msg.videos or msg.audio or msg.files or msg.audio_output or isinstance(msg.content, list):
        copied = deepcopy(msg)
        copied.from_history = True
        return copied
    return msg.model_copy(update={"from_history": True})


def safe_truncation_index(messages: Sequence[Message], requested_index: int) -> int:
    """Snap a requested truncation boundary DOWN to the nearest pair-safe index.

    A transcript records tool use as a batch: an ``assistant`` message that owns
    ``tool_calls=[{id: ...}, ...]`` followed by one ``tool``-role message per
    call, each carrying the matching ``tool_call_id``. Cutting ``messages[:k]``
    in the middle of such a batch leaves an assistant tool_call with no result,
    which most providers (OpenAI, Anthropic) reject with a 400.

    Returns the largest index ``b <= requested_index`` such that every assistant
    tool_call kept in ``messages[:b]`` has its result message also in
    ``messages[:b]``. When the requested boundary would split a batch, ``b`` is
    the index of the first offending assistant message, dropping that whole
    incomplete exchange. Boundaries produced by ``regenerate`` / ``last_user`` /
    ``end`` never land mid-batch, so this is a no-op for them.
    """
    if requested_index <= 0 or requested_index >= len(messages):
        return requested_index

    # Drop the first incomplete exchange and everything after it.
    unanswered = first_unanswered_tool_call_index(messages[:requested_index])
    return requested_index if unanswered is None else unanswered


def first_unanswered_tool_call_index(messages: Sequence[Message]) -> Optional[int]:
    """Index of the first message with a tool call that no later message in the list answers, or None."""
    # An id can be used again within a run: a result answers the nearest earlier open call with its id.
    open_calls: Dict[str, List[int]] = {}
    for idx, message in enumerate(messages):
        result_id = getattr(message, "tool_call_id", None)
        if result_id and open_calls.get(result_id):
            open_calls[result_id].pop()
        for tool_call in getattr(message, "tool_calls", None) or []:
            call_id = tool_call.get("id") if isinstance(tool_call, dict) else getattr(tool_call, "id", None)
            if call_id:
                open_calls.setdefault(call_id, []).append(idx)
    unanswered = [idx for indices in open_calls.values() for idx in indices]
    return min(unanswered) if unanswered else None


def normalize_tool_messages(messages: List[Message]) -> List[Message]:
    """
    Split combined tool result messages into individual canonical messages.

    Older Gemini sessions stored all tool results in a single Message with:
      role="tool", tool_call_id=None, content=[list],
      tool_calls=[{"tool_call_id": ..., "tool_name": ..., "content": ...}, ...]

    This function detects that format and expands each entry into a separate
    canonical Message(role="tool", tool_call_id=..., tool_name=..., content=...).

    Messages already in canonical format are passed through unchanged.
    """
    result: List[Message] = []
    for msg in messages:
        if msg.role == "tool" and msg.tool_call_id is None and msg.tool_calls and isinstance(msg.tool_calls, list):
            # Combined format — split into individual messages
            content_list = msg.content if isinstance(msg.content, list) else []
            for idx, tc in enumerate(msg.tool_calls):
                # Prefer original content from the list, fall back to tool_call content
                if idx < len(content_list):
                    tc_content = content_list[idx]
                else:
                    tc_content = tc.get("content", "")
                split_msg = Message(
                    role="tool",
                    tool_call_id=tc.get("tool_call_id"),
                    tool_name=tc.get("tool_name"),
                    content=tc_content,
                )
                if idx == 0 and msg.metrics is not None:
                    split_msg.metrics = msg.metrics
                result.append(split_msg)
        else:
            result.append(msg)
    return result


def filter_tool_calls(messages: List[Message], max_tool_calls: int) -> None:
    """
    Filter messages (in-place) to keep only the most recent N tool calls.

    Args:
        messages: List of messages to filter (modified in-place)
        max_tool_calls: Number of recent tool calls to keep
    """
    # Count total tool calls
    tool_call_count = sum(1 for m in messages if m.role == "tool")

    # No filtering needed
    if tool_call_count <= max_tool_calls:
        return

    # Collect tool_call_ids to keep (most recent N)
    tool_call_ids_list: List[str] = []
    for msg in reversed(messages):
        if msg.role == "tool" and len(tool_call_ids_list) < max_tool_calls:
            if msg.tool_call_id:
                tool_call_ids_list.append(msg.tool_call_id)

    tool_call_ids_to_keep: set[str] = set(tool_call_ids_list)

    # Filter messages in-place
    filtered_messages = []
    for msg in messages:
        if msg.role == "tool":
            # Keep only tool results in our window
            if msg.tool_call_id in tool_call_ids_to_keep:
                filtered_messages.append(msg)
        elif msg.role == "assistant" and msg.tool_calls:
            # Filter tool_calls within the assistant message
            # Use deepcopy to ensure complete isolation of the filtered message
            filtered_msg = deepcopy(msg)
            # Filter tool_calls
            if filtered_msg.tool_calls is not None:
                filtered_msg.tool_calls = [
                    tc for tc in filtered_msg.tool_calls if tc.get("id") in tool_call_ids_to_keep
                ]

            if filtered_msg.tool_calls:
                # Has tool_calls remaining, keep it
                filtered_messages.append(filtered_msg)
            # skip empty messages
            elif filtered_msg.content:
                filtered_msg.tool_calls = None
                filtered_messages.append(filtered_msg)
        else:
            filtered_messages.append(msg)

    messages[:] = filtered_messages

    # Log filtering information
    num_filtered = tool_call_count - len(tool_call_ids_to_keep)
    log_debug(f"Filtered {num_filtered} tool calls, kept {len(tool_call_ids_to_keep)}")


# ---------------------------------------------------------------------------
# Provider tool call ID configuration
# ---------------------------------------------------------------------------

# Each provider has different requirements for tool call IDs.
# Add new providers here as needed.
PROVIDER_TOOL_ID_CONFIG: Dict[str, Dict[str, Union[str, int, None]]] = {
    "openai_chat": {
        "prefix": "call_",
        "max_length": 40,
        "call_id_prefix": None,  # No separate call_id needed
    },
    "openai_responses": {
        "prefix": "fc_",
        "max_length": None,
        "call_id_prefix": "call_",  # Responses API requires a separate call_id with call_* prefix
    },
    "claude": {
        "prefix": "toolu_",
        "max_length": None,
        "call_id_prefix": None,
    },
    "gemini": {
        "prefix": None,  # Accepts any format — no reformatting needed
        "max_length": None,
        "call_id_prefix": None,
    },
    "mistral": {
        "prefix": "",  # Alphanumeric only, length 9 — reformat all foreign IDs
        "max_length": 9,
        "call_id_prefix": None,
    },
}


def reformat_tool_call_ids(messages: List[Message], provider: str) -> List[Message]:
    """
    Reformat tool call IDs to match a provider's requirements.

    Each provider has different ID prefix and length constraints (see PROVIDER_TOOL_ID_CONFIG).
    This function builds a mapping from foreign IDs to new IDs with the target prefix,
    then updates both assistant tool_calls[].id and tool result message tool_call_id
    consistently.

    For providers with a call_id_prefix (e.g. OpenAI Responses), also generates a matching
    call_id on each tool call.

    Args:
        messages: List of messages to process (returns new list, does not modify in-place).
        provider: Provider key from PROVIDER_TOOL_ID_CONFIG (e.g. "openai_chat", "openai_responses").
    """
    config = PROVIDER_TOOL_ID_CONFIG.get(provider)
    if config is None:
        return messages

    prefix: Optional[str] = config.get("prefix")  # type: ignore[assignment]
    if prefix is None:
        # Provider accepts any ID format — no reformatting needed
        return messages

    max_length: Optional[int] = config.get("max_length")  # type: ignore[assignment]
    call_id_prefix: Optional[str] = config.get("call_id_prefix")  # type: ignore[assignment]

    # Build old -> new ID mapping from assistant tool_calls.
    # Map both tc["id"] and tc["call_id"] to the same new ID so tool results
    # referencing either value get remapped correctly.
    id_map: Dict[str, str] = {}
    call_id_map: Dict[str, str] = {}
    counter = 0
    for msg in messages:
        if msg.role == "assistant" and msg.tool_calls:
            for tc in msg.tool_calls:
                old_id = tc.get("id")
                if not (old_id and isinstance(old_id, str)):
                    continue

                # Reformat if wrong prefix, exceeds max length, or has invalid chars
                needs_reformat = not old_id.startswith(prefix)
                if not needs_reformat and max_length and len(old_id) > max_length:
                    needs_reformat = True
                # When prefix is "" (e.g. Mistral), also reformat if ID contains non-alphanumeric chars
                if not needs_reformat and prefix == "" and not old_id.isalnum():
                    needs_reformat = True

                if needs_reformat and old_id not in id_map:
                    # Generate ID with enough hex digits to fill max_length (or 8 by default)
                    prefix_len = len(prefix) if isinstance(prefix, str) else 0
                    id_digits = (max_length - prefix_len) if max_length else 8
                    new_id = f"{prefix}{counter:0{id_digits}x}"
                    id_map[old_id] = new_id

                    # Also map call_id -> new_id so tool results using call_id are found
                    existing_call_id = tc.get("call_id")
                    if existing_call_id and isinstance(existing_call_id, str) and existing_call_id != old_id:
                        id_map[existing_call_id] = new_id

                    # Generate a matching call_id if the provider requires one
                    if call_id_prefix:
                        if (
                            existing_call_id
                            and isinstance(existing_call_id, str)
                            and existing_call_id.startswith(call_id_prefix)
                        ):
                            call_id_map[old_id] = existing_call_id
                        else:
                            call_id_map[old_id] = f"{call_id_prefix}{counter:08x}"

                    counter += 1

    # No remapping needed
    if not id_map:
        return messages

    # Apply the mapping
    result: List[Message] = []
    for msg in messages:
        if msg.role == "assistant" and msg.tool_calls:
            msg_copy = msg.model_copy(deep=True)
            if msg_copy.tool_calls:
                for tc in msg_copy.tool_calls:
                    old_id = tc.get("id")
                    if old_id and old_id in id_map:
                        tc["id"] = id_map[old_id]
                        if call_id_prefix:
                            tc["call_id"] = call_id_map.get(old_id, id_map[old_id])
            # Also rewrite provider_data["reasoning_details"][i].id with the
            # same id_map. Gemini 3.x (reached via OpenRouter) emits a
            # `reasoning_details` array where each entry carries the
            # encrypted reasoning blob plus an `id` field that references
            # the corresponding tool_call. On the next turn Gemini validates
            # this cross-reference server-side; if the tool_call id has been
            # rewritten here but the reasoning_details id still points at
            # the *original* tool_call id, Gemini sees an orphaned signature
            # and returns either an empty body or
            # `native_finish_reason: "MALFORMED_FUNCTION_CALL"`. Reapplying
            # the same map keeps the link consistent without touching the
            # encrypted `data` blob.
            if msg_copy.provider_data:
                rd_list = msg_copy.provider_data.get("reasoning_details")
                if isinstance(rd_list, list):
                    for entry in rd_list:
                        if isinstance(entry, dict):
                            entry_id = entry.get("id")
                            if entry_id and entry_id in id_map:
                                entry["id"] = id_map[entry_id]
            result.append(msg_copy)
        elif msg.role == "tool" and msg.tool_call_id and msg.tool_call_id in id_map:
            msg_copy = msg.model_copy(deep=True)
            msg_copy.tool_call_id = id_map[msg.tool_call_id]
            result.append(msg_copy)
        else:
            result.append(msg)
    return result


def get_text_from_message(message: Union[List, Dict, str, Message, BaseModel]) -> str:
    """Return the user texts from the message"""
    import json

    if isinstance(message, str):
        return message
    if isinstance(message, BaseModel):
        return message.model_dump_json(indent=2, exclude_none=True)
    if isinstance(message, list):
        text_messages = []
        if len(message) == 0:
            return ""

        # Check if it's a list of Message objects
        if isinstance(message[0], Message):
            for m in message:
                if isinstance(m, Message) and m.role == "user" and m.content is not None:
                    # Recursively extract text from the message content
                    content_text = get_text_from_message(m.content)
                    if content_text:
                        text_messages.append(content_text)
        elif "type" in message[0]:
            for m in message:
                m_type = m.get("type")
                if m_type is not None and isinstance(m_type, str):
                    m_value = m.get(m_type)
                    if m_value is not None and isinstance(m_value, str):
                        if m_type == "text":
                            text_messages.append(m_value)
                        # if m_type == "image_url":
                        #     text_messages.append(f"Image: {m_value}")
                        # else:
                        #     text_messages.append(f"{m_type}: {m_value}")
        elif "role" in message[0]:
            for m in message:
                m_role = m.get("role")
                if m_role is not None and isinstance(m_role, str):
                    m_content = m.get("content")
                    if m_content is not None and isinstance(m_content, str):
                        if m_role == "user":
                            text_messages.append(m_content)
        if len(text_messages) > 0:
            return "\n".join(text_messages)
    if isinstance(message, dict):
        if "content" in message:
            return get_text_from_message(message["content"])
        else:
            return json.dumps(message, indent=2, ensure_ascii=False)
    if isinstance(message, Message) and message.content is not None:
        return get_text_from_message(message.content)
    return ""


def get_conversation_text(messages: Sequence[Message]) -> str:
    """Convert messages to a plain-text conversation transcript.

    Keeps only user/assistant/model roles, extracts text content
    (dropping tool_calls and other metadata), and normalizes labels.
    """
    parts = []
    for msg in messages:
        if msg.role == "user":
            content = msg.get_content_string() if hasattr(msg, "get_content_string") else str(msg.content)
            if content and content.strip():
                parts.append(f"User: {content}")
        elif msg.role in ("assistant", "model"):
            content = msg.get_content_string() if hasattr(msg, "get_content_string") else str(msg.content)
            if content and content.strip():
                parts.append(f"Assistant: {content}")
    return "\n".join(parts)


def render_instructions(instructions: List[str]) -> str:
    """Render an instruction list into the body of a system message section.

    A multi-line instruction cannot be a list item: its own column-0 bullets and
    paragraph breaks would render as siblings of the item wrapping it rather than as
    its content. Multi-line entries are joined as blocks and only single-line entries
    are bulleted, so a long authored instruction survives sitting next to short ones.
    """
    if len(instructions) == 1:
        return instructions[0]

    def _is_block(instruction: str) -> bool:
        # Strip first: a trailing newline does not make a one-line instruction a block.
        return "\n" in instruction.strip()

    if not any(_is_block(_upi) for _upi in instructions):
        return "\n".join(f"- {_upi.strip()}" for _upi in instructions)
    return "\n\n".join(_upi if _is_block(_upi) else f"- {_upi.strip()}" for _upi in instructions)
