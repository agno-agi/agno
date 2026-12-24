# Custom workflow steps

Start with `step_with_additional_data.py`. It calls OpenAI and may incur charges. The metadata is included in the planning prompt, so use fictional details.

Run from the repository root in an active environment. Install the dependencies below and set `OPENAI_API_KEY` before running a model example.

```bash
uv pip install -U agno openai
```

## Pass editorial metadata to a function step

The planner combines the initial topic, previous research and `additional_data`. Change `priority` to `normal`, or run with `--async` to stream the research and plan as separate steps.

```bash
python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_additional_data.py
python cookbook/04_workflows/01_basic_workflows/02_step_with_function/step_with_additional_data.py --async
```

## Related examples

- [Function executor](step_with_function.py)
- [Class-based executor](step_with_class.py)

These examples also use web search and SQLite. Install `ddgs` and `sqlalchemy` before running them. They can make external requests and write local database files.
