# Support Triage

Route tickets by active impact, precedence, and requested action. Quoted,
hypothetical, negated, and resolved issues must not steal the queue.

## Files

- `classify_tickets.py` — applies a queue precedence ladder to mixed tickets.
- `precedence_rules.py` — derives queue, severity, and response target together.
- `ambiguous_tickets.py` — separates the requested action from safety overrides.

## When to use

Use this pattern when production routing rules are explicit enough to encode in
the policy and verify as typed fields. Include multi-issue and non-operative
evidence: clean one-intent tickets commonly produce a useless full grid.

This follows typed reconciliation in
[`24_structured_extraction/`](../24_structured_extraction/). Continue to
[`26_multi_step_tools/`](../26_multi_step_tools/) when successful routing
depends on a sequence of read-only tool executions.

## Run

Set `OPENAI_API_KEY` before running these examples. Model calls incur charges.
Every model call uses `OpenAIResponses` with
`gpt-6.1-terra`.

```bash
python cookbook/22_environments/25_support_triage/classify_tickets.py
python cookbook/22_environments/25_support_triage/precedence_rules.py
python cookbook/22_environments/25_support_triage/ambiguous_tickets.py
```
