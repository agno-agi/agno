"""Internal: lets a tool pause its run mid-call to ask the user, then resume with the answers.

Not a public API yet: MCP tools use it for elicitation, and its contract may still change.
"""

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from agno.exceptions import AgentRunException
from agno.tools.function import UserInputField


class ToolInputRequired(AgentRunException):
    """Raised by a tool that needs the user's answers before it can finish.

    Async only: an async run (arun) pauses on it and acontinue_run resumes the call. A sync run raises ValueError.
    """

    def __init__(
        self,
        user_input_schema: List[UserInputField],
        resume_state: Dict[str, Any],
        source: Optional[str] = None,
        pause_id: Optional[str] = None,
        url_requests: Optional[List[Dict[str, str]]] = None,
    ):
        super().__init__("Tool call needs user input")
        self.user_input_schema = user_input_schema
        # Names this round of questions: an answer must carry it, so one from an earlier round is refused
        self.pause_id = pause_id
        # What paused the call, for a UI: such a call can pause again after it is answered
        self.source = source
        # The tool's own record of the paused call, stored with the run and handed back on resume
        self.resume_state = resume_state
        # Links the user opens to finish a step outside Agno, each {"url", "message"}: asked instead of a form
        self.url_requests = url_requests


@dataclass
class ToolResume:
    """What a resumed tool call receives: its stored record and the user's answers."""

    state: Dict[str, Any]
    answers: Dict[str, Any]
    # The user declined to answer: the tool tells the server so instead of sending answers
    declined: bool = False


# Set only by the continue path, so a model can never supply resume data as a tool argument
tool_resume: ContextVar[Optional[ToolResume]] = ContextVar("agno_tool_resume", default=None)
