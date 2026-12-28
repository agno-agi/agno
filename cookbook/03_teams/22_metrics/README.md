# Team metrics

Run from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Model requests can incur charges, including member calls. Use fictional data.

## Compare a leader, a member and a tool

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/22_metrics/team_metrics.py
python cookbook/03_teams/22_metrics/team_tool_metrics.py
```

- [Calculate a sales increase](team_metrics.py). Compare the leader’s usage and the Analyst’s usage with the session total. If the leader answers directly, the script reports that no member ran.
- [Check the inventory](team_tool_metrics.py). Look for 42 pencils and the duration of the Clerk’s `stock_count` call. Try asking for pens.

## Follow the session total over two turns

```bash
python cookbook/03_teams/22_metrics/team_session_metrics.py
```

[Ask about two capitals](team_session_metrics.py). The second question relies on the first. Check that the session total includes both turns and any delegated calls. Each invocation starts a fresh session in an in-memory SQLite database.

To keep the session, install `psycopg[binary]`, set `COOKBOOK_DB_URL` to a disposable PostgreSQL database using a `postgresql+psycopg://` URL and append `--postgres`. The database must allow table creation. The records remain in `team_metrics_sessions`.

## Read usage during a run

```bash
python cookbook/03_teams/22_metrics/team_streaming_metrics.py
python cookbook/03_teams/22_metrics/team_eval_metrics.py
python cookbook/03_teams/22_metrics/loop_team_and_member_metrics.py
```

[Stream Team Usage](team_streaming_metrics.py) · The loop prints text as it arrives. Exhaust the stream to receive `TeamRunOutput` via `yield_run_output=True`. Its token count covers the leader and any auxiliary models. Check member responses separately for delegated usage.

[Measure the Cost of a Team Evaluation](team_eval_metrics.py) · The judge makes an extra request after the response. Compare `model` with `eval_model`. The leader total includes the evaluator. Add the member usage separately with the [recursive totals example](loop_team_and_member_metrics.py).

[Count Nested Team Tokens](loop_team_and_member_metrics.py) · Each team reports its own usage. The recursive helper visits the leader, the research team and any recorded agent runs, adding each total once. Missing provider usage can leave gaps. The printed model rows explain each total. Adding them again would double-count tokens.

For Azure, run `loop_team_and_member_metrics.py` with `--azure` and set `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_DEPLOYMENT` privately. Choose a deployment that supports the Responses API. This mode sends each model request to Azure.
