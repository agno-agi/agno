# Team fallback models

Run from the repository root in an activated virtual environment. Set both `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` privately. A backup provider can receive prompts, prior messages and tool results. Requests to either provider can incur charges. Use sample data you can send to both.

```bash
uv pip install -e libs/agno openai anthropic
python cookbook/03_teams/17_fallback_models/01_basic_fallback.py
python cookbook/03_teams/17_fallback_models/02_error_specific_fallbacks.py
```

[Team Leader Fallback](01_basic_fallback.py) · The leader normally completes the task with OpenAI. For an eligible failure after retries, Agno can try Claude. Check the printed model IDs. Members still call OpenAI. A member failure does not switch the leader to its backup. Authentication failures such as 401 or 403 surface directly.

[Choose a Backup by Error](02_error_specific_fallbacks.py) · A rate limit selects `gpt-5.4-mini` and then Claude Sonnet. A context overflow selects Sonnet. Other eligible provider failures use Claude Haiku. A specific list takes precedence over `on_error` and does not extend it. Ordinary authentication errors surface directly. Members have their own models. A healthy primary can answer without using any backup.

Try another set of workshop notes. Compare the announcement with the confirmed details. The members can make separate requests. The leader's fallback list applies only to the leader.
