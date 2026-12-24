# Investigate a billing export

Follow the [setup instructions](README.md) and start [the server](investigate_export.py).

```bash
.venvs/demo/bin/python cookbook/08_company_os/10_examples/task_chat/investigate_export.py
```

## Chat while a workflow runs

In another terminal, create a task. Replace `TASK_ID` with its ID and
accept it for the log check workflow.

```bash
base=http://127.0.0.1:7777/company
curl -s -X POST "$base/tasks" -H 'Content-Type: application/json' \
  -d '{"goal_id":"billing","title":"Check the export log","brief":"Why does the billing export fail?"}'
curl -s -X POST "$base/tasks/TASK_ID/transitions" -H 'Content-Type: application/json' \
  -d '{"target":"ready","reason":"Approved investigation","executor_type":"workflow","executor_id":"log-check"}'
```

In Super Agent chat, ask “Start the accepted Task TASK_ID.” Ask an unrelated
question while it runs. The workflow waits 60 seconds by default. Change
`TASK_SECONDS` before startup to try a shorter wait. After the task finishes,
send another message in the same chat and look for the review update.

## Continue after a decision

Create a second task. Copy the new ID into `TASK_ID` and assign this one to
the investigator agent.

```bash
curl -s -X POST "$base/tasks" -H 'Content-Type: application/json' \
  -d '{"goal_id":"billing","title":"Investigate the nightly export","brief":"Why does the billing export fail?"}'
curl -s -X POST "$base/tasks/TASK_ID/transitions" -H 'Content-Type: application/json' \
  -d '{"target":"ready","reason":"Approved investigation","executor_type":"agent","executor_id":"investigator"}'
```

Start a fresh Super Agent chat and ask it to start the new task by ID.
Wait until it reaches review, then ask “Which checks ran? Which role
should we try?” Inspect the task and copy `result.run_id` into `RUN_ID`.

```bash
curl -s "$base/tasks/TASK_ID"
curl -s "$base/runs/RUN_ID"
```

Look for the log and role checks. Save the task's `session_id`. Now ask
“Send Task TASK_ID back to the investigator with my decision to try
billing-export-new. Start it again.” Review the confirmation. If the
task returns to Ready, ask to start it.

Look for a second attempt in the same worker session. The dry run for
`billing-export-new` should return `200 OK`. The tool simulates the check
without changing any real role.
