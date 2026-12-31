# Decide when a workflow loop should stop

Each `Loop` runs its steps before checking `end_condition`. Returning `True` ends the loop. Set `max_iterations` to cap the work even when the condition stays false.

## Carry a value forward

Start with the [local score example](loop_iterative_accumulation.py). Run from the repository root in an activated Python environment. It needs no API key or model.

```bash
uv pip install -U agno fastapi
python cookbook/04_workflows/03_loop_execution/loop_iterative_accumulation.py
```

Look for `35 + 10 = 45`, then `45 + 10 = 55`. With `forward_iteration_output=True`, the second pass reads 45 from `get_last_step_content()`. Try starting at 40 to finish after one pass. Starting at `-100` reaches the ten-pass cap before the score reaches 50.

## Repeat a research step

Both research examples require `OPENAI_API_KEY`. They can send queries to Hacker News and web search through DDGS. Each pass can incur model charges. Both stop after at most three passes and then run a final writing step.

```bash
uv pip install -U agno fastapi openai ddgs
python cookbook/04_workflows/03_loop_execution/loop_basic.py
python cookbook/04_workflows/03_loop_execution/loop_with_parallel.py
```

- [Check for two links](loop_basic.py) looks at headlines first, then uses web search to supplement the notes. Watch the printed link count. The check compares URL strings and cannot establish source quality.
- [Look for agreement](loop_with_parallel.py) starts both searches together. An analyst reviews both results and returns an `Analysis` with `ready` and `notes`. The writer describes any evidence gap if `ready` is still false when the loop stops.

Try setting `max_iterations=1` in a research example. The writer still receives the last pass. For a single round of research, see [parallel steps](../04_parallel_execution/parallel_basic.py).
