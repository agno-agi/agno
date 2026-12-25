# Resume a reviewed greeting

Set `OPENAI_API_KEY` in your environment. Model calls may incur charges. Each example keeps the run in temporary SQLite storage only until the script exits.

Run from the repository root in an active Python environment.

```bash
uv pip install -U "agno[sqlite]" openai
python cookbook/04_workflows/08_human_in_the_loop/confirmation/04_step_continued_event.py
```

- [04_step_continued_event.py](./04_step_continued_event.py) Approve a greeting step and watch the stream report StepContinued. Type `y` to see `StepContinued` before the greeting or press Enter to cancel before the model runs.
