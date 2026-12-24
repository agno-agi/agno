# Controlling workflow runs

Cancellation and copying run locally with Agno. Serialization also needs OpenAI’s Python package and SQLAlchemy, but makes no model calls. The event, metrics and CLI examples call OpenAI and may incur charges.

Run from the repository root in an active environment. Install the dependencies below and set `OPENAI_API_KEY` before running a model example.

```bash
uv pip install -U agno openai sqlalchemy
```

## Cancel a run between steps

The outline completion event supplies the run ID. The script cancels that run before drafting. Add `--continue` to let both steps finish.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_control/cancel_run.py
python cookbook/04_workflows/06_advanced_concepts/run_control/cancel_run.py --continue
```

## Customize a copy of a workflow

Compare the session, owner, step name and brief for the engineering and company newsletters. Change the audience on the copy and check that the original brief still addresses developers.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_control/deep_copy.py
```

## Reload a saved workflow by label

Inspect the name from `to_dict()`, the saved version and the reloaded step names. The script uses a temporary SQLite database and removes it on exit. No model runs.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_control/workflow_serialization.py
```

## Filter stored events while streaming

Two checks run in parallel before an editor reviews the result. Compare the `Live` and `Stored` lines. `events_to_skip` excludes selected events from storage. Remove `RunEvent.run_content` and compare the lists.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_control/event_storage.py
```

## Choose which agent events to stream

Run once with the default filter and again with `--include-agent`. The second run adds `RunContent` events. Both streams can include the terminal `RunCompleted` event.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_control/executor_events.py
python cookbook/04_workflows/06_advanced_concepts/run_control/executor_events.py --include-agent
```

## Compare step duration and token use

Run the two-step newsletter workflow and compare the time and tokens for Research and Edit. Try asking for more questions and observe how usage changes.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_control/metrics.py
```

## Run a workflow in a terminal or pipeline

In a terminal, enter a new release idea after the first checklist. Type `exit` to finish. Outside a terminal the script runs once. Set `WORKFLOW_CLI_PROMPT` to change the first request.

```bash
python cookbook/04_workflows/06_advanced_concepts/run_control/workflow_cli.py
```

## Call a running workflow

[`remote_workflow.py`](remote_workflow.py) needs a running AgentOS server. Check `AGNO_REMOTE_BASE_URL` and `AGNO_REMOTE_WORKFLOW_ID` before use. They default to `http://localhost:7777` and `qa-workflow`. The client sends two requests. Charges and persistence depend on the server configuration.
