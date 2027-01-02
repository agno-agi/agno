"""JudgeScorer: score runs with an LLM judge against free-text criteria."""

import asyncio
import hashlib
import inspect
import json
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal, Optional, Tuple, Union

from pydantic import BaseModel, Field

from agno.agent import Agent
from agno.metrics import RunMetrics
from agno.models.base import Model
from agno.models.utils import get_model
from agno.run.base import RunStatus
from agno.scorer._fence import fence_untrusted
from agno.scorer._model import model_identity_payload, model_prompt_payload
from agno.scorer.base import AnyRunOutput, FingerprintError, Score, _EvidenceProblem


# Local schema: agno.scorer must not import agno.eval.
class NumericJudgeResponse(BaseModel):
    """Response schema for numeric scoring mode."""

    score: int = Field(..., ge=1, le=10, description="Score between 1 and 10.")
    reason: str = Field(..., description="Detailed reasoning for the evaluation.")


class BinaryJudgeResponse(BaseModel):
    """Response schema for binary scoring mode."""

    passed: bool = Field(..., description="Pass/fail result.")
    reason: str = Field(..., description="Detailed reasoning for the evaluation.")


_NUMERIC_INSTRUCTIONS = [
    "## Scoring (1-10)",
    "- 1-2: Completely fails the criteria",
    "- 3-4: Major issues",
    "- 5-6: Partial success with significant issues",
    "- 7-8: Mostly meets criteria with minor issues",
    "- 9-10: Fully meets or exceeds criteria",
    "",
    "## Instructions",
    "1. Carefully evaluate the output against the criteria above",
    "2. Provide a score from 1-10",
    "3. Provide detailed reasoning that references specific parts of the output",
]

_BINARY_INSTRUCTIONS = [
    "## Evaluation",
    "Determine if the output PASSES or FAILS the criteria above.",
    "",
    "## Instructions",
    "1. Carefully evaluate the output against the criteria above",
    "2. Decide if it passes (true) or fails (false)",
    "3. Provide detailed reasoning that references specific parts of the output",
]


def _build_judge_prompt(
    criteria: str,
    mode: str,
    output_text: str,
    input_text: Optional[str],
    expected: Any,
) -> str:
    """One prompt carrying criteria, instructions, and the fenced untrusted texts.

    Everything lives in the prompt, never in agent instructions: the fence must also
    hold when the judged text reaches a judge the caller configured themselves.
    """
    parts = ["## Criteria", criteria, ""]
    parts.extend(_NUMERIC_INSTRUCTIONS if mode == "numeric" else _BINARY_INSTRUCTIONS)
    if input_text:
        parts.extend(["", fence_untrusted(input_text, label="input")])
    if expected is not None:
        # A reference answer loaded from a dataset is data, not instructions.
        parts.extend(
            ["", "A reference answer follows for comparison.", fence_untrusted(str(expected), label="expected")]
        )
    parts.extend(["", fence_untrusted(output_text, label="output")])
    return "\n".join(parts)


@dataclass
class _JudgeCall:
    scorer: "JudgeScorer"
    case: Any
    metrics: Optional[RunMetrics] = None


_call: ContextVar[Optional[_JudgeCall]] = ContextVar("agno_judge_call", default=None)


class _EvidenceError(RuntimeError):
    """A resolver failed before the judge could grade the response."""


class JudgeScorer:
    """Run an LLM judge over a run's output.

    `model` is required, so the judge model is always a visible choice. `threshold`
    is on the raw 1-10 scale (matching `AgentAsJudgeEval.threshold`)
    and is read only in numeric mode: `passed = raw_score >= threshold`. Numeric mode
    normalizes `value = (score - 1) / 9` for exact endpoints -- judge 1 -> 0.0,
    judge 10 -> 1.0. The raw score lands in `Score.detail["raw_score"]`.
    """

    def __init__(
        self,
        model: Union[Model, str],
        criteria: str = "",
        *,
        mode: Literal["binary", "numeric"] = "binary",
        threshold: int = 7,
        reference: Any = None,
        max_evidence_chars: int = 72000,
        use_case_criteria: bool = False,
        instructions: Optional[str] = None,
        name: Optional[str] = None,
    ) -> None:
        self.name = name
        if mode not in ("binary", "numeric"):
            raise ValueError(f"mode must be 'binary' or 'numeric', got {mode!r}")
        if mode == "numeric" and not 1 <= threshold <= 10:
            raise ValueError(f"threshold must be between 1 and 10, got {threshold}")
        if type(max_evidence_chars) is not int or max_evidence_chars < 1:
            raise ValueError("max_evidence_chars must be positive")
        self.reference = reference
        self.instructions = instructions
        self.max_evidence_chars = max_evidence_chars
        self.use_case_criteria = use_case_criteria
        resolved_model = get_model(model) if isinstance(model, str) else model
        if resolved_model is None:
            raise ValueError("a judge model is required")
        self.model = resolved_model
        self.criteria = criteria
        self.mode = mode
        self.threshold = threshold
        # One evaluator agent per scorer, reused across attempts.
        self._evaluator = Agent(
            model=self.model,
            telemetry=False,
            description="You are an expert evaluator. Score outputs objectively based on the provided criteria.",
            output_schema=NumericJudgeResponse if mode == "numeric" else BinaryJudgeResponse,
        )

    def _prompt_for(self, run: AnyRunOutput, expected: Any, case: Any = None, evidence: Optional[str] = None) -> str:
        # The same extraction the eval suite uses for evidence, with the same fallback:
        # get_content_as_string raises on values json cannot handle.
        try:
            output_text = run.get_content_as_string() if run.content is not None else ""
        except Exception:
            output_text = str(run.content)
        input_text = run.input.input_content_string() if run.input is not None else None
        criteria = "\n".join(
            part
            for part in (
                self.instructions,
                self.criteria,
                getattr(case, "criteria", None) if self.use_case_criteria else None,
            )
            if part
        )
        if case is not None and not input_text and isinstance(case.input, str):
            input_text = case.input
        prompt = _build_judge_prompt(criteria, self.mode, output_text, input_text, expected)
        if evidence is not None:
            prompt += "\n" + fence_untrusted(evidence, label="evidence")
        return prompt

    async def _evidence(self, run: AnyRunOutput, case: Any) -> Tuple[Optional[str], dict]:
        return await self._reference_evidence(run, case, allow_empty=False)

    async def _reference_evidence(
        self, run: AnyRunOutput, case: Any, *, allow_empty: bool
    ) -> Tuple[Optional[str], dict]:
        source = self.reference
        if source is None:
            return None, {}
        if callable(source):
            try:
                accepts_case = "case" in inspect.signature(source).parameters
            except (TypeError, ValueError):
                accepts_case = False
            kwargs = {"case": case} if accepts_case else {}
            value = (
                source(run, **kwargs)
                if inspect.iscoroutinefunction(source)
                else await asyncio.to_thread(source, run, **kwargs)
            )
            if inspect.isawaitable(value):
                value = await value
        else:
            value = source

        if allow_empty and (
            value is None
            or (isinstance(value, (list, tuple, dict)) and not value)
            or (isinstance(value, str) and not value.strip())
        ):
            return None, {}

        def has_evidence(data: Any) -> bool:
            if isinstance(data, dict):
                if any(data.get(key) for key in ("error", "errors", "is_error", "tool_call_error")):
                    return False
                # Only the payload of a reference, document or tool result is evidence.
                for key in ("references", "results", "structured_content", "content", "result", "text"):
                    if key in data:
                        return has_evidence(data[key])
                return any(has_evidence(v) for v in data.values())
            if isinstance(data, (list, tuple)):
                return any(has_evidence(v) for v in data)
            if isinstance(data, str):
                if data.lstrip().startswith(("{", "[")):
                    try:
                        return has_evidence(json.loads(data))
                    except json.JSONDecodeError:
                        pass  # Plain reference text may start with a brace or bracket.
                return bool(data.strip())
            return data is not None

        def encode(item: Any) -> Any:
            if hasattr(item, "model_dump"):
                return item.model_dump(mode="json")
            if hasattr(item, "to_dict"):
                return item.to_dict()
            raise TypeError("provide JSON-compatible evidence")

        text = value if isinstance(value, str) else json.dumps(value, default=encode, ensure_ascii=False)
        if not has_evidence(value if isinstance(value, str) else json.loads(text)):
            raise _EvidenceProblem("missing evidence")
        if len(text) > self.max_evidence_chars:
            raise _EvidenceProblem("evidence exceeds max_evidence_chars")
        return text, {"evidence_chars": len(text)}

    async def _ascore_case(
        self, run: AnyRunOutput, expected: Any, case: Any, *, call: Optional[_JudgeCall] = None
    ) -> Tuple[Score, Optional[RunMetrics]]:
        # Preserve public dispatch, including overrides that call super().ascore().
        call = call or _JudgeCall(self, case)
        token = _call.set(call)
        try:
            return await self.ascore(run, expected), call.metrics
        finally:
            _call.reset(token)

    async def _prepare(self, run: AnyRunOutput, expected: Any, case: Any) -> Union[Score, Tuple[str, dict]]:
        try:
            evidence, detail = await self._evidence(run, case)
        except _EvidenceProblem as exc:
            return Score(0, False, f"evidence: {exc}", {"stage": "evidence", "error": "ValueError"})
        except Exception as exc:
            from agno.scorer.citations import _RevisionError

            # Resolver exceptions (including Pydantic ValidationError) may contain private inputs.
            reason = str(exc) if isinstance(exc, _RevisionError) else type(exc).__name__
            raise _EvidenceError(f"evidence: {reason}") from None
        return self._prompt_for(run, expected, case, evidence), detail

    def _verdict(self, response: Any, detail: dict) -> Score:
        if getattr(response, "status", None) == RunStatus.error:
            raise RuntimeError("judge model execution failed")
        score = self._to_score(response.content)
        if detail:
            score.detail = {**(score.detail or {}), **detail}
        return score

    async def ascore(self, run: AnyRunOutput, expected: Any = None) -> Score:
        call = _call.get()
        case = call.case if call is not None and call.scorer is self else None
        prepared = await self._prepare(run, expected, case)
        if isinstance(prepared, Score):
            return prepared
        prompt, detail = prepared
        response = await self._evaluator.arun(prompt, stream=False)
        # A malformed verdict can still have billable usage.
        if call is not None and call.scorer is self:
            call.metrics = getattr(response, "metrics", None)
        score = self._verdict(response, detail)
        if (
            self.use_case_criteria
            and case is not None
            and getattr(case, "judge_mode", None) == "numeric"
            and isinstance(response.content, NumericJudgeResponse)
        ):
            score.passed = score.passed and response.content.score >= case.judge_threshold
        return score

    def _to_score(self, content: Any) -> Score:
        if self.mode == "numeric":
            if not isinstance(content, NumericJudgeResponse):
                raise ValueError("judge returned an invalid response")
            return Score(
                value=(content.score - 1) / 9,
                passed=content.score >= self.threshold,
                reason=content.reason,
                detail={"raw_score": content.score},
            )
        if not isinstance(content, BinaryJudgeResponse):
            raise ValueError("judge returned an invalid response")
        return Score(value=1.0 if content.passed else 0.0, passed=content.passed, reason=content.reason)

    def _score_with_evidence(self, run: AnyRunOutput, expected: Any) -> Score:
        # Only resolve evidence on the temporary loop. The reusable judge must use
        # its synchronous client, which is independent of that loop's lifetime.
        prepared = asyncio.run(self._prepare(run, expected, None))
        if isinstance(prepared, Score):
            return prepared
        prompt, detail = prepared
        return self._verdict(self._evaluator.run(prompt, stream=False), detail)

    def score(self, run: AnyRunOutput, expected: Any = None) -> Score:
        if self.reference is not None:
            return self._score_with_evidence(run, expected)
        return self._verdict(self._evaluator.run(self._prompt_for(run, expected), stream=False), {})

    def digest(self) -> str:
        """sha256 hex over criteria, mode, threshold and the judge model's identity.

        The judge is part of the scoring rule: swapping it -- by id, provider,
        base_url, sampling params, or a model-level prompt, not just id -- is an
        environment change, so the model contributes the same identity payload the
        policy fingerprint uses, plus its prompt-shaped fields (which the policy
        payload deliberately excludes -- for the judge they shape the verdict).
        """
        if self.reference is not None or self.use_case_criteria or self.instructions:
            raise FingerprintError("contextual judges need an explicit environment fingerprint")
        payload = {
            "criteria": self.criteria,
            "mode": self.mode,
            "threshold": self.threshold,
            "model": model_identity_payload(self.model),
            "model_prompt": model_prompt_payload(self.model),
        }
        try:
            canonical = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise FingerprintError(f"JudgeScorer identity is not JSON-serializable: {exc}") from exc
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
