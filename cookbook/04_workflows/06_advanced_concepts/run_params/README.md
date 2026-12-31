# Configure a workflow run

Run from the repository root in an active environment.

```bash
uv pip install -U agno openai
```

The metadata example runs locally. The other two call OpenAI once per normal run. Set `OPENAI_API_KEY` and expect possible charges. With context sharing enabled the model can see dependencies or session state. Keep private credentials out of those values.

## [Compare workflow, session and run metadata](./metadata_resolution.py)

Read the four tiers in order. A new session uses `free`, a returning session has `premium`, and the sync and async runs supply `enterprise` and `trial`. The project comes from the workflow and the region comes from the returning session.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_params/metadata_resolution.py
```

## [Configure a writing workflow at run time](./workflow_all_params.py)

Run once with the defaults and again with `--beginner`. Both runs share a 60-word limit and an example about counting books. The second changes the audience and tone and adds an onboarding tag. Use `--async-run` for the asynchronous path.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_params/workflow_all_params.py
```

## [Override workflow dependencies](./workflow_dependencies.py)

The default release is `v2`. Append `--preview` to request `v3` with barcode lookup. The audience stays the same. Only pass settings that can be shared with the model.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_params/workflow_dependencies.py
```
