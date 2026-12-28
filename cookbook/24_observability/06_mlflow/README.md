# Compare MLflow traces

Run from the repository root with the Agno checkout installed. Use test prompts. The model calls can incur charges and MLflow may store inputs, tool results and responses.

Install `openai` and set `OPENAI_API_KEY` for both order lookups. For the OpenInference version, also install `openinference-instrumentation-agno opentelemetry-exporter-otlp-proto-http`.

## Start a local server

Install `mlflow>=3.6` and start a test server in a separate terminal.
Use a fresh directory for its tracking database.

```bash
mlflow server --backend-store-uri sqlite:///mlflow.db --host 127.0.0.1 --port 5000
```

## Check order A42

Start a fresh Python process for each example. Look for the order tool and the Tuesday shipping date. Run one script and inspect the trace at <http://127.0.0.1:5000>.
Set `MLFLOW_TRACKING_URI` to change the tracking server. Autologging
uses `MLFLOW_EXPERIMENT_NAME` or `Agno Agent`. The OTLP example uses
experiment ID 0.

```bash
python cookbook/24_observability/06_mlflow/mlflow_via_autolog.py
python cookbook/24_observability/06_mlflow/mlflow_via_openinference.py
```

## Trace an AgentOS request

For [the AgentOS server](mlflow_agent_os.py), install `"agno[os,mcp]" anthropic`
and set `ANTHROPIC_API_KEY`. Set `OS_SECURITY_KEY` to a fresh random secret.
This local demo calls Claude and the Agno documentation MCP server,
sends traces to MLflow and stores local data in `tmp/mlflow_assist.db`.
Keep the server on loopback. Stop both servers with Ctrl+C when finished. Their databases persist after shutdown.

```bash
python cookbook/24_observability/06_mlflow/mlflow_agent_os.py
```

In another terminal with the same key, ask Agno Assist a question.
Look for the documentation tool call and Claude response in MLflow.

```bash
curl --fail-with-body http://127.0.0.1:8000/agents/agno-assist/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=How do I define a tool in Agno?' \
  -F 'stream=false'
```
