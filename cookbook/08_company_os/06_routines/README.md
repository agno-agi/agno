# Review release notes on demand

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
