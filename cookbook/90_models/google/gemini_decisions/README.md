# Gemini Decisions

Use a single Gemini request to classify a checkout outage. Set `GOOGLE_API_KEY` and check access to `gemini-decision-1`. Run from the repository root in an active environment. The request can incur charges.

```bash
uv pip install agno
python cookbook/90_models/google/gemini_decisions/basic.py
```

Look for an urgency probability, a team and a severity rating. Change the [ticket](basic.py) to a question about a discount and compare the probabilities. Add `--async` to try the asynchronous client.

Compare the same task with [OpenAI Decisions](../../openai/decisions/) or [TypeSafe Jev](../../typesafe/).
