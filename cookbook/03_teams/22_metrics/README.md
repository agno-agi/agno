# metrics

Examples for team-level metrics: run metrics, streaming metrics, session metrics, and tool call timing.

## Files
- `01_team_metrics.py` - Team, session, and member-level execution metrics.
- `02_team_streaming_metrics.py` - Capturing metrics from team streaming responses with per-model detail breakdown.
- `03_team_session_metrics.py` - Session-level metrics that accumulate across multiple team runs.
- `04_team_tool_metrics.py` - Tool execution timing and member-level metrics.
- `05_team_eval_metrics.py` - Eval-model metrics from post-hooks (eval_model key in run details).
- `06_loop_team_and_member_metrics.py` - Loop the team leader's metrics and each member's metrics, recurse for nested teams, and compute the full run total.

## Prerequisites
- Load environment variables with `direnv allow` (including `OPENAI_API_KEY`).
- Create the demo environment with `./scripts/demo_setup.sh`, then run cookbooks with `.venvs/demo/bin/python`.
- Some examples require PostgreSQL (`./cookbook/scripts/run_pgvector.sh`).

## Run
- `.venvs/demo/bin/python cookbook/03_teams/22_metrics/<file>.py`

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
