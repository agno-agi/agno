# Chart Responses

Agno OS renders a fenced `chart` block in an agent's response as an interactive chart. The agent sends structured data to `create_chart`. `ChartTools` validates the data and returns a block the agent can include verbatim.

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
uv pip install -e 'libs/agno[os,sqlite]' openai
```

Set `OPENAI_API_KEY` before starting the server to send prompts or seed the dashboard. You can inspect [the server configuration](http://127.0.0.1:7777/config) without sending a prompt.

## Run

Run one server at a time on port 7777. Stop it with Ctrl+C. Model calls can incur charges. Open the chat page in Agno OS and
pick a quick prompt, or send one of the prompts listed below.

```bash
python cookbook/05_agent_os/35_chart_responses/agentos_chart_responses.py
python cookbook/05_agent_os/35_chart_responses/agentos_chart_team.py
python cookbook/05_agent_os/35_chart_responses/agentos_platform_dashboard.py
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

By default the dashboard uses existing activity. To populate an empty
database, stop the server and start it with `--seed` before the first chat.
This sends **twelve billable prompts** to OpenAI and can trigger extra model
calls for tool use.

```bash
python cookbook/05_agent_os/35_chart_responses/agentos_platform_dashboard.py --seed
```

Three workers run prompts for three users. The script backdates their
sessions across the last seven days. The Platform Dashboard agent then reads the deployment's own metrics with
`AgentOSTools` and charts them with `ChartTools`: tokens per day, model mix,
runs and latency per agent, and tool usage. The instructions require a data
fetch before every chart and map data shapes to chart types. Check the chart against the returned metrics.

Only the dashboard agent is served. The workers are plain agents used for
seeding. Process-wide tracing records their runs without them being
registered. Seeding is skipped when the database already has sessions. Sessions and traces persist under `35_chart_responses/tmp/agentos_platform_dashboard.db`. A failed worker stops seeding and any earlier sessions remain. Running `uvicorn agentos_platform_dashboard:app --app-dir cookbook/05_agent_os/35_chart_responses --port 7777` with your environment active serves the dashboard without seeding. Use a local test database and keep the server private.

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
