# AgentOS Tools

AgentOSTools gives an agent a read-only ops view of the AgentOS it runs on:
usage, latency, failures, tool statistics, schedules, eval history, pending
approvals and runtime-built components. The toolkit takes the database, never
the AgentOS instance — agents are constructed before the OS, so every tool
reads only from `db`.

## Files

| File | What it teaches |
|---|---|
| `platform_ops_agent.py` | Generate traced activity with a worker agent, then answer platform questions with an ops agent using AgentOSTools. |

## Prerequisites

Set `OPENAI_API_KEY`. From the repository root, install the local checkout in your active virtual environment. The worker and summary requests can incur charges.

```bash
uv pip install -e "libs/agno[os,sqlite]" openai
```

## Run platform_ops_agent.py

```bash
python cookbook/05_agent_os/25_agentos_tools/platform_ops_agent.py
```

The worker multiplies 41 by 73 and adds 12 and 30 in a fresh session.
Look for `research-worker` traces, the tools used and the daily session
and token counts. The operations agent then summarizes platform activity.
Each invocation adds records to `25_agentos_tools/tmp/platform_ops.db`.

To inspect the aggregates again without a model key or another worker run,
use the same database and run the report.

```bash
python cookbook/05_agent_os/25_agentos_tools/platform_ops_agent.py --report
```

For an ASGI server without the demo requests, run `uvicorn platform_ops_agent:app --app-dir cookbook/05_agent_os/25_agentos_tools --port 7777` with that environment active. Check `http://127.0.0.1:7777/config` for `platform-ops`. Stop with Ctrl+C. Keep this example local.

## Notes

- No tool mutates platform state; schedule, approval and component management
  are deliberately not exposed. The one write is the metrics rollup refresh
  inside `get_platform_metrics` (derived data, no user content). The tools read
  the database directly, so AgentOS endpoint scopes do not apply — expose the
  ops agent to operators, and trim surfaces with the enable flags for wider
  audiences.
- Sensitive payloads are never returned: span attributes, approval tool
  arguments and schedule run input/output can hold conversation content and are
  excluded from every tool result.
- Per-surface flags (`metrics`, `traces`, `schedules`, `evals`, `components`,
  `approvals`) control which tools a deployment exposes.
- On SQLite, `p95_duration_ms` is reported as null (no SQL percentile support);
  PostgreSQL reports real percentiles. The payload says so when it applies.
