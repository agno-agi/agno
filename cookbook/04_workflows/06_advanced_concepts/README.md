# Control a workflow run

Start a library report in the background. A Python step reads five daily checkout counts. A second step adds them up. The caller polls the saved run while it works.

From the repository root, use an activated environment with Agno and SQLAlchemy. This example uses a temporary SQLite database and needs no model key.

```bash
uv pip install -e libs/agno sqlalchemy
python cookbook/04_workflows/06_advanced_concepts/background_execution/background_poll.py
```

Look for `COMPLETED` and `80 checkouts over 5 days.` Polling can miss a short-lived status. Change the last count from 14 to 20 and check for 86 checkouts.

## Choose what to run next

### Follow or interrupt a run

- [Background execution](background_execution/) compares polling with following a book club workflow over a WebSocket.
- [Long-running workflows](long_running/) show how to disconnect, reconnect and replay events from the same run.
- [Run control](run_control/) covers cancellation, saved events, metrics, serialization and a remote workflow.
- [Early stopping](early_stopping/) skips badge preparation when a workshop has too few seats. Try `--seats 24` to let the workflow finish.
- [Guardrails](guardrails/) check a science question before sending it to a quiz writer.

### Pass data between steps and runs

- [Previous step outputs](previous_step_outputs/) combine two earlier results to calculate a lunch order.
- [Structured input and output](structured_io/) validates a research request before a step runs.
- [File propagation](file_propagation/) passes a generated PDF to an analyst.
- [Run parameters](run_params/) compare workflow defaults, stored metadata and per-run overrides.
- [Session state](session_state/) builds a calendar across requests and tracks outstanding tasks.
- [History](history/) uses previous messages in a conversation or a routing decision.

### Combine workflows and agents

- [A workflow as a step](workflow_as_a_step/) runs two smaller workflows in parallel to find a weekly total and the busiest day.
- [Workflow tools](tools/) let an agent run a workflow with a topic and an audience.
- [Workflow agents](workflow_agent/) answer follow-up questions about a story created in the same session.

Each section lists its dependencies and commands. Examples that call model providers can incur charges. Use sample inputs when sending files or conversation history to a model.
