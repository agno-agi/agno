# Common Expression Language (CEL) in workflows

Control a workflow with short CEL expressions. All 14 examples run locally with deterministic Python steps and require no model or credentials.

From the repository root with your environment active, try a condition that selects a queue.

```bash
uv pip install -U agno cel-python
python cookbook/04_workflows/07_cel_expressions/condition/cel_additional_data.py
```

- [Conditions](./condition/) use inputs, previous results or session state to choose a branch.
- [Loops](./loop/) stop on a marker, a review result or an iteration count.
- [Routers](./router/) select a named step or an indexed choice.
