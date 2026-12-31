# LLM as Judge

Score a generated output against criteria. The same machinery as labeling -
input is the (prompt, response) pair, output is a structured score - but
applied to evaluating models rather than producing training labels.

## Files

- `score_answers.py` — single 1-5 score on overall quality.
- `single_rubric.py` — explicit multi-criterion rubric, per-criterion
  scores plus an overall.
- `with_rationale.py` — score plus a one-sentence rationale.

## When to use

- Evaluating model outputs in a test harness.
- Building eval dashboards for production agent workloads.
- Building reward-model training data (combine with
  [`05_text_pairwise_preference/`](../05_text_pairwise_preference/)).

## Run

Install `agno openai` and set `OPENAI_API_KEY`. Run from the repository root. Each script sends one to three example inputs to OpenAI and can incur charges.

Compare the two sample scores. Try replacing a vague answer with a more specific one, then check which rubric scores change.

```bash
python cookbook/23_data_labeling/17_llm_as_judge/score_answers.py
python cookbook/23_data_labeling/17_llm_as_judge/single_rubric.py
python cookbook/23_data_labeling/17_llm_as_judge/with_rationale.py
```
