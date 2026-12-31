# Run work in the background

## Inspect cancellation without a model call

Run from the repository root in an activated environment. [Track a cancellation](custom_cancellation_manager.py) in a temporary JSON file. You need the OpenAI package to configure the agent, but no credentials.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai
python cookbook/02_agents/13_advanced/background/custom_cancellation_manager.py
```

Watch the cancellation flag switch to true and the final mapping clear. This example uses a lock within one manager in one process.

## Poll, limit and cancel runs

Set `OPENAI_API_KEY` for the remaining examples. Model calls can incur charges, including work completed before cancellation.

[Limit concurrency](background_execution_concurrency.py) to two active runs across five sessions. Look for status changes and the five capital cities. Fast runs can finish between polls. The example waits for up to 120 polls.

```bash
python cookbook/02_agents/13_advanced/background/background_execution_concurrency.py
```

The polling examples keep run state in temporary SQLite databases. Each script
reads its results before discarding the database on exit.

```bash
python cookbook/02_agents/13_advanced/background/background_execution.py
python cookbook/02_agents/13_advanced/background/background_execution_structured.py
```

The first script prints a museum summary, asks to cancel an opening speech
and cancels a third run before submission. A quick draft may finish before
the next poll. The second script starts three city cards on one agent with
different session IDs. Each card is validated against `CityCard` when it
arrives. Try changing one travel note.

To see cancellation during a synchronous stream, run the story example.
Set the timer delay to zero to request cancellation immediately. A cancelled
run also emits a completion event when the stream closes, so the example
keeps the cancellation outcome.

```bash
python cookbook/02_agents/13_advanced/background/cancel_run.py
```

## Read a saved cancellation

The script saves a new session in `tmp/agent_cancellation.db` each time.

```bash
python cookbook/02_agents/13_advanced/background/agent_run_cancel_persistence.py
```

After 60 characters of the agent’s answer, the script requests cancellation. Compare the printed text with the saved run status, message count and text. A fast response may finish before cancellation. Raise the threshold to compare outcomes.

For PostgreSQL, install `psycopg`, set `COOKBOOK_DB_URL` to a disposable PostgreSQL database and add `--postgres`. This writes session records and leaves them for inspection.

## Resume a background stream

First, try the in-memory example. It closes the client after three indexed
events and lets the agent continue writing a museum tour. Compare the index
at disconnect with the last index after replay. If the run finished while
disconnected, there may be no more events to read.

```bash
python cookbook/02_agents/13_advanced/background/background_streaming_resume.py
```

For the Redis version, use a disposable local Redis instance on
`127.0.0.1:6379`. The script writes event data and status to Redis with
expiring keys. With that port free, start a dedicated container in one
terminal and stop it with Ctrl+C when finished.

```bash
docker run --rm -p 127.0.0.1:6379:6379 redis:7-alpine
```

Run the observer example in a second terminal from the repository root.

```bash
uv pip install "redis>=6.1"
python cookbook/02_agents/13_advanced/background/redis_event_stream_resume.py
```

Two clients share events through Redis. The producer reads the saved tour
from its own in-memory database. Both stream demos keep the producer's
event loop alive while the client reconnects. If the process exits, a
buffer of events alone cannot restart the work.
