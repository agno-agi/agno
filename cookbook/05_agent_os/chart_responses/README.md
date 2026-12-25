# Chart Responses

Agno OS renders a fenced ```chart block in an agent's markdown response as an
interactive chart. `ChartTools` owns the schema, validation, and formatting:
the agent calls `create_chart` with structured data, the tool returns the
fenced block, and the agent includes it verbatim. No chart-schema prompt
engineering is needed, the toolkit ships its own usage instructions.

```python
from agno.agent import Agent
from agno.tools.chart import ChartTools

agent = Agent(model="openai:gpt-6.1-terra", tools=[ChartTools()])
```

Supported chart types: `bar`, `line`, `area`, `pie`, `bar-horizontal`,
`bar-stacked`, `area-stacked`.

## Files

| File | What it teaches |
|---|---|
| `agentos_chart_responses.py` | The smallest setup: one agent with ChartTools, served through AgentOS with quick prompts. |
| `agentos_chart_team.py` | A Team whose members each own a data tool and ChartTools; the leader assembles one multi-chart report. |
| `agentos_platform_dashboard.py` | An agent that chains AgentOSTools and ChartTools to chart real platform metrics from its own database. |

## Prerequisites

```bash
./scripts/demo_setup.sh
export OPENAI_API_KEY=...
```

## Run

Run one server at a time on port 7777. Stop it with Ctrl+C. Model calls can incur charges. Open the chat page in Agno OS and
pick a quick prompt, or send one of the prompts listed below.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/chart_responses/agentos_chart_responses.py
.venvs/demo/bin/python cookbook/05_agent_os/chart_responses/agentos_chart_team.py
.venvs/demo/bin/python cookbook/05_agent_os/chart_responses/agentos_platform_dashboard.py
```

### agentos_chart_responses.py

Supply the values in the prompt. Try “Plot 12 runs on Monday, 18 on Tuesday
and 14 on Wednesday.” Compare all three values in the returned chart.
SQLite keeps the conversation in `tmp/agentos_chart_responses.db`.

The revenue quick prompt asks for the total as a headline value, which the
chart card shows beside the title.

### agentos_chart_team.py

The Growth Review Team delegates to a Usage Analyst and a Cost Analyst. Each
member calls its own data tool (`get_daily_usage`, `get_spend_by_model`) and
charts the result. The leader includes every member chart block verbatim and
closes with a summary that ties usage to cost. The tools simulate one to 90
days ending today. Prices and model shares are illustrative. The team saves
its conversation in `tmp/agentos_chart_team.db`.

Try: "Review the last 30 days of usage and cost."

### agentos_platform_dashboard.py

On first script execution against an empty database, three worker agents on different models and tools run twelve
prompts for three users, and their sessions are backdated across the last seven
days. The Platform Dashboard agent then reads the deployment's own metrics with
`AgentOSTools` and charts them with `ChartTools`: tokens per day, model mix,
runs and latency per agent, and tool usage. The instructions require a data
fetch before every chart and map data shapes to chart types. Check the chart against the returned metrics.

Only the dashboard agent is served. The workers are plain agents used for
seeding; tracing is process-wide, so their runs are recorded without being
registered. Seeding is skipped when the database already has sessions. Sessions and traces persist under `chart_responses/tmp/agentos_platform_dashboard.db`. A failed worker stops seeding and any earlier sessions remain. Running `uvicorn agentos_platform_dashboard:app --app-dir cookbook/05_agent_os/chart_responses --port 7777` with your environment active serves the dashboard without seeding. Use a local test database and keep the server private.

Try: "Chart token usage by day and the model mix."

## Notes

- Keep chart data compact. The toolkit rejects empty data, non-flat rows, and
  series keys that are missing or non-numeric, and returns a validation error
  the model can act on.
- Pass `value` to show a preformatted headline figure beside the chart title,
  such as a total or the latest value ("200M", "$22.3K", "94%"). The toolkit
  tells the model to leave it out when no single number summarizes the chart.
- Numbers passed as strings are coerced to numbers for series keys, so a model
  that stringifies values still produces a valid chart.
- When a Team assembles member charts, instruct the leader to include the
  fenced blocks verbatim. The leader has no ChartTools of its own in the team
  example; it only composes.
