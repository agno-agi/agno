# Routines

- [On demand](#review-release-notes-on-demand) uses an agent you configure.
- [Weekly review](#review-a-goal-on-a-schedule) uses Mini Agent on a schedule.
- [Bounded intake](#accept-one-task-from-a-release-review) uses two workflows.

Start one server at a time. The first two use SQLite and OpenAI.
Bounded intake needs PostgreSQL and runs locally without a model.

## Review release notes on demand

The [sample notes](release_notes.md) describe a change to a fictional SDK.
The reviewer uses two built-in skills to read the notes and propose work.
Automatic acceptance is off. The Routine has no recurring schedule.

Run [demo setup](../../../scripts/demo_setup.sh) and set `OPENAI_API_KEY`.
Start the server from the repository root. Local state persists in
`tmp/release_review.db`. Stop any other server using port 7777 first.

```bash
.venvs/demo/bin/python cookbook/08_company_os/06_routines/custom_routine.py
```

In a second terminal, list the Routines and copy the ID of
`documentation.review-release`. Look for `on_demand` and a null next run.

```bash
curl -s http://127.0.0.1:7777/company/routines
```

Replace `ROUTINE_ID` below with that ID. Triggering a review sends the
sample notes to OpenAI and may incur charges. Wait for the run to finish
before listing the tasks.

```bash
curl -s -X POST http://127.0.0.1:7777/company/routines/ROUTINE_ID/trigger
curl -s http://127.0.0.1:7777/company/tasks
```

Look for a backlog task to update the installation guide from Python 3.9 to
3.11, with a link to the notes. Try restarting the server and listing tasks
again without triggering another run. Stop the server with Ctrl+C.

## Review a Goal on a schedule

[weekly_review.py](weekly_review.py) asks Mini Agent to check the
[sample release notes](release_notes.md) on Mondays at 09:00 London time.
The first startup creates a paused Routine. You can inspect it without
a model call. Enabling it allows scheduled runs while the server is running.
Each review can send the notes to OpenAI and incur charges. Proposals stay
in the backlog for human review.

Use the [demo environment](../../../scripts/demo_setup.sh) and set
`OPENAI_API_KEY` before enabling the review. Run from the repository root.

```bash
.venvs/demo/bin/python cookbook/08_company_os/06_routines/weekly_review.py
```

In a second terminal, find the ID of `documentation.weekly-review`.

```bash
curl -s http://127.0.0.1:7777/company/routines
```

Replace `ROUTINE_ID` with the returned ID. Resume the Routine and inspect
its next run time.

```bash
curl -s -X POST http://127.0.0.1:7777/company/routines/ROUTINE_ID/resume
```

Stop the server with Ctrl+C, restart it and list Routines again. The same
Routine is still enabled. The initial `enabled=False` applies only when
the Routine is created. The database at `tmp/weekly-review.db` keeps your
choice between restarts.

Pause it again before stopping the server.

```bash
curl -s -X POST http://127.0.0.1:7777/company/routines/ROUTINE_ID/pause
```

To review a different document, point `notes` at a local Markdown file you
are comfortable sending to the model. To serve Super Agent alongside Mini
Agent, import `OSManager` from `agno.os` and replace the `goals` argument
inside `AgentOS(...)` with these two arguments.

```python
goals=[documentation],
manager=OSManager(model=OpenAIResponses(id="gpt-6.1-terra"), access_docs=False),
```

## Accept one task from a release review

Use a disposable PostgreSQL database with Agno's `os`, `postgres` and
`scheduler` extras installed. Set `COMPANY_QUEUE_DB_URL` or use the
local default `postgresql+psycopg://ai:ai@localhost:5532/ai`. This example
keeps its data in the `company_intake_demo` schema. It uses two Python
workflows and the bundled [release notes](release_notes.md). It makes no
model calls and leaves the guide unchanged.

```bash
.venvs/demo/bin/python cookbook/08_company_os/06_routines/bounded_intake.py
```

In another terminal, find `docs.review-release` and use its `id` below.

```bash
curl -sS http://127.0.0.1:7777/company/routines
curl -sS -X POST http://127.0.0.1:7777/company/routines/ROUTINE_ID/trigger
```

The trigger can take about 30 seconds while the scheduler checks the
workflow run. The review reads the Python requirement and proposes a
Project and a Task. The policy allows one acceptance within an hour,
requires evidence from `release-notes` and selects the `edit` workflow.

```bash
curl -sS 'http://127.0.0.1:7777/company/tasks?routine_id=ROUTINE_ID'
curl -sS 'http://127.0.0.1:7777/company/findings?routine_id=ROUTINE_ID'
```

Allow a minute for the automation check. Look for `in_review` and a
proposed edit that changes Python 3.9 to 3.11. The Findings list is
empty. Trigger the review again. The proposal key keeps the same Task.

The initial policy and its expiry are stored when the Routine is first
created. Restarting the server keeps them. Use a fresh demo database for
a new acceptance window. Stop with Ctrl+C.
