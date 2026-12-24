# Team Brain

The decision log lives in `tmp/team_brain.db`. In the CLI, the example
supplies Alice's name directly. Over MCP, AgentOS gets the author from
the caller's service account.

## Run locally

Use the [demo environment](../../../scripts/demo_setup.sh) and set
`OPENAI_API_KEY`. Requests can incur charges. From the repository root, run

```bash
.venvs/demo/bin/python cookbook/01_examples/team_brain/run.py
```

Look for Alice's decision in `decisions.md`. Repeat the command to check
that an identical line is stored just once. Try a different decision.

## Serve over MCP

```bash
.venvs/demo/bin/python cookbook/01_examples/team_brain/team_brain.py
```

The server prints local demo tokens for Alice and Bob. Keep them private.
Starting this script again replaces the previous demo tokens.

Connect an MCP client to `http://127.0.0.1:7777/mcp`. Use Alice's bearer
token to call `remember` with a decision. Switch to Bob's token and call
`recall` with a question about that decision. Check the author's name.

Press Ctrl+C to stop the server.
