# Team guides

Run from the Agno repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. The team leader, members and follow-up model can each make paid requests. Use sample prompts.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/99_docs/teams/debug_team.py
python cookbook/99_docs/teams/debug_team.py --cli
```

[Inspect a delegation](debug_team.py) to see which specialist answers the timing question and how many tokens the run reports. Treat debug logs as private because they may contain prompts and tool results. With `--cli`, ask where the workshop takes place next. Type `exit` to close the session. SQLite keeps local history in memory for this process.

```bash
python cookbook/99_docs/teams/followup_suggestions.py
python cookbook/99_docs/teams/followup_suggestions.py --stream
```

[Compare the completed result and the async stream](followup_suggestions.py). Look for three questions after the answer. The team uses `gpt-6.1-terra` for the main response and `gpt-5-mini` for the extra call. If that call produces no suggestions, the script still shows the answer.
