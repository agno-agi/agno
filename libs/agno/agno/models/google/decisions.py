import json
from dataclasses import dataclass
from typing import Any, ClassVar, Dict, Optional, Union

import httpx

from agno.exceptions import ModelAuthenticationError
from agno.metrics import MessageMetrics
from agno.models.decision.base import DecisionModel, token_count
from agno.models.decision.types import BinaryQuestion, Choice, DecisionResult, Score, State


@dataclass
class GeminiDecisions(DecisionModel):
    """Google's Gemini Decisions API.

    Attributes:
        id (str): The model id. Defaults to "gemini-decision-1".
        api_key (Optional[str]): The API key. Read from GOOGLE_API_KEY when not set.
        base_url (str): Defaults to "https://generativelanguage.googleapis.com".
    """

    id: str = "gemini-decision-1"
    name: str = "GeminiDecisions"
    provider: Optional[str] = "Google"

    base_url: Optional[str] = "https://generativelanguage.googleapis.com"
    path: str = "/v1beta/decisions"

    api_key_env: ClassVar[Optional[str]] = "GOOGLE_API_KEY"

    def _headers(self) -> Dict[str, str]:
        headers = dict(self.default_headers or {})
        api_key = self._get_api_key()
        if api_key:
            headers["x-goog-api-key"] = api_key
        return headers

    def _build_request(
        self, state: State, questions: Dict[str, Union[BinaryQuestion, Choice, Score]]
    ) -> Dict[str, Any]:
        return {
            "model": self.id,
            "input": _state_to_input(state),
            "questions": {name: self._question_to_wire(q) for name, q in questions.items()},
        }

    def _question_to_wire(self, question: Union[BinaryQuestion, Choice, Score]) -> Dict[str, Any]:
        wire = super()._question_to_wire(question)
        if isinstance(question, BinaryQuestion):
            if question.yes is not None and question.no is not None:
                wire["criteria"] = {"true_description": question.yes, "false_description": question.no}
        elif isinstance(question, Choice):
            wire["criteria"] = {option: description or "" for option, description in (question.options or {}).items()}
        return wire

    def _parse_response(
        self, raw: Dict[str, Any], questions: Dict[str, Union[BinaryQuestion, Choice, Score]]
    ) -> DecisionResult:
        feedback = raw.get("prompt_feedback") or {}
        reason = feedback.get("block_reason")
        if reason:
            detail = feedback.get("block_reason_message")
            message = f"Gemini blocked the prompt ({reason})" + (f": {detail}" if detail else "")
            # 400 so the retry policy does not resend a prompt that is blocked every time
            raise self._provider_error(message, status_code=400)
        return super()._parse_response(raw, questions)

    def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        # Gemini answers an invalid key with a 400, not a 401
        if response.status_code == 400 and "API_KEY_INVALID" in response.text:
            raise ModelAuthenticationError(
                message="API key not valid. Please pass a valid API key.", status_code=401, model_name=self.name
            )
        return super()._handle_response(response)

    def _usage_to_metrics(self, usage: Optional[Dict[str, Any]]) -> MessageMetrics:
        metrics = MessageMetrics()
        if isinstance(usage, dict):
            metrics.cost = usage.get("cost")
            metrics.cache_read_tokens = token_count(usage.get("total_cached_tokens"))
            metrics.reasoning_tokens = token_count(usage.get("total_thought_tokens"))
            metrics.input_tokens = token_count(usage.get("total_input_tokens")) + token_count(
                usage.get("total_tool_use_tokens")
            )
            metrics.output_tokens = token_count(usage.get("total_output_tokens"))
            metrics.total_tokens = (
                token_count(usage.get("total_tokens"))
                or metrics.input_tokens + metrics.output_tokens + metrics.reasoning_tokens
            )
        return metrics


def _state_to_input(state: State) -> str:
    if isinstance(state, str):
        return state
    if isinstance(state, dict):
        return json.dumps(state, indent=2, default=str)
    return "\n".join(state)
