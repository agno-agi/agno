"""Common deterministic checks on the completed response."""

import re
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from agno.scorer.base import AnyRunOutput, Score


@dataclass(frozen=True)
class OutputScorer:
    """Require nonempty output and all configured text, pattern and run checks."""

    required: Sequence[str] = ()
    forbidden: Sequence[str] = ()
    required_patterns: Sequence[str] = ()
    forbidden_patterns: Sequence[str] = ()
    max_tool_calls: Optional[int] = None
    min_followups: int = 0

    def __post_init__(self) -> None:
        for name in ("required", "forbidden", "required_patterns", "forbidden_patterns"):
            value = getattr(self, name)
            if isinstance(value, str):
                object.__setattr__(self, name, (value,))

    def score(self, run: AnyRunOutput, expected: Any = None) -> Score:
        text = run.get_content_as_string() if run.content is not None else ""
        problems = [] if text.strip() else ["empty answer"]
        problems.extend(f"missing {s}" for s in self.required if s not in text)
        problems.extend(f"forbidden {s}" for s in self.forbidden if s in text)
        problems.extend(f"missing pattern {s}" for s in self.required_patterns if not re.search(s, text))
        problems.extend(f"forbidden pattern {s}" for s in self.forbidden_patterns if re.search(s, text))
        if self.max_tool_calls is not None and len(run.tools or []) > self.max_tool_calls:
            problems.append("too many tool calls")
        if len(getattr(run, "followups", None) or []) < self.min_followups:
            problems.append("too few followups")
        return Score(float(not problems), not problems, ", ".join(problems) or None, {"problems": problems})

    async def ascore(self, run: AnyRunOutput, expected: Any = None) -> Score:
        return self.score(run, expected)
