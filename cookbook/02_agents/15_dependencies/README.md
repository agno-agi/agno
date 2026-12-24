# dependencies

Examples for runtime dependency injection and dynamic runtime inputs.

## Files
- `dependencies_in_context.py` - Demonstrates dependencies in context.
- `dependencies_in_tools.py` - Demonstrates dependencies in tools.
- `dynamic_tools.py` - Demonstrates dynamic tools.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require optional local services (for example pgvector) or provider-specific API keys.

## Run
- `.venvs/demo/bin/python cookbook/02_agents/<directory>/<file>.py`

## Add context to a single request

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data.

```bash
uv pip install -e libs/agno openai
```

[dependencies_on_run.py](dependencies_on_run.py) · Pass a reader profile and a time budget to one agent run. The user prompt omits the reader and the available time. Change 15 minutes to five and compare the suggested exercise.

```bash
python cookbook/02_agents/15_dependencies/dependencies_on_run.py
```
