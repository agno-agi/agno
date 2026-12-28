# Follow a trace in SQLite

Run both examples from the repository root in a fresh Python process. Install the checkout and tracing dependencies in your development environment.

```bash
uv pip install -e libs/agno sqlalchemy openinference-instrumentation-agno 'opentelemetry-sdk<1.46'
```

## Start with a local order

[Trace an order](trace_order.py) runs two Python functions. It needs no model key or collector. If you have LiteLLM installed, the environment variable below tells it to use its bundled cost information.

```bash
LITELLM_LOCAL_MODEL_COST_MAP=True python cookbook/24_observability/00_quickstart/trace_order.py
```

Look for `Order A42 — Shipped on Tuesday`. The parent span covers the workflow. The two children show how long it took to look up the order and write the message.

```text
Order_update.run
  lookup_order.execute
  write_update.execute
```

Change `A42` in the call to `workflow.run` to `B15` to see a Friday shipment. The temporary database disappears when the script exits.

## Trace a model and a tool

[Trace a news request](trace_to_database.py) calls OpenAI and Hacker News. Install `openai` and `httpx`, then set `OPENAI_API_KEY`. Model requests can incur charges. The script saves prompts, responses and tool data in `tmp/traces.db`. Keep the database private.

```bash
python cookbook/24_observability/00_quickstart/trace_to_database.py
```

Look for the trace ID, model name and tool call. Run it twice and compare the IDs. The database keeps both traces and the script selects the current one by run ID.
