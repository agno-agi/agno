# Scenario testing

[vegetarian_recipe.py](vegetarian_recipe.py) gives a simulated diner a chef
and asks a judge to check the conversation. The judge looks for a vegetarian
dinner, ingredients, cooking steps and at most two follow-up questions.

Run from the repository root in an activated virtual environment. Set
`OPENAI_API_KEY` first. The chef, user simulator and judge can all make paid
calls. Use synthetic prompts. Set `LANGWATCH_API_KEY` only if you want to
enable LangWatch monitoring.

```bash
uv pip install -U agno openai langwatch-scenario
python cookbook/92_integrations/scenario/vegetarian_recipe.py
```

The adapter passes the newest user message and the Scenario thread ID to
Agno. The chef replays earlier turns from `InMemoryDb` with `store=False` on
OpenAI Responses. Scenario uses its own model setting for the other two roles.

A passing scenario prints a confirmation. A failed scenario exits with an
error. To use the same conversation in an async test, import `evaluate` and
check its boolean result.
