# Stop a workflow on a matching phrase

Check a science question in an async workflow step. A match returns `StepOutput(stop=True)` and skips the quiz writer.

Set `OPENAI_API_KEY` in an activated environment. The default question matches a configured phrase. The second command can incur model charges.

```bash
uv pip install -U agno openai
python cookbook/04_workflows/06_advanced_concepts/guardrails/prompt_injection.py
python cookbook/04_workflows/06_advanced_concepts/guardrails/prompt_injection.py "Why is the sky blue?"
```

Look for the reason the workflow stopped, then a multiple-choice quiz. The guardrail checks input for literal phrases. It can flag harmless questions and miss differently worded requests.
