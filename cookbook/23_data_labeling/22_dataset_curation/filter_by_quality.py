"""Keep training rows that the judge accepts with a score of at least four out of five."""

import json
from pathlib import Path
from typing import Literal

from agno.agent import Agent
from agno.models.google import Gemini
from agno.run.base import RunStatus
from pydantic import BaseModel, Field


class RowVerdict(BaseModel):
    score: int = Field(
        ...,
        ge=1,
        le=5,
        description="Row quality on a 1-5 scale where 5 is excellent",
    )
    verdict: Literal["keep", "drop"] = Field(
        ..., description="keep if score >= 4, otherwise drop"
    )
    reason: str = Field(
        ..., description="One short sentence naming the deciding criterion"
    )


instructions = """\
You are a quality gate for supervised fine-tuning data. Score each
(instruction, response) row on a 1-5 scale against three criteria:

- Clarity: the response is specific and well organized, not vague filler.
- Factual correctness: every checkable claim in the response is true.
- Self-containedness: the row makes sense on its own. It must not depend on
  missing context (e.g. "the passage above"), end truncated mid-thought, or
  merely echo the instruction back.

5 - excellent on all three criteria
4 - good: minor imperfections, trainable as-is
3 - acceptable surface form but one real defect (vague, incomplete)
2 - poor: factually wrong, truncated, or fails a criterion outright
1 - unusable

Verdict rule: keep if and only if score >= 4, otherwise drop. Keep the
reason to one short sentence naming the deciding criterion.
"""


judge = Agent(
    model=Gemini(id="gemini-3.5-flash", temperature=0),
    instructions=instructions,
    output_schema=RowVerdict,
)


def grade(row: dict) -> RowVerdict:
    prompt = f"Instruction:\n{row['instruction']}\n\nResponse:\n{row['response']}"
    for _ in range(3):
        run = judge.run(prompt)
        if run.status == RunStatus.completed and isinstance(run.content, RowVerdict):
            return run.content
    raise RuntimeError("The judge failed to produce a valid RowVerdict.")


if __name__ == "__main__":
    data = Path(__file__).parent / "data"
    input_path = data / "sample_rows.jsonl"
    lines = input_path.read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]

    kept = []
    print("row  score  verdict  instruction / reason")
    for index, row in enumerate(rows):
        result = grade(row)
        print(
            f"{index:>3}  {result.score:>5}  {result.verdict:<7}  {row['instruction'][:52]}"
        )
        print(f"                     -> {result.reason}")
        if result.verdict == "keep" and result.score >= 4:
            kept.append(
                {
                    "instruction": row["instruction"],
                    "response": row["response"],
                    "score": result.score,
                    "reason": result.reason,
                }
            )

    # Only replace the previous output once every row has a valid decision.
    output_path = data / "generated" / "curated.jsonl"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        "".join(json.dumps(row) + "\n" for row in kept), encoding="utf-8"
    )
    print(f"Kept {len(kept)} and dropped {len(rows) - len(kept)} of {len(rows)} rows.")
    print(f"Saved {output_path}")
