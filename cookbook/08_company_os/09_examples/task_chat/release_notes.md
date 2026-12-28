# Write release notes

Follow the [setup instructions](README.md) and start [the server](release_notes.py).

```bash
.venvs/demo/bin/python cookbook/08_company_os/09_examples/task_chat/release_notes.py
```

## Ask for work now

Send this message to Super Agent.

> Do this as a Task now. Have Mini Agent ask Release Writer to draft the
> 2.4 release notes. We added streaming for workflow runs, raised the
> default tool call limit from 8 to 24 and fixed a crash when a schedule
> had no timezone.

The request authorizes the work. Check the task on the board. Look for
your identity in `accepted_by` and `miniagent` in `executor_id`. When
the task reaches `in_review`, verify the draft against the three facts.
If Mini Agent used Release Writer, `result.invoked` records its ID and run.

## Add work for later

In a fresh chat, ask “Add a Task to proofread the 2.4 release notes.
Leave it ready for me to start later.” Look for `ready` and a null
`job_id`. You can compare both tasks in another terminal.

```bash
curl -s http://127.0.0.1:7777/company/tasks
```

## Review a proposal

Open another chat and try a separate version so you can recognize it.

> Propose a Project for version 2.5 and a Task in it. Ask Release Writer
> to draft a note about adding export progress indicators. Leave the
> Project and Task for my review.

Confirm the project is proposed and the task is in backlog before
continuing. Send these requests one at a time in the same chat. Review
each confirmation before approving it.

1. “Approve the version 2.5 Project.”
2. “Accept its release notes Task for Mini Agent.”
3. “Start the accepted Task.”
4. When it reaches review, ask “Show me the draft and which agent wrote it.”
5. If the draft is accurate, ask “Complete the Task. I reviewed the draft.”

Check the final transition for the reviewer and reason. Completion is a
separate decision from accepting the work.
