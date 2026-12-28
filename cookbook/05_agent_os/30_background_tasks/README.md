# Background tasks

- `durable_queue.py`: submit, poll, stream and recover durable background runs.
- `durable_continue.py`: resume a paused run through its durable queue ticket.
- `queue_per_session.py`: run one session's background runs one at a time, in order.
- `edit_queued_run.py`: edit or cancel a message that is still waiting in the queue.
- `resume_from_checkpoint.py`: a crashed run picks up from its last checkpoint on the next attempt.
- `durable_queue_eval_suite.py`: run an eval suite in the background through the durable queue.
- `redis_event_stream.py`: share queued-run events across replicas.

## Try a durable background run

Activate a virtual environment at the repository root. Set `DATABASE_URL` to
the SQLAlchemy URL of an empty, dedicated PostgreSQL database. Workers can
claim existing jobs from that database. Set `OPENAI_API_KEY` in the server
terminal. Model calls can incur charges. The database keeps job records,
sessions and results after shutdown.

```bash
uv pip install -e 'libs/agno[os,postgres]' openai
python cookbook/05_agent_os/30_background_tasks/durable_queue.py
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
python cookbook/05_agent_os/30_background_tasks/durable_continue.py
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

After reviewing the request, run the following block only if you want to
approve the simulation for `/tmp/scratch`. Send back the full pending tool,
including its arguments and confirmation requirement. Sending just the
name, ID and decision can resume the run without executing the tool.

```bash
run_url="http://127.0.0.1:7777/agents/hitl-agent/runs/$RUN_ID"
tools="$(curl -fsS "$run_url?session_id=$SESSION_ID" | python -c '
import json, sys
run = json.load(sys.stdin)
calls = [tool for tool in run["tools"] if tool.get("requires_confirmation")]
if run["status"] != "PAUSED" or len(calls) != 1:
    sys.exit("Expected one pending request.")
call = calls[0]
if call["tool_name"] != "delete_temp_files" or call["tool_args"] != {"directory": "/tmp/scratch"}:
    sys.exit("Unexpected tool or directory. Review the pending request.")
call["confirmed"] = True
print(json.dumps(calls))
')" && curl -fsS "$run_url/continue" \
  -F "session_id=$SESSION_ID" -F background=true -F stream=false \
  --form-string "tools=$tools"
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
python cookbook/05_agent_os/30_background_tasks/resume_from_checkpoint.py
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

## Compare waiting, editing and evaluation

These three workers require `DATABASE_URL` and `OPENAI_API_KEY`. Use an empty,
dedicated PostgreSQL database for each lesson. A worker can claim existing
jobs as soon as it starts. Run only one lesson at a time on port 7777. Model
and judge calls can incur charges. The server binds to loopback and the
examples use an `app()` factory. Stop with Ctrl+C between examples.

### Run two turns in order

```bash
python cookbook/05_agent_os/30_background_tasks/queue_per_session.py
```

In a second terminal, submit both requests together. Use a fresh session ID
each time. Here the shell generates one for both requests.

```bash
SESSION_ID=$(python -c 'from uuid import uuid4; print(uuid4())')
RUNS=http://127.0.0.1:7777/agents/ordered-agent/runs
curl -fsS "$RUNS" -F "session_id=$SESSION_ID" -F background=true -F stream=false \
  -F 'message=Choose one city and describe three walks there.'
curl -fsS "$RUNS" -F "session_id=$SESSION_ID" -F background=true -F stream=false \
  -F 'message=Which city did you choose? Give just its name.'
```

Both requests return HTTP 202. Set `SECOND_ID` to the second `run_id` and poll.

```bash
curl -fsS "$RUNS/$SECOND_ID?session_id=$SESSION_ID"
curl -fsS http://127.0.0.1:7777/config
```

If the first run is still active, the second shows `PENDING` and `waiting_on`
names the first run. When it completes, compare the city with the first answer.
Another session can proceed independently. Up to eight runs execute per replica.
Look for `queue_per_session` in the configuration.

A paused run keeps its place until continued or cancelled. A requeued failed
job goes behind the waiting jobs. Set `queue_per_session=False` to remove the
gate for ordinary agents. Claude and Codex agent sessions still serialize turns.
Keep foreground runs, uploads and other non-queued requests separate because
they can bypass ordering. Drain existing jobs before changing the policy across
replicas. Earlier tickets keep their original behavior.

### Change a waiting message

```bash
python cookbook/05_agent_os/30_background_tasks/edit_queued_run.py
```

In another terminal, repeat the two-turn commands above with
`RUNS=http://127.0.0.1:7777/agents/editable-agent/runs`. Keep the new
`SESSION_ID` and set `SECOND_ID` from the second response. Edit it promptly.

```bash
curl -i "$RUNS/$SECOND_ID/edit" -F "session_id=$SESSION_ID" \
  -F 'message=Describe the second walk in Spanish.'
curl -fsS "$RUNS/$SECOND_ID?session_id=$SESSION_ID"
```

A successful edit preserves the run ID and queue position. The new input appears
immediately. HTTP 409 means the worker already claimed it. Try a longer first
request to increase the waiting interval. Python clients can use
`await client.edit_queued_agent_run("editable-agent", run_id, message, session_id=session_id)`.

On a fresh pair, try cancelling your own second run while it waits.

```bash
curl -i -X POST "$RUNS/$SECOND_ID/cancel?session_id=$SESSION_ID"
curl -fsS "$RUNS/$SECOND_ID?session_id=$SESSION_ID"
```

Expect `CANCELLED` with `cancellation_stage` set to `PENDING`. The cancelled
message stays out of model history. After execution starts, cancellation asks
the running worker to stop. Teams and workflows have corresponding routes.

### Follow a queued math evaluation

```bash
python cookbook/05_agent_os/30_background_tasks/durable_queue_eval_suite.py
```

In another terminal, submit the suite. Save its response `id` as `EVAL_ID`.
Repeat the identical submission with the same idempotency key to refer to
the same run. Pick a new key for a new evaluation.

```bash
curl -i 'http://127.0.0.1:7777/eval-suites/math-quality/runs?background=true' \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: sample-math-1' -d '{}'
curl -fsS "http://127.0.0.1:7777/eval-runs/$EVAL_ID"
```

HTTP 202 confirms acceptance. Follow `eval_data.summary.status` from `RUNNING`
to `PASS`, `FAIL` or `ERROR`. One case checks that the agent called
`multiply`. A judge grades the explanation in the second case. A lost worker
attempt becomes a visible error after the lock grace period with
`max_attempts=1`. Increase the limit only if repeating the evaluation and its
cost is acceptable. The same queue inspection and requeue routes described
above work for suites. Deleting an evaluation via `DELETE /eval-runs` also
cancels its ticket and removes the record permanently.

## Resume a stream through another replica

Use an isolated Redis instance, install `redis` in the demo environment and set
`REDIS_URL` in both server terminals. Give both servers the same dedicated
instance and an `OPENAI_API_KEY`. Keep the servers private. Runs can incur
model charges. Redis holds sample session data and event buffers.

Start one server in each terminal.

```bash
python cookbook/05_agent_os/30_background_tasks/redis_event_stream.py
```

```bash
python cookbook/05_agent_os/30_background_tasks/redis_event_stream.py --port 7778
```

In a third terminal, submit a streaming request to the first server.

```bash
curl -N http://127.0.0.1:7777/agents/resumable-stream-agent/runs \
  -F 'message=Explain a rainbow in five sentences.' -F background=true -F stream=true
```

Record the `run_id`, `session_id` and an early `event_index`. Disconnect the
client with Ctrl+C or let the stream finish. Set `RUN_ID`, `SESSION_ID` and
`LAST_INDEX` to those values. Ask the second server for the rest of the stream
while the events are still buffered.

```bash
curl -N "http://127.0.0.1:7778/agents/resumable-stream-agent/runs/$RUN_ID/resume" \
  -F "session_id=$SESSION_ID" -F "last_event_index=$LAST_INDEX"
```

Expect a replay record followed by events after the supplied index. A live run
keeps streaming. The Redis setting also coordinates cancellation across
replicas. Each replica can execute up to 16 runs concurrently. Explicit event
stream and cancellation manager overrides take precedence. This example uses
in-process workers, so Redis coordination alone does not restart lost work.
Stop both servers with Ctrl+C.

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
