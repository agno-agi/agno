# Let a Routine accept work

The [customer report](report.md) describes a broken installation command.
A Routine reads it and proposes a documentation fix. With
`auto_accept=True`, the scheduler can approve the proposed Project and
accept the Task. Mini Agent drafts the correction. A person still decides
when the work is done.

## Start the local server

Set `OPENAI_API_KEY` and use a disposable PostgreSQL database.
`COMPANY_DB_URL` defaults to `postgresql+psycopg://ai:ai@localhost:5532/ai`.
The server uses the `feedback_declared` schema and keeps its queue, work
and policy after shutdown. Triggering the Routine sends sample data to
OpenAI and can incur multiple paid calls.

```bash
.venvs/demo/bin/python cookbook/08_company_os/10_examples/automatic_feedback/automatic_feedback.py
```

This mode has no authentication. Keep the listener on loopback. In another
terminal find the `docs.feedback-intake` Routine. Replace `ROUTINE_ID`
with its `id`.

```bash
curl -sS 'http://127.0.0.1:7777/company/routines?goal_id=docs'
curl -sS -X POST http://127.0.0.1:7777/company/routines/ROUTINE_ID/trigger
curl -sS 'http://127.0.0.1:7777/company/tasks?goal_id=docs'
curl -sS 'http://127.0.0.1:7777/company/projects?goal_id=docs'
```

The scheduler checks work every minute. Read the tasks again after the
worker finishes. Look for a task in `in_review` with the corrected command
`pip install agno`. The Project's activation and the Task's acceptance
record the Routine under `auto_accept`. The default policy allows up to
five open tasks. [Bounded intake](../../06_routines/#accept-one-task-from-a-release-review)
shows how to allow only one.

## Require a person's approval

Stop the first server with Ctrl+C. Start this version to use a separate
`feedback_authorized` schema and a signed identity.

```bash
.venvs/demo/bin/python cookbook/08_company_os/10_examples/automatic_feedback/automatic_feedback.py --authorization
```

Use the printed local admin token only with this demo. It expires in
15 minutes or on restart. Connect the local endpoint in AgentOS with
that token. Ask Super Agent “What needs a decision in the Docs Goal?”
Then ask “Turn on auto-accept for the feedback-intake Routine.”

Review the proposed action and Routine ID before confirming. With
authorization enabled, the declared policy waits for a person's grant.
After confirmation the saved grant applies to this Routine. Repeat the
requests above with `-H 'Authorization: Bearer TOKEN'` on each command and
the new Routine ID. Check the recorded decision on the accepted task.

Changing the declaration does not reset a saved policy. Turn auto-accept
off for the Routine in the UI or chat when finished. Stop the server
with Ctrl+C.
