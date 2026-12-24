# Complete examples

Pick a project and run it from the repository root.

| Project | First thing to try |
| --- | --- |
| [Metrics Desk](metrics_desk/) | Compare revenue across three regions using read-only SQL. |
| [Second Brain](second_brain/) | Remember a project decision and retrieve it in a new session. |
| [Team Brain](team_brain/) | Record a decision and see who made it. |
| [Wiki](wiki/) | File a page locally and search the Agno checkout. |

## Run a project

Use the [demo environment](../../scripts/demo_setup.sh) and set `OPENAI_API_KEY`.
Model requests cost money and can send prompts, retrieved content and tool
results to the provider. Try the bundled examples with sample data.

```bash
.venvs/demo/bin/python cookbook/01_examples/metrics_desk/run.py
```

The first three projects each have a command-line example in `run.py` and
an AgentOS server in the file named after the project. They use the same
agent and SQLite storage under `tmp/`. The wiki has its own [setup](wiki/README.md)
and starts a server with `wiki/run.py`.

Run one server at a time on port 7777. Stop it with Ctrl+C.
See the [test log](TEST_LOG.md) for what was verified locally.
