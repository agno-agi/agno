# Second Brain

Store a project decision in a dated note and index it by project.
Sessions, memories and notes persist in `tmp/second_brain.db`. The agent
defaults to user `owner`. A client can supply a different user ID. Notes
and entities are shared across users. This unauthenticated example is for
one local user with sample data.

## Run locally

Use the [demo environment](../../../scripts/demo_setup.sh) and set
`OPENAI_API_KEY`. Requests can incur charges. From the repository root, run

```bash
.venvs/demo/bin/python cookbook/01_examples/second_brain/run.py
```

Look for the locking decision and its reason in the second answer and in
`notes/quill.md`. Change the decision and see whether the note is updated.

## Serve over MCP

```bash
.venvs/demo/bin/python cookbook/01_examples/second_brain/second_brain.py
```

Connect an MCP client to `http://localhost:7777/mcp` and use `run_agent` with
the agent ID `second-brain`. Ask which locking strategy Quill uses.

Press Ctrl+C to stop the server.
