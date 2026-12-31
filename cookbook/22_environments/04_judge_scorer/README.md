# Judge Scorer

Ask a model judge to apply a written rubric when correctness is qualitative.
The judge model is explicit and contributes to the environment fingerprint.

## Files

- `binary_rubric.py` — binary judging of constrained customer-support replies.
- `numeric_rubric.py` — graded 1-10 judging with an explicit pass threshold
  and separate score-variation versus partial-pass reporting.
- `with_reference.py` — supplies `Task.expected` as fenced reference data to
  the judge.

## When to use

Use a judge for tone, completeness, faithfulness, or semantic equivalence
that cannot be checked reliably with code. Keep the rubric precise and
inspect failed reasons; a judge adds another model call to every attempt.

Prefer [`03_code_scorer/`](../03_code_scorer/) for executable invariants.
Continue to [`05_tool_call_scorer/`](../05_tool_call_scorer/) when the fact
being verified is tool execution rather than answer quality.

With a threshold of 9, scores of 9 and 10 both pass. Scores of 8 and 10
give one failure and one pass. Both pairs have varying scores. Only the
second task belongs in `learning_zone()`. Try changing the threshold in
[numeric_rubric.py](numeric_rubric.py) and compare the two lists.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Both policy and judge use `OpenAIResponses` with
`gpt-6.1-terra`.

```bash
python cookbook/22_environments/04_judge_scorer/binary_rubric.py
python cookbook/22_environments/04_judge_scorer/numeric_rubric.py
python cookbook/22_environments/04_judge_scorer/with_reference.py
```
