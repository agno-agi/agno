# Test Log - 17_llm_as_judge

## 2026-12-28 · Offline verification

The scripts returned structured scores. A provider failure stopped the rationale example.

| Command from the repository root | Status | Simulated agent calls |
| --- | --- | ---: |
| `python cookbook/23_data_labeling/17_llm_as_judge/score_answers.py` | PASS | 2 |
| `python cookbook/23_data_labeling/17_llm_as_judge/single_rubric.py` | PASS | 1 |
| `python cookbook/23_data_labeling/17_llm_as_judge/with_rationale.py` | PASS | 1 |

The checks used temporary files and blocked network access. No live provider was contacted.

## 2026-12-24 · Offline verification

Each import completed without a file write or network request. The runs used a temporary copy, scripted agent responses and blocked network access. No live model or media quality was evaluated.

| Example | Status | Simulated agent calls | Observed |
| --- | --- | ---: | --- |
| `score_answers.py` | PASS | 2 | Applied the scoring rubric and printed the validated response. |
| `single_rubric.py` | PASS | 1 | Applied the scoring rubric and printed the validated response. |
| `with_rationale.py` | PASS | 1 | Applied the scoring rubric and printed the validated response. |

Tested 2026-07-18 against `gemini-3.5-flash`, agno 2.7.4.

### score_answers.py

**Status:** PASS

**Description:** Scores a (prompt, response) pair on overall quality 1-5 via `output_schema=Score` (bounded int, ge=1 le=5). Runs two samples against the same prompt: a correct one-sentence Rayleigh-scattering explanation and the non-answer "It just is."

**Result:** Detailed scattering answer scored `Score(overall=5)`; "It just is." scored `Score(overall=1)`. Both runs returned valid structured output on the first attempt.

---

### single_rubric.py

**Status:** PASS

**Description:** Scores a subscription-cancellation support answer against an explicit five-field rubric (correctness, completeness, clarity, concision, overall), each a bounded 1-5 int in `RubricScore`.

**Result:** Returned `RubricScore(correctness=5, completeness=5, clarity=5, concision=5, overall=5)` for the clear, complete cancellation instructions. All five fields populated independently in one structured response.

---

### with_rationale.py

**Status:** PASS

**Description:** Scores a project-name suggestion 1-5 and requires a one-sentence free-text rationale alongside the score, with instructions to quote a phrase from the response.

**Result:** Returned `overall=5` with rationale: "The suggested name 'Drift' is highly relevant and evocative for a sleep project, and the response provides helpful context regarding its domain availability." The rationale references the specific name 'Drift' as instructed.

---

### score_answers.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/17_llm_as_judge/score_answers.py` twice in development and demo with scripted Responses API outputs.

**Result:** Both answers yielded bounded scores.

---

### single_rubric.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/17_llm_as_judge/single_rubric.py` twice in development and demo with scripted Responses API outputs.

**Result:** Four criteria and the overall score passed validation.

---

### with_rationale.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/23_data_labeling/17_llm_as_judge/with_rationale.py` twice in development and demo with scripted Responses API outputs.

**Result:** The response included a score and rationale. A simulated provider rejection also propagated.

---
