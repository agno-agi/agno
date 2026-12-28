# Text Span Labeling

Find labeled substrings within a text. The output is a list of `(text,
label)` pairs; character offsets are computed in post-processing using
`text.find()`. Asking the LLM to count characters is unreliable - the right
shape is to have the model return the literal substring and let Python
locate it.

## Files

- `locate_entities.py` — entity span detection: PERSON, ORG, LOCATION, DATE.
- `pii_redaction.py` — PII span detection plus a simple redact step.

## When to use

- NER on customer support tickets to populate a contact graph.
- Preview a redaction on synthetic data.
- Highlighting claims or evidence in a longer document.

If you just want a typed object rather than spans, use
[`03_text_extraction/`](../03_text_extraction/).

## Run

Install `agno openai` and set `OPENAI_API_KEY`. Run from the repository root. Each script sends one to three example inputs to OpenAI and can incur charges.

Compare each returned span with the original string. The script reports the first exact occurrence and skips unmatched text. The second example sends a fictional message to the provider before redacting it. It prints a draft that can miss details. Use synthetic input and review the result.

```bash
python cookbook/23_data_labeling/04_text_span_labeling/locate_entities.py
python cookbook/23_data_labeling/04_text_span_labeling/pii_redaction.py
```
