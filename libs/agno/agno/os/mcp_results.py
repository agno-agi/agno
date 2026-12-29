"""Serialization of run outputs into MCP tool results.

The run tools on the AgentOS MCP server return results sized for the consuming
LLM: MCP tool results are injected directly into the frontend model's context
window, so the default ("trimmed") mode carries the answer and a minimal set of
identifiers rather than the full run transcript. Raw dataclass serialization is
never used -- it dumps internal message history (including the system prompt)
over the wire and raises on binary media.
"""

import json
from base64 import b64encode
from typing import Any, Dict, List, Optional, Union
from urllib.parse import quote

from mcp.types import (
    AudioContent,
    BlobResourceContents,
    ContentBlock,
    EmbeddedResource,
    ImageContent,
    ResourceLink,
    TextContent,
)

from agno.media import Audio, File, Image, Video
from agno.run.agent import RunOutput
from agno.run.team import TeamRunOutput
from agno.run.utils import public_run_payload, run_status_string, serialized_paused_requirements
from agno.run.workflow import WorkflowRunOutput
from agno.utils.media import resolve_image_mime_type
from agno.utils.serialize import to_json_types

AnyRunOutput = Union[RunOutput, TeamRunOutput, WorkflowRunOutput]

# Default media types when an artifact does not carry an explicit one.
_DEFAULT_AUDIO_MIME = "audio/mpeg"
_DEFAULT_VIDEO_MIME = "video/mp4"
_DEFAULT_FILE_MIME = "application/octet-stream"


def _content_text(run_output: AnyRunOutput) -> str:
    """The run's answer as plain text (JSON for structured/output_schema content)."""
    if run_output.content is None:
        return ""
    return run_output.get_content_as_string()


def _audio_mime(artifact: Audio) -> str:
    if artifact.mime_type:
        return artifact.mime_type
    if artifact.format:
        return f"audio/{artifact.format.lower()}"
    return _DEFAULT_AUDIO_MIME


def _image_block(image: Any) -> Optional[ImageContent]:
    """An MCP image block for an artifact holding raw bytes, else None."""
    if not isinstance(image, Image) or not isinstance(image.content, bytes):
        return None
    data = image.to_base64()
    if not data:
        return None
    return ImageContent(
        type="image",
        data=data,
        mimeType=resolve_image_mime_type(
            mime_type=image.mime_type, image_format=image.format, image_bytes=image.content
        ),
    )


def _audio_block(audio: Any) -> Optional[AudioContent]:
    """An MCP audio block for an artifact holding raw bytes, else None."""
    if not isinstance(audio, Audio) or not isinstance(audio.content, bytes):
        return None
    data = audio.to_base64()
    if not data:
        return None
    return AudioContent(type="audio", data=data, mimeType=_audio_mime(audio))


def _blob_block(artifact: Any, kind: str, default_mime: str) -> Optional[EmbeddedResource]:
    """An embedded MCP resource for bytes the protocol has no dedicated block for.

    MCP types text, images and audio directly; video and files travel as an embedded
    blob resource instead. The uri is a stable handle for the artifact, not a fetchable
    address -- the bytes are carried inline.
    """
    content = getattr(artifact, "content", None)
    if not isinstance(content, bytes):
        return None
    name = getattr(artifact, "filename", None) or str(getattr(artifact, "id", None) or kind)
    return EmbeddedResource(
        type="resource",
        resource=BlobResourceContents(
            uri=f"agno://tool-result/{kind}/{quote(str(name), safe='')}",
            mimeType=getattr(artifact, "mime_type", None) or default_mime,
            blob=b64encode(content).decode("ascii"),
        ),
    )


def _link_block(artifact: Any, kind: str) -> Optional[ResourceLink]:
    """A link to media the tool produced somewhere else.

    Generation toolkits usually hand back a URL rather than bytes -- Giphy returns the
    gif's address, Replicate and Luma the rendered file's -- and that URL IS the result.
    Skipping it leaves the caller holding "generated successfully" and nothing to open.
    MCP types this exactly: a resource_link points at a resource without inlining it, so
    the bytes are still not fetched on the server's behalf. Reached only after the
    inlining path declined, so an artifact holding bytes never arrives here.
    """
    url = getattr(artifact, "url", None)
    if not url:
        return None
    try:
        return ResourceLink(
            type="resource_link",
            uri=url,
            name=str(getattr(artifact, "filename", None) or getattr(artifact, "id", None) or kind),
            mimeType=getattr(artifact, "mime_type", None),
        )
    except Exception:
        # A url the protocol will not accept as a uri is not worth failing the call over.
        return None


def _media_blocks(run_output: AnyRunOutput) -> List[ContentBlock]:
    """MCP content blocks for generated media that carries raw bytes.

    URL- or filepath-only artifacts are skipped: the bytes are not in hand, and
    fetching them on the server's behalf is not this layer's job. Their ids remain
    discoverable via ``result_mode="full"``.
    """
    blocks: List[ContentBlock] = []
    for image in getattr(run_output, "images", None) or []:
        block = _image_block(image)
        if block is not None:
            blocks.append(block)
    for audio in getattr(run_output, "audio", None) or []:
        audio_block = _audio_block(audio)
        if audio_block is not None:
            blocks.append(audio_block)
    return blocks


def build_custom_tool_result(result: Any) -> "Any":
    """Build the MCP ``ToolResult`` for a custom tool that returned an Agno ``ToolResult``.

    Without this the object reaches FastMCP's generic serializer, which JSON-dumps the
    whole model -- the caller reads ``{"content": "...", "metadata": null, "images":
    null, ...}`` instead of the answer -- and raises outright on raw media bytes, which
    are not valid UTF-8.

    Text becomes the first content block, images and audio become their MCP block types,
    and videos and files travel as embedded blob resources. An artifact that carries only
    a url becomes a resource_link: generation toolkits return the address rather than the
    bytes, and that address is the result. Explicit errors carry the failure text and
    skip the success schema. Explicit structured content stands alone and never inherits
    metadata. Otherwise ``structuredContent`` mirrors the answer under
    ``content`` alongside the tool's own metadata, matching what the run tools publish.
    """
    from fastmcp.tools import ToolResult

    text = getattr(result, "content", None) or ""
    if result.is_error and result.mcp_error is not None:
        text = result.mcp_error
    blocks: List[ContentBlock] = [TextContent(type="text", text=text)]
    for image in getattr(result, "images", None) or []:
        block = _image_block(image) or _link_block(image, "image")
        if block is not None:
            blocks.append(block)
    for audio in getattr(result, "audios", None) or []:
        audio_block = _audio_block(audio) or _link_block(audio, "audio")
        if audio_block is not None:
            blocks.append(audio_block)
    for video in getattr(result, "videos", None) or []:
        if isinstance(video, Video):
            video_block = _blob_block(video, "video", _DEFAULT_VIDEO_MIME) or _link_block(video, "video")
            if video_block is not None:
                blocks.append(video_block)
    for file in getattr(result, "files", None) or []:
        if isinstance(file, File):
            file_block = _blob_block(file, "file", _DEFAULT_FILE_MIME) or _link_block(file, "file")
            if file_block is not None:
                blocks.append(file_block)

    if result.is_error or result.structured_content is not None:
        return ToolResult(content=blocks, structured_content=result.structured_content, is_error=result.is_error)

    structured: Dict[str, Any] = {"content": text}
    metadata = getattr(result, "metadata", None)
    if metadata:
        structured["metadata"] = to_json_types(metadata)
    return ToolResult(content=blocks, structured_content=structured)


def trimmed_structured_content(run_output: AnyRunOutput, content_text: Optional[str] = None) -> Dict[str, Any]:
    structured: Dict[str, Any] = {
        "run_id": run_output.run_id,
        "session_id": run_output.session_id,
        "status": run_status_string(run_output),
        # The answer rides in BOTH result fields: clients that render
        # structuredContent when it is present (Claude Code among them) would
        # otherwise show metadata with no answer, and the official MCP servers keep
        # the two fields mirrored the same way. ``content_text`` lets the caller pass
        # the final text block (a paused run's notice included) so the two fields
        # stay identical, not just for completed runs.
        "content": _content_text(run_output) if content_text is None else content_text,
    }
    # The component id is the handle for continue_run/get_sessions. The generic run
    # tools' callers already know it (they passed it), but an exposed tool's caller only
    # knows the tool name -- which may be an as_tool() override -- so the result must
    # carry the id or a paused run is unresumable.
    for key in ("agent_id", "team_id", "workflow_id"):
        value = getattr(run_output, key, None)
        if value:
            structured[key] = value
    requirements = serialized_paused_requirements(run_output)
    if requirements is not None:
        structured["requirements"] = requirements
    return to_json_types(structured)


# How much of one waiting tool call's arguments the paused notice quotes.
_WAITING_ARGS_LIMIT = 300


def _waiting_for(requirement: Dict[str, Any]) -> str:
    """One waiting requirement in a few words: the tool call with its arguments, or the workflow step."""
    tool = requirement.get("tool_execution")
    if isinstance(tool, dict) and tool.get("tool_name"):
        arguments = tool.get("tool_args")
        if not arguments:
            return str(tool["tool_name"])
        rendered = json.dumps(arguments, ensure_ascii=False, default=str)
        if len(rendered) > _WAITING_ARGS_LIMIT:
            rendered = rendered[:_WAITING_ARGS_LIMIT] + "..."
        return f"{tool['tool_name']} {rendered}"
    step = requirement.get("step_name") or requirement.get("step_id")
    return f"workflow step {step}" if step else "one requirement"


def _only_tool_confirmations(requirements: List[Dict[str, Any]]) -> bool:
    """True when every requirement is an agent's or team's tool call waiting for a yes or a no."""
    if not requirements:
        return False
    for requirement in requirements:
        tool = requirement.get("tool_execution")
        if not isinstance(tool, dict) or not tool.get("requires_confirmation"):
            return False
        if tool.get("requires_user_input") or tool.get("external_execution_required"):
            return False
    return True


def _link_calls(requirements: List[Dict[str, Any]]) -> Optional[List[Dict[str, Any]]]:
    """The tool calls waiting for the person to open a link (an MCP URL request), when nothing else waits.

    A workflow step's waiting calls are those of the agent or team paused inside it.
    """
    from agno.run.requirement import RunRequirement

    calls: List[Dict[str, Any]] = []
    for requirement in requirements:
        if requirement.get("requires_executor_input"):
            inner = [
                data
                for data in requirement.get("executor_requirements") or []
                if isinstance(data, dict) and not RunRequirement.from_dict(data).is_resolved()
            ]
            if not inner:
                return None
        else:
            inner = [requirement]
        for data in inner:
            tool = data.get("tool_execution")
            if not isinstance(tool, dict) or not tool.get("requires_url_action"):
                return None
            calls.append(tool)
    return calls or None


def paused_notice(run_output: AnyRunOutput, continue_run_available: bool = True) -> str:
    """The sentences that open a paused run's result.

    A client model reads the result's text, and a paused run's own words ("I'll create the
    page with ...") read as finished work. So the text opens by naming what the run waits for,
    saying that it has not been done, and giving the continue_run call that answers it. Without the
    continue_run tool it names the REST API and the setting that registers the tool.
    """
    requirements = serialized_paused_requirements(run_output) or []
    waiting = "; ".join(_waiting_for(requirement) for requirement in requirements)
    handles = [f'run_id "{run_output.run_id}"', f'session_id "{run_output.session_id}"']
    for key in ("agent_id", "team_id", "workflow_id"):
        value = getattr(run_output, key, None)
        if value:
            handles.append(f'{key} "{value}"')
    call = "continue_run with " + ", ".join(handles)
    if _only_tool_confirmations(requirements):
        # Scoped to the waiting calls: tools the run called before it paused may already have run.
        notice = (
            f"This run is paused and waits for a yes or a no to: {waiting}. "
            f"{'That call has' if len(requirements) == 1 else 'Those calls have'} not been made yet."
        )
        answer = (
            f"Ask the person. If they say yes, call {call} and this result's requirements with "
            '"confirmation": true on each. If they say no, send "confirmation": false.'
        )
    elif (link_calls := _link_calls(requirements)) is not None:
        links = "; ".join(
            f"{link.get('message')} {link.get('url')}".strip()
            for tool in link_calls
            for link in tool.get("url_requests") or []
        )
        calls = "; ".join(_waiting_for({"tool_execution": tool}) for tool in link_calls)
        notice = f"This run is paused and waits for the person to open a link: {links}. {calls} has not finished yet."
        # A workflow takes the answer on the waiting calls inside its step requirement
        where = (
            "on each waiting call in its executor_requirements"
            if any(requirement.get("requires_executor_input") for requirement in requirements)
            else "on each"
        )
        answer = (
            f"Show the person the link. Once they have finished on the page, call {call} and this result's "
            f'requirements with "confirmation": true {where}. If they decline, send "confirmation": false.'
        )
    else:
        notice = "This run is paused and has not finished."
        if waiting:
            notice = f"{notice} It waits for: {waiting}."
        answer = (
            f"Ask the person for what each requirement in this result needs, fill it in, and call {call} "
            "and the filled-in requirements."
        )
    if continue_run_available:
        return f"{notice} {answer}"
    # Custom surfaces do not add continue_run unless explicitly enabled. A paused run cannot
    # resume over MCP without it, so point to recovery at the moment it happens instead of
    # letting the client hunt for an unregistered tool.
    return (
        f"{notice} The continue_run tool is not registered on this server; resume this run over "
        "the REST API, or enable the run-lifecycle tools (lifecycle_tools=True, and do not "
        'exclude the "lifecycle" tag).'
    )


def build_run_tool_result(
    run_output: AnyRunOutput, result_mode: str = "trimmed", continue_run_available: bool = True
) -> "Any":
    """Build the MCP ``ToolResult`` for a completed (or paused) run.

    A paused run's text opens with ``paused_notice``, in both modes.

    ``trimmed`` (default): answer text + generated media as MCP content blocks,
    with ``structuredContent`` carrying run_id / session_id / status, the answer
    mirrored under ``content``, the owning component id (``agent_id``/``team_id``/
    ``workflow_id`` — the continue_run handle), and, when paused, the unresolved
    requirements a continue call must address.

    ``full``: text content with ``structuredContent`` set to the run's complete
    ``to_dict()`` (media base64-encoded there — no separate media blocks, so large
    payloads are not shipped twice).
    """
    from fastmcp.tools import ToolResult

    text = _content_text(run_output)
    if getattr(run_output, "is_paused", False):
        # The notice comes first: the run's own words follow it as what the run said.
        text = f"{paused_notice(run_output, continue_run_available)}\n\n{text}".strip()

    content: List[ContentBlock] = [TextContent(type="text", text=text)]

    if result_mode == "full":
        structured = to_json_types(public_run_payload(run_output.to_dict()))
        if getattr(run_output, "is_paused", False):
            # The run's own payload stays as it is; the notice sits beside it for clients
            # that show only the structured part.
            structured = {"paused_notice": paused_notice(run_output, continue_run_available), **structured}
    else:
        content.extend(_media_blocks(run_output))
        # Pass the final text so structuredContent["content"] carries the same message
        # the text block does -- including a paused run's notice.
        structured = trimmed_structured_content(run_output, content_text=text)

    return ToolResult(content=content, structured_content=structured)


# Per-run fields kept when rendering conversation history. The full RunSchema carries the
# message transcript (system prompt included), events, and reasoning traces -- like the run
# tools, the history tool ships only what a frontend model needs, not the raw internals.
# Lives here so the two "what MCP clients see of a run" policies (fresh results above,
# history reads) stay in one file.
SESSION_RUN_HISTORY_FIELDS = (
    "run_id",
    "run_input",
    "content",
    "status",
    "created_at",
    "agent_id",
    "team_id",
    "workflow_id",
)


def trim_session_run(run: Any) -> Dict[str, Any]:
    """Compact view of one persisted run for conversation-history reads."""
    data = run.model_dump() if hasattr(run, "model_dump") else dict(run)
    return {key: data[key] for key in SESSION_RUN_HISTORY_FIELDS if data.get(key) is not None}
