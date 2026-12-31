# Text Multilabel Classification

Assign any subset of N tags to a piece of text. Unlike single-label
classification, multiple tags can apply to the same input.

## Files

- `tag_aspects.py` — text → set of tags from a flat label space.
- `with_confidence.py` — adds per-tag confidence.
- `hierarchical.py` — parent/child tags from a taxonomy.

## When to use

- Restaurant reviews tagged by `[food, service, value, atmosphere, cleanliness]`.
- Customer support tickets tagged by `[bug, feature_request, billing, account]`.
- News articles tagged by topic taxonomies (`sports/football`, `tech/ai`).

If exactly one label applies, use
[`01_text_classification/`](../01_text_classification/) instead.

## Run

Install `agno openai` and set `OPENAI_API_KEY`. Run from the repository root. Each script sends one to three example inputs to OpenAI and can incur charges.

One review can cover service and food. Compare the flat aspect list with a confidence for each tag. The hierarchy example uses news articles.

```bash
python cookbook/23_data_labeling/02_text_multilabel_classification/tag_aspects.py
python cookbook/23_data_labeling/02_text_multilabel_classification/with_confidence.py
python cookbook/23_data_labeling/02_text_multilabel_classification/hierarchical.py
```
