from dataclasses import asdict, dataclass, field
from enum import Enum
from time import time
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from agno.media import Audio, File, Image, Video
from agno.metrics import MessageMetrics, ToolCallMetrics
from agno.models.message import Citations
from agno.tools.function import UserFeedbackQuestion, UserInputField


class ModelResponseEvent(str, Enum):
    """Events that can be sent by the model provider"""

    tool_call_paused = "ToolCallPaused"
    tool_call_started = "ToolCallStarted"
    tool_call_completed = "ToolCallCompleted"
    # A tool call that is still running reports news about itself, such as an MCP task's status
    tool_call_updated = "ToolCallUpdated"
    assistant_response = "AssistantResponse"
    compression_started = "CompressionStarted"
    compression_completed = "CompressionCompleted"
    model_request_started = "ModelRequestStarted"
    model_request_completed = "ModelRequestCompleted"
    fallback_model_activated = "FallbackModelActivated"
    model_request_interrupted = "ModelRequestInterrupted"
    # The run took a steer in after the model's answer: the answer is superseded by the next one.
    steered_after_answer = "SteeredAfterAnswer"


@dataclass
class ToolExecution:
    """Execution of a tool"""

    tool_call_id: Optional[str] = None
    tool_name: Optional[str] = None
    tool_args: Optional[Dict[str, Any]] = None
    tool_call_error: Optional[bool] = None
    # True when a steer sent with interrupt=True stopped the call before it returned. Such a call has
    # no result of its own, so tool_call_error is set as well: this tells it from a call that failed.
    interrupted: Optional[bool] = None
    result: Optional[str] = None
    metrics: Optional[ToolCallMetrics] = None

    # Name of the Toolkit the called function came from, if any
    toolkit: Optional[str] = None

    # In the case where a tool call creates a run of an agent/team/workflow
    child_run_id: Optional[str] = None

    # If True, the agent will stop executing after this tool call.
    stop_after_tool_call: bool = False

    # If True, a steer stopped this call before it returned a result.
    interrupted: Optional[bool] = None

    created_at: int = field(default_factory=lambda: int(time()))

    # User control flow (HITL) fields
    requires_confirmation: Optional[bool] = None
    confirmed: Optional[bool] = None
    confirmation_note: Optional[str] = None

    requires_user_input: Optional[bool] = None
    user_input_schema: Optional[List[UserInputField]] = None
    user_feedback_schema: Optional[List[UserFeedbackQuestion]] = None
    answered: Optional[bool] = None

    external_execution_required: Optional[bool] = None

    # If True (and external_execution_required=True), suppresses verbose paused messages
    external_execution_silent: Optional[bool] = None

    # Approval type: "required" (blocking) or "audit" (non-blocking audit trail).
    approval_type: Optional[str] = None
    # ID of the approval record created for this tool (set when the run pauses).
    approval_id: Optional[str] = None

    # Enclosing tool invocation, when an external harness delegates work to a subagent.
    parent_tool_call_id: Optional[str] = None

    # A tool's own record of a call it paused mid-call to ask the user, handed back on resume.
    # Owned by the run: continue keeps the stored copy, never a client's.
    resume_state: Optional[Dict[str, Any]] = None
    # What paused the call mid-way, such as "mcp_elicitation". Such a call can pause again after it is
    # answered, each time with a new requirement id, so a UI keys its forms on the requirement id.
    pause_source: Optional[str] = None
    # Names the current round of a mid-call pause. A client sends it back with its answers, so an
    # answer to an earlier round (even one asking the same question) cannot answer this one.
    pause_id: Optional[str] = None

    # A mid-call pause that asks the user to open links, each {"url", "message"}, instead of a form
    requires_url_action: Optional[bool] = None
    # Answered like a confirmation: confirmed=True retries the tool (accept), confirmed=False declines
    url_requests: Optional[List[Dict[str, str]]] = None

    # The last progress the running call reported (report_tool_progress): status, message and data.
    # Only the last report, kept after the call ends: ToolCallCompleted, not this status, says the call is done
    progress: Optional[Dict[str, Any]] = None
    # The MCP task a call ran as: task_id, status, status_message, poll_interval_ms, created_at, last_updated_at.
    # Always the last status the server reported: a cancelled run or a timed-out call shows in the run's or the
    # call's own outcome, never as a task status the server did not confirm.
    mcp_task: Optional[Dict[str, Any]] = None

    if TYPE_CHECKING:
        # Only present on validated live executions. Keep it out of dataclass serialization.
        _validated_output: Tuple[Optional[str], Optional[str]] = field(init=False)

    @property
    def is_paused_mid_call(self) -> bool:
        """Paused partway through by the tool itself, such as an MCP question: continuing resumes the same call."""
        return self.result is None and self.is_paused and bool(self.pause_source)

    @property
    def is_paused(self) -> bool:
        return bool(
            self.requires_confirmation
            or self.requires_user_input
            or self.external_execution_required
            or self.requires_url_action
        )

    def to_dict(self) -> Dict[str, Any]:
        _dict = asdict(self)
        if self.metrics is not None:
            _dict["metrics"] = self.metrics.to_dict()

        if self.user_input_schema is not None:
            _dict["user_input_schema"] = [field.to_dict() for field in self.user_input_schema]

        if self.user_feedback_schema is not None:
            _dict["user_feedback_schema"] = [q.to_dict() for q in self.user_feedback_schema]

        return _dict

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ToolExecution":
        return cls(
            tool_call_id=data.get("tool_call_id"),
            parent_tool_call_id=data.get("parent_tool_call_id"),
            tool_name=data.get("tool_name"),
            tool_args=data.get("tool_args"),
            toolkit=data.get("toolkit"),
            tool_call_error=data.get("tool_call_error"),
            interrupted=data.get("interrupted"),
            result=data.get("result"),
            child_run_id=data.get("child_run_id"),
            stop_after_tool_call=data.get("stop_after_tool_call", False),
            interrupted=data.get("interrupted"),
            requires_confirmation=data.get("requires_confirmation"),
            confirmed=data.get("confirmed"),
            confirmation_note=data.get("confirmation_note"),
            requires_user_input=data.get("requires_user_input"),
            user_input_schema=[UserInputField.from_dict(field) for field in data["user_input_schema"]]
            if data.get("user_input_schema") is not None
            else None,
            user_feedback_schema=[UserFeedbackQuestion.from_dict(q) for q in data["user_feedback_schema"]]
            if data.get("user_feedback_schema") is not None
            else None,
            answered=data.get("answered"),
            external_execution_required=data.get("external_execution_required"),
            external_execution_silent=data.get("external_execution_silent"),
            approval_type=data.get("approval_type"),
            approval_id=data.get("approval_id"),
            resume_state=data.get("resume_state"),
            pause_source=data.get("pause_source"),
            pause_id=data.get("pause_id"),
            requires_url_action=data.get("requires_url_action"),
            url_requests=data.get("url_requests"),
            progress=data.get("progress"),
            mcp_task=data.get("mcp_task"),
            metrics=ToolCallMetrics.from_dict(data["metrics"]) if data.get("metrics") else None,
            **{"created_at": data["created_at"]} if "created_at" in data else {},
        )


def merge_tool_executions(current: Optional[List[ToolExecution]], incoming: List[ToolExecution]) -> List[ToolExecution]:
    """Merge tool executions into a run's list.

    An incoming entry replaces the stored one in place and a new one is appended. Entries the
    incoming list does not carry stay: a streamed run and a continued run hold executions the
    model response never saw. A stored child_run_id is kept when the incoming entry has none.

    Matched on the call, not on tool_call_id alone: ids can repeat across turns (some providers
    send none and a fallback like call_{i} is used), and each stored entry is matched at most once.
    """
    if current is None:
        return list(incoming)
    unmatched = list(range(len(current)))
    for tool in incoming:
        index = next((i for i in unmatched if _is_same_call(current[i], tool)), None)
        if index is None:
            current.append(tool)
            continue
        unmatched.remove(index)
        if tool.child_run_id is None:
            tool.child_run_id = current[index].child_run_id
        current[index] = tool
    return current


def _is_same_call(stored: ToolExecution, incoming: ToolExecution) -> bool:
    """Whether two tool executions are the same call."""
    if stored is incoming:
        return True
    return (
        bool(incoming.tool_call_id)
        and stored.tool_call_id == incoming.tool_call_id
        and stored.tool_name == incoming.tool_name
        and stored.tool_args == incoming.tool_args
    )


@dataclass
class ModelResponse:
    """Response from the model provider"""

    role: Optional[str] = None

    content: Optional[Any] = None
    parsed: Optional[Any] = None
    audio: Optional[Audio] = None

    # Unified media fields for LLM-generated and tool-generated media artifacts
    images: Optional[List[Image]] = None
    videos: Optional[List[Video]] = None
    audios: Optional[List[Audio]] = None
    files: Optional[List[File]] = None

    # Model tool calls
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)

    # Actual tool executions
    tool_executions: Optional[List[ToolExecution]] = field(default_factory=list)

    event: str = ModelResponseEvent.assistant_response.value

    provider_data: Optional[Dict[str, Any]] = None

    redacted_reasoning_content: Optional[str] = None
    reasoning_content: Optional[str] = None

    citations: Optional[Citations] = None

    response_usage: Optional[MessageMetrics] = None

    created_at: int = field(default_factory=lambda: int(time()))

    extra: Optional[Dict[str, Any]] = None

    updated_session_state: Optional[Dict[str, Any]] = None

    # Compression stats
    compression_stats: Optional[Dict[str, Any]] = None

    # Model request metrics (for model_request_completed events)
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    time_to_first_token: Optional[float] = None
    reasoning_tokens: Optional[int] = None
    cache_read_tokens: Optional[int] = None
    cache_write_tokens: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize ModelResponse to dictionary for caching."""
        _dict = asdict(self)

        if self.citations is not None:
            _dict["citations"] = self.citations.model_dump(mode="json", exclude_none=True)

        # Handle special serialization for audio
        if self.audio is not None:
            _dict["audio"] = self.audio.to_dict()

        # Handle lists of media objects
        if self.images is not None:
            _dict["images"] = [img.to_dict() for img in self.images]
        if self.videos is not None:
            _dict["videos"] = [vid.to_dict() for vid in self.videos]
        if self.audios is not None:
            _dict["audios"] = [aud.to_dict() for aud in self.audios]
        if self.files is not None:
            _dict["files"] = [f.to_dict() for f in self.files]

        # Handle tool executions
        if self.tool_executions is not None:
            _dict["tool_executions"] = [tool_execution.to_dict() for tool_execution in self.tool_executions]

        # Handle response usage which might be a Pydantic BaseModel
        response_usage = _dict.pop("response_usage", None)
        if response_usage is not None:
            try:
                from pydantic import BaseModel

                if isinstance(response_usage, BaseModel):
                    _dict["response_usage"] = response_usage.model_dump()
                else:
                    _dict["response_usage"] = response_usage
            except ImportError:
                _dict["response_usage"] = response_usage

        return _dict

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ModelResponse":
        """Reconstruct ModelResponse from cached dictionary."""
        # Reconstruct media objects
        if data.get("audio"):
            data["audio"] = Audio(**data["audio"])

        if data.get("images"):
            data["images"] = [Image(**img) for img in data["images"]]
        if data.get("videos"):
            data["videos"] = [Video(**vid) for vid in data["videos"]]
        if data.get("audios"):
            data["audios"] = [Audio(**aud) for aud in data["audios"]]
        if data.get("files"):
            data["files"] = [File(**f) for f in data["files"]]

        # Reconstruct tool executions
        if data.get("tool_executions"):
            data["tool_executions"] = [ToolExecution.from_dict(te) for te in data["tool_executions"]]

        # Reconstruct citations
        if isinstance(data.get("citations"), dict):
            data["citations"] = Citations(**data["citations"])

        # Reconstruct response usage (Metrics)
        if data.get("response_usage") and isinstance(data["response_usage"], dict):
            from agno.metrics import MessageMetrics as _MessageMetrics

            data["response_usage"] = _MessageMetrics.from_dict(data["response_usage"])

        return cls(**data)


class FileType(str, Enum):
    MP4 = "mp4"
    GIF = "gif"
    MP3 = "mp3"
    WAV = "wav"
    PNG = "png"
    JPG = "jpg"
