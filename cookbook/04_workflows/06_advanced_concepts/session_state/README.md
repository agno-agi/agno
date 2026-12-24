# Workflow session state

State lasts for one process. Start with `rename_session.py`, `state_in_function.py` or `state_in_router.py --tasks` to run locally with just Agno. Other commands call OpenAI and may incur charges. Use fictional data.

Run from the repository root in an active environment. Install the dependencies below and set `OPENAI_API_KEY` before running a model example.

```bash
uv pip install -U agno openai
```

## Name a saved workflow session

The first run creates a session. `autogenerate=True` combines the workflow description and timestamp. The script then sets and reads back a custom name. Try changing the description.

```bash
python cookbook/04_workflows/06_advanced_concepts/session_state/rename_session.py
```

## Build a calendar across workflow runs

The first step schedules a topic. The second reads all weeks from `run_context.session_state`. Compare the default with `--stream`, which yields one line at a time. Both run locally.

```bash
python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_function.py
python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_function.py --stream
```

## Track applications across workflow runs

One agent extracts a job application. The next calls tools to save the record and list the roles. Use fictional notes and try adding a status change for the same role.

```bash
python cookbook/04_workflows/06_advanced_concepts/session_state/job_application_tracker.py
```

## Greet a customer once per session

The evaluator checks `greeted`. Each branch forwards the original question to the assistant. Change the second session ID to see another welcome.

```bash
python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_condition.py
```

## Remember a routing preference

After a welcome, the selector remembers the technical style for two questions. The last request switches to friendly. Run with `--tasks` to route local task commands without a model.

```bash
python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_router.py
python cookbook/04_workflows/06_advanced_concepts/session_state/state_in_router.py --tasks
```

## Edit a shared list with agent tools

Add milk and bread, remove milk and clear the list. The Python step reads the actual list after each agent run. Try adding milk twice.

```bash
python cookbook/04_workflows/06_advanced_concepts/session_state/state_with_agent.py
```

## Update a team's tasks from an agent

A team creates a task in shared state. An agent updates its owner and status. The team removes the task on the last turn. Try changing the initial owner.

```bash
python cookbook/04_workflows/06_advanced_concepts/session_state/state_with_team.py
```
