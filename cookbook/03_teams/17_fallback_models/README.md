# Team fallback models

Run from the repository root in an activated virtual environment. Set both `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` privately. A backup provider can receive prompts, prior messages and tool results. Requests to either provider can incur charges. Use sample data you can send to both.

```bash
uv pip install -e libs/agno openai anthropic
python cookbook/03_teams/17_fallback_models/basic_fallback.py
python cookbook/03_teams/17_fallback_models/error_specific_fallbacks.py
```

[Team Leader Fallback](basic_fallback.py) · The leader normally completes the task with OpenAI. For an eligible failure after retries, Agno can try Claude. Check the printed model IDs. Members still call OpenAI. A member failure does not switch the leader to its backup. Authentication failures such as 401 or 403 surface directly.

[Choose a Backup by Error](error_specific_fallbacks.py) · A rate limit selects `gpt-5.4-mini` and then Claude Sonnet. A context overflow selects Sonnet. Other eligible provider failures use Claude Haiku. A specific list takes precedence over `on_error` and does not extend it. Ordinary authentication errors surface directly. Members have their own models. A healthy primary can answer without using any backup.

Compare the two announcements. The first moves the date to Friday. The second changes the venue to the library. Both keep the 10 AM start and should leave out the tentative lunch. Change one fact and run the example again.
