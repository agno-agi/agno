# Stop a loop with CEL

These examples run locally without credentials.

Run from the repository root in an active Python environment.

```bash
uv pip install -U agno cel-python
python cookbook/04_workflows/07_cel_expressions/loop/cel_compound_exit.py
python cookbook/04_workflows/07_cel_expressions/loop/cel_content_keyword.py
python cookbook/04_workflows/07_cel_expressions/loop/cel_iteration_limit.py
python cookbook/04_workflows/07_cel_expressions/loop/cel_step_outputs_check.py
```

- [cel_compound_exit.py](./cel_compound_exit.py) Require two successful passes before stopping a review loop. Watch for two word counts and two reviews. The exit expression combines successful execution with the iteration count.
- [cel_content_keyword.py](./cel_content_keyword.py) Edit a draft until the latest result contains a completion marker. The second edit ends with `DONE`, which stops the loop before it reaches its limit.
- [cel_iteration_limit.py](./cel_iteration_limit.py) End a writing loop after two passes despite a higher iteration limit. Compare the two printed drafts. The iteration check stops the loop after the second version.
- [cel_step_outputs_check.py](./cel_step_outputs_check.py) Stop when a named review step approves a draft. Watch the review change from a missing date to approval. The archive runs last, so the expression looks up the review by name.
