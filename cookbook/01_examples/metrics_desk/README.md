# Metrics Desk

The first run adds five sample orders to `tmp/metrics_desk/orders.db`.
The setup leaves existing rows alone and repopulates an empty table.
The analyst runs SQL through a read-only connection.
Sessions are stored separately in `tmp/metrics_desk.db`. The query and
results can reach the model and the caller. Use fictional data.

## Run locally

Use the [demo environment](../../../scripts/demo_setup.sh) and set
`OPENAI_API_KEY`. Requests can incur charges. From the repository root, run

```bash
.venvs/demo/bin/python cookbook/01_examples/metrics_desk/run.py
```

The July 21 totals should be US 512.00, EMEA 96.25 and APAC 78.40.
Compare the answer with the SQL. Change the date to July 20 and try again.

## Serve over MCP

```bash
.venvs/demo/bin/python cookbook/01_examples/metrics_desk/metrics_desk.py
```

Connect an MCP client to `http://127.0.0.1:7777/mcp` and ask
`ask_metrics` for order counts by day. This local server has no authentication.

Press Ctrl+C to stop the server.
