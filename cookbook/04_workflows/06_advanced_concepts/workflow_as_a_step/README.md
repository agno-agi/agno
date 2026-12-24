# Run one workflow inside another

Run these examples from the repository root with the demo environment activated. Both use local Python functions and need no API key.

## Trace a checkout

Look for depth 1 when Pricing adds shipping and depth 0 when Checkout prints a $25 total. Try `--direct` to pass the inner workflow directly instead of wrapping it in a named step.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/nested_workflow.py
```

## Run two workflows in parallel

Two workflows compute the ticket total and peak in parallel. A summary combines both values before the outer workflow reports 23 tickets and a peak of 8.

```bash
python cookbook/04_workflows/06_advanced_concepts/workflow_as_a_step/deeply_nested_workflow.py
```
