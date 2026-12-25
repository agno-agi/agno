# Team metrics

Run from the repository root in an activated virtual environment. Set `OPENAI_API_KEY` privately. Model requests can incur charges, including member calls. Use fictional data.

## Read usage during a run

```bash
uv pip install -e libs/agno openai
python cookbook/03_teams/22_metrics/02_team_streaming_metrics.py
python cookbook/03_teams/22_metrics/05_team_eval_metrics.py
python cookbook/03_teams/22_metrics/06_loop_team_and_member_metrics.py
```

[Stream Team Usage](02_team_streaming_metrics.py) · The loop prints text as it arrives. Exhaust the stream to receive `TeamRunOutput` via `yield_run_output=True`. Its token count covers the leader and any auxiliary models. Check member responses separately for delegated usage.

[Measure the Cost of a Team Evaluation](05_team_eval_metrics.py) · The judge makes an extra request after the response. Compare `model` with `eval_model`. The leader total includes the evaluator. Add the member usage separately with the [recursive totals example](06_loop_team_and_member_metrics.py).

[Count Nested Team Tokens](06_loop_team_and_member_metrics.py) · Each team reports its own usage. The recursive helper visits the leader, the research team and any recorded agent runs, adding each total once. Missing provider usage can leave gaps. The printed model rows explain each total. Adding them again would double-count tokens.

For Azure, append `--azure` and set `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_DEPLOYMENT` privately. Choose a deployment that supports the Responses API. This mode sends each model request to Azure.

## Compare two turns in PostgreSQL

Set `COOKBOOK_DB_URL` privately to a disposable PostgreSQL database using a `postgresql+psycopg://` URL. The database must allow table creation. The example writes session records to `team_metrics_sessions`.

```bash
uv pip install -e libs/agno openai sqlalchemy "psycopg[binary]"
python cookbook/03_teams/22_metrics/03_team_session_metrics.py
```

[Accumulate Team Session Usage](03_team_session_metrics.py) · Each invocation uses a new session ID and keeps both questions together. `add_history_to_context=True` makes the first question available for the follow-up. The session token total includes the leader and members across both runs. The database keeps the records after the script exits. Ask about a third country to add another turn.

## Time one member tool

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data.

```bash
uv pip install -e libs/agno openai
```

[04_team_tool_metrics.py](04_team_tool_metrics.py) · Compare team, member and tool metrics for a single inventory lookup. Find the team and member token counts and the duration of the stock_count call. Try asking for pens. Timings vary.

```bash
python cookbook/03_teams/22_metrics/04_team_tool_metrics.py
```

## Compare a leader and a member

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges.

[01_team_metrics.py](01_team_metrics.py) · The leader asks Analyst to calculate a sales increase. Compare the leader’s message and run counts with the member run and session total. If the leader answers directly, the example reports that no member run was recorded.

```bash
python cookbook/03_teams/22_metrics/01_team_metrics.py
```
