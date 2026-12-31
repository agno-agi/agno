# Structured Extraction

Turn conflicting prose into a typed record after applying explicit source,
amendment, and cancellation rules.

## Files

- `reconcile_fields.py` — extracts the operative account record from signed documents
  and non-operative drafts.
- `conflicting_fields.py` — resolves each shipment field using source-specific
  precedence and reconciles discarded evidence with an audit checksum.
- `nested_records.py` — reconciles amended items and shipments into a sorted
  nested object.

## When to use

Use typed extraction when correctness is the complete structured object, not a
plausible prose summary. Include precedence rules in the policy and score every
field; easy, conflict-free records often saturate and conceal the useful band.

This builds on bounded repairs in [`23_code_fixes/`](../23_code_fixes/).
Continue to [`25_support_triage/`](../25_support_triage/) for precedence-heavy
classification and escalation.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every model call uses `OpenAIResponses` with
`gpt-6.1-terra`.

```bash
python cookbook/22_environments/24_structured_extraction/reconcile_fields.py
python cookbook/22_environments/24_structured_extraction/conflicting_fields.py
python cookbook/22_environments/24_structured_extraction/nested_records.py
```
