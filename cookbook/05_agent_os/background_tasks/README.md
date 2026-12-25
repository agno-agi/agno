# Background tasks

- `durable_queue.py`: submit, poll, stream and recover durable background runs.
- `durable_continue.py`: resume a paused run through its durable queue ticket.
- `queue_per_session.py`: run one session's background runs one at a time, in order.
- `edit_queued_run.py`: edit or delete a message that is still waiting in the queue.
- `resume_from_checkpoint.py`: a crashed run picks up from its last checkpoint on the next attempt.
- `durable_queue_eval_suite.py`: run an eval suite in the background through the durable queue.
- `redis_event_stream.py`: share queued-run events across replicas.

## Try a durable background run

Use a dedicated PostgreSQL database for this demo. Set `DATABASE_URL` to
its SQLAlchemy URL, or use the local development database on port 5532.
Check your environment before starting. The worker can claim existing jobs.
The agent uses `OPENAI_API_KEY` and model calls can incur charges. The database
keeps the job records, sessions and results after shutdown.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/background_tasks/durable_queue.py
```

Submit a request in a second terminal.

```bash
curl -i http://127.0.0.1:7777/agents/durable-agent/runs \
  -F 'message=Explain a job queue in one paragraph.' \
  -F background=true -F stream=false
```

HTTP 202 means the queue accepted the job. Set `RUN_ID` and `SESSION_ID`
to the values in the response, then check its status and the queue totals.

```bash
curl "http://127.0.0.1:7777/agents/durable-agent/runs/$RUN_ID?session_id=$SESSION_ID"
curl http://127.0.0.1:7777/queue/stats
```

Pass `-H 'Idempotency-Key: queue-demo-1'` on two identical submissions to
reuse one run. Change `stream=false` to `stream=true` and add `-N` for
server-sent events. Disconnecting from that stream leaves the run active.
Polling reads the saved result even if you missed live events.
Stop the server with Ctrl+C when done.

## Resume a paused run

Use the dedicated database described above. Stop the previous demo with Ctrl+C before starting [durable_continue.py](durable_continue.py). This tool simulates cleanup. It never changes files.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/background_tasks/durable_continue.py
```

Submit a background request in a second terminal.

```bash
curl http://127.0.0.1:7777/agents/hitl-agent/runs \
  -F 'message=Please clean up the directory /tmp/scratch.' \
  -F background=true -F stream=false
```

Set `RUN_ID` and `SESSION_ID` from the response. Repeat the first request below until you see `PAUSED`. Inspect the pending tool's name and directory and check the job with the same ID.

```bash
curl "http://127.0.0.1:7777/agents/hitl-agent/runs/$RUN_ID?session_id=$SESSION_ID"
curl "http://127.0.0.1:7777/queue/jobs/$RUN_ID"
```

To approve the simulation, replace `CALL_ID` with the pending tool's `tool_call_id` and send the decision to the queue.

```bash
curl "http://127.0.0.1:7777/agents/hitl-agent/runs/$RUN_ID/continue" \
  -F "session_id=$SESSION_ID" -F background=true -F stream=false \
  -F 'tools=[{"tool_call_id":"CALL_ID","tool_name":"delete_temp_files","confirmed":true}]'
```

Poll the same run and job again. Look for `COMPLETED` and the simulation result. A continuation grants one more attempt on the same job. If the worker crashes after claiming it, check what happened before requeuing. Stop with Ctrl+C.

## What happens after a worker crashes?

If a worker dies after claiming a job, a live worker can recover it after
`lock_grace_seconds`. Restart the demo with the same database to inspect
the result.

- With `max_attempts=1`, a lost attempt is marked failed. Inspect
  `GET /queue/jobs?status=failed`. An operator can grant another attempt with
  `POST /queue/jobs/{job_id}/requeue` after checking whether tools already acted.
- With `max_attempts=2`, another worker can repeat the run automatically.
  A stale worker cannot overwrite the retry's run state or events. External
  tool calls can still happen twice. Use idempotent tools before enabling
  retries. See [resume_from_checkpoint.py](./resume_from_checkpoint.py)
  for resuming from a tool batch.

To store jobs separately, pass `db=RedisDb(db_url="redis://localhost:6379")`
to `QueueConfig` using `RedisDb` from `agno.db.redis`. Redis durability depends
on its persistence settings. Review AOF and fsync settings before relying on
recovery after a restart.

## Resume a checkpointed invoice run

Use an isolated disposable worker. Set `DATABASE_URL` to a dedicated, empty
PostgreSQL database so the worker cannot pick up anyone else's jobs. Set
`OPENAI_API_KEY` for paid model calls. Both billing tools are simulations.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/background_tasks/resume_from_checkpoint.py
```

Submit a single job from a second terminal. Save both IDs in the response.

```bash
curl http://127.0.0.1:7777/agents/billing-agent/runs \
  -F 'message=Bill Acme Corp' -F 'background=true' -F 'stream=false'
```

For the recovery exercise, simulate a crash of **only this disposable worker**
during the 30-second pause after `send_invoice started`. Check its printed
process ID first. A graceful shutdown may let the run finish. Restart the
script against the same database without resubmitting the job. After the
15-second lock grace period and retry delay, watch for a second delivery
attempt. Set `RUN_ID` and `SESSION_ID` to the saved values to inspect it.

```bash
curl "http://127.0.0.1:7777/agents/billing-agent/runs/$RUN_ID?session_id=$SESSION_ID"
```

When the calls run in separate batches, the completed creation appears once
and the interrupted delivery starts twice. A tool checkpoint records completed
batches only. For real operations, supply a stable idempotency key per action
and reconcile side effects before retrying. The same applies to manual
requeues. Stop the worker with Ctrl+C after the demonstration.

## Startup and run logs

The durable PostgreSQL worker creates its jobs table before polling when AgentOS
`auto_provision_dbs=True` (the default). An idle queue produces no routine polling
messages. Set `auto_provision_dbs=False` for an externally managed schema. Stores
without the optional `ensure_jobs_table()` hook retain read-only startup priming.
A preparation failure is reported; the existing lazy enqueue path remains
available, but queue operations may fail until storage is provisioned.

Agno prints plain, unwrapped log lines to container/file output and retains Rich
formatting in interactive terminals and Jupyter notebooks. Custom application
loggers are preserved. Set `AGNO_DEBUG=True` for workflow lifecycle summaries,
including workflow/run IDs, session and step information, and the actual outcome.
Set `AGNO_DEBUG_LEVEL=2` for detailed preparation and storage diagnostics.

Connection pool health checks stay enabled. To diagnose pool activity explicitly:

```python
import logging

logging.basicConfig()
logging.getLogger("sqlalchemy.pool").setLevel(logging.DEBUG)
```

Alternatively, pass `echo_pool="debug"` to `create_postgres_engine`. Routine
Agno debug output does not enable connection checkouts, pre-pings or resets.

Example workflow output with `AGNO_DEBUG=True`:

```text
INFO    Workflow queued: sync-docs run=<run-id>
DEBUG   Session: <session-id>
DEBUG   Workflow started: sync-docs run=<run-id>
DEBUG   Step started: sync-docs step=1/1 streaming=true
DEBUG   Workflow completed: sync-docs run=<run-id> duration=2.31s
```

Debug summaries report `Workflow failed`, paused, or cancelled as appropriate.
Existing execution errors remain visible without debug logging. A successful
health/status HTTP request is not workflow completion.
