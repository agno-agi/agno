# Observability

Follow one agent run from the initial request to the model and tool calls.
Start with a local trace, then choose a destination for your traces.

## Inspect a local trace

Use the [demo environment](../../scripts/demo_setup.sh) and set
`OPENAI_API_KEY`. [trace_to_database.py](trace_to_database.py) calls OpenAI
and Hacker News and stores run details in `tmp/traces.db`. Model calls can
incur charges. Use test prompts because spans may capture inputs and outputs.

From the repository root, run the following commands.

```bash
uv pip install --python .venvs/demo/bin/python openinference-instrumentation-agno 'opentelemetry-sdk<1.46'
.venvs/demo/bin/python cookbook/24_observability/trace_to_database.py
```

Look for the trace ID and the model and tool calls under the agent span.
Change the question and run the script again. Each run prints its own span
tree. Earlier traces remain in SQLite, including any recorded prompts and
tool results. Keep the database private.

## Choose an exporter

Run examples in separate processes. Several configure tracing globally for
the duration of the process. Install the provider SDK and supply the credentials
for a test project. Check the collector URL and region before sending data.
Exporters may transmit prompts, tool results and user identifiers.
Use a clean shell for each project. Existing OTLP trace settings can
override a script’s collector or headers. Keep cloud credentials out of
the local Phoenix example.

| Destination | Example and configuration |
| --- | --- |
| Arize Phoenix | [Local collector](arize_phoenix_via_openinference_local.py) on port 6006, [cloud collector](arize_phoenix_via_openinference.py) or [multiple projects](arize_phoenix_moving_traces_to_different_projects.py). For cloud, set `PHOENIX_API_KEY` and `PHOENIX_COLLECTOR_ENDPOINT`. |
| Langfuse | [OpenInference](langfuse_via_openinference.py), [structured output](langfuse_via_openinference_response_model.py) or [OpenLIT](langfuse_via_openlit.py). Set `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`. The linked OpenInference example uses the EU endpoint and OpenLIT uses the US endpoint. Choose the endpoint for your project. The OTLP headers request Langfuse v4 ingestion. |
| MLflow | [Autolog](mlflow_via_autolog.py) or [OpenInference](mlflow_via_openinference.py) with a local tracking server on port 5000. For OTLP, use MLflow 3.6 or later with a SQL-backed store and experiment 0. |
| LangSmith | [OpenInference](langsmith_via_openinference.py) uses `LANGSMITH_ENDPOINT`, `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT`. |
| Latitude | [OpenInference](latitude_via_openinference.py) uses `LATITUDE_API_KEY` and `LATITUDE_PROJECT`. |
| Logfire | [OpenInference](logfire_via_openinference.py) uses `LOGFIRE_WRITE_TOKEN` and the EU endpoint. |
| Opik | [OpenInference](opik_via_openinference.py) reads your OTLP exporter configuration. |
| Provider SDKs | [AgentOps](agent_ops.py), [Confident AI](confident_ai.py), [Langtrace](langtrace_op.py), [LangWatch](langwatch_op.py), [Maxim](maxim_ops.py), [The Context Company](the_context_company.py), [Traceloop](traceloop_op.py) and [Weave](weave_op.py). |

## Follow a sample order

The support agent checks order A42 with a local Python function. Look for
`order_status` and the Tuesday shipping date in the trace. The model still
runs remotely. Use `OPENAI_API_KEY` for the following examples unless they
specify another model. Install the package for your chosen destination.

| Script | Additional packages | Test project settings |
| --- | --- | --- |
| [AgentOps](agent_ops.py) | `agentops` | `AGENTOPS_API_KEY` |
| [Weave](weave_op.py) | `weave` | `WANDB_API_KEY`, project `agno` |
| [Confident AI](confident_ai.py) | `confident-trace` | `CONFIDENT_API_KEY`. For EU projects set `CONFIDENT_OTEL_ENDPOINT=https://eu.otel.confident-ai.com/v1/traces`. |
| [LangWatch](langwatch_op.py) | `langwatch openinference-instrumentation-agno` | `LANGWATCH_API_KEY` |
| [The Context Company](the_context_company.py) | `"contextcompany[agno]>=1.9.1"` | `TCC_API_KEY` |

AgentOps and Weave each trace one story prompt. Confident AI groups a
draft and a revision into a single turn. The second prompt includes the
draft explicitly. The Context Company example attaches sample identifiers.

For LangSmith, Latitude and MLflow over OTLP, install the HTTP exporter.
Use the LangSmith API origin for your project, either
`https://eu.api.smith.langchain.com` or `https://api.smith.langchain.com`.

```bash
uv pip install --python .venvs/demo/bin/python openinference-instrumentation-agno opentelemetry-exporter-otlp-proto-http
.venvs/demo/bin/python cookbook/24_observability/langsmith_via_openinference.py
```

### MLflow

Install `mlflow>=3.6` and start a test server in a separate terminal.
Use a fresh directory for its tracking database.

```bash
mlflow server --backend-store-uri sqlite:///mlflow.db --host 127.0.0.1 --port 5000
```

Run one script and inspect the trace at <http://127.0.0.1:5000>.
Set `MLFLOW_TRACKING_URI` to change the tracking server. Autologging
uses `MLFLOW_EXPERIMENT_NAME` or `Agno Agent`. The OTLP example uses
experiment ID 0.

```bash
.venvs/demo/bin/python cookbook/24_observability/mlflow_via_autolog.py
.venvs/demo/bin/python cookbook/24_observability/mlflow_via_openinference.py
```

For [the AgentOS server](mlflow_agent_os.py), install `"agno[os,mcp]" anthropic`
and set `ANTHROPIC_API_KEY`. Set `OS_SECURITY_KEY` to a fresh random secret.
This local demo calls Claude and the Agno documentation MCP server,
sends traces to MLflow and stores local data in `tmp/mlflow_assist.db`.
Keep the server on loopback and stop it with Ctrl+C.

```bash
.venvs/demo/bin/python cookbook/24_observability/mlflow_agent_os.py
```

In another terminal with the same key, ask Agno Assist a question.
Look for the documentation tool call and Claude response in MLflow.

```bash
curl --fail-with-body http://127.0.0.1:8000/agents/agno-assist/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=How do I define a tool in Agno?' \
  -F 'stream=false'
```

### Compare an agent and a team

Install `openlit` and run [OpenLIT](openlit_agent.py) with `--console`
to inspect spans in your terminal. Add `--team` to see delegation.
Without `--console`, start an OTLP HTTP collector on port 4318. Use
`--custom` for an explicit OpenTelemetry provider with the HTTP exporter.

```bash
.venvs/demo/bin/python cookbook/24_observability/openlit_agent.py --console
.venvs/demo/bin/python cookbook/24_observability/openlit_agent.py --console --team
```

For [LangDB](langdb.py), install `"pylangdb[agno]" openai`, set
`LANGDB_API_KEY` and `LANGDB_PROJECT_ID`, and set `LANGDB_API_BASE_URL`
to your region's gateway, such as `https://api.us-east-1.langdb.ai`.
The gateway supplies model access. Check that your project supports
`openai/gpt-4.1` and, for the team leader, `xai/grok-4`.

```bash
.venvs/demo/bin/python cookbook/24_observability/langdb.py
.venvs/demo/bin/python cookbook/24_observability/langdb.py --team
```

## Trace a single agent and a team

Use a test project. The commands below send prompts to OpenAI and can export
prompts, tool results and answers to a tracing service. They can incur charges.
A successful answer only confirms that the model replied. Check your project
separately to confirm delivery. Run each command in a fresh process because
the SDKs can instrument the whole application.

### Maxim

Install `maxim-py`, `yfinance` and `openai`. Set `MAXIM_API_KEY`,
`MAXIM_LOG_REPO_ID` and `OPENAI_API_KEY`. Start with the
[stock lookup](maxim_agent.py) and compare the printed tool name with the
trace. It requests a public quote from Yahoo Finance.

```bash
.venvs/demo/bin/python cookbook/24_observability/maxim_agent.py
```

For a [team conversation](maxim_ops.py), also install `ddgs`. Ask about a
public company’s stock price, then ask for recent news. The team keeps the
conversation in memory until you type `exit`. Look for the delegated agents’
calls in Maxim. A separate team leader span may be absent. Ending the
conversation does not remove traces from your project.

```bash
.venvs/demo/bin/python cookbook/24_observability/maxim_ops.py
```

### Traceloop

Install `traceloop-sdk` and `openai`. Set `TRACELOOP_API_KEY` and
`OPENAI_API_KEY`. Start with the [same question](traceloop_agent.py) in
two processes. Compare `agno_agent` with `agno_dev`. The second run asks
the SDK to export spans without batching. It still sends traces.

```bash
.venvs/demo/bin/python cookbook/24_observability/traceloop_agent.py
.venvs/demo/bin/python cookbook/24_observability/traceloop_agent.py --no-batch
```

Choose one more example to inspect.

| Script | Look for |
| --- | --- |
| [Team](traceloop_team.py) | Compare the member response count with the calls to Researcher and Writer in `agno_team`. The leader decides which members to call. |
| [Workflow](traceloop_op.py) | The `data_analysis_pipeline` span in `agno_workflows`. |
| [Async agent](traceloop_async.py) | The `get_weather` call in `agno_async`. The tool uses a local sample forecast. The model and tracing requests still use external services. |

```bash
.venvs/demo/bin/python cookbook/24_observability/traceloop_team.py
.venvs/demo/bin/python cookbook/24_observability/traceloop_op.py
.venvs/demo/bin/python cookbook/24_observability/traceloop_async.py
```

For longer runs, compare [team traces](teams/) with [workflow traces](workflows/).

## Historical example

The [Atla example](https://github.com/agno-agi/agno/blob/8f36eaf2d18e91afa7b327eec66a3cd3685dcb87/cookbook/observability/atla_op.py) is retained for historical reference.
The hosted service has shut down. Run [the local trace example](trace_to_database.py) instead.
