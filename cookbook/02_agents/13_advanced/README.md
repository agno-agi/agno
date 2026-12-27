# Manage agent execution

Advanced examples covering caching, compression, concurrency, events, retries, debugging, and serialization.

## Files
- [Switch models](interchange_model/) and keep tool results in the same conversation.
- `advanced_compression.py` - Advanced context compression strategies.
- `agent_run_cancel_persistence.py` - Cancel a running agent and verify partial content is persisted.
- [Save and reload a release editor](agent_serialization.py) with a dictionary and SQLite.
- [Limit background concurrency](background_execution_concurrency.py) to two active runs across five sessions.
- [Poll and cancel background runs](background_execution.py) using the saved run ID and session ID.
- [Collect structured results](background_execution_structured.py) from three independent conversations.
- [Resume a stream in memory](background_streaming_resume.py) after a disconnect.
- [Resume through Redis](redis_event_stream_resume.py) using a second connection.
- [Watch a sample price lookup](basic_agent_events.py) and stream the answer.
- [cache_model_response.py](cache_model_response.py) - Cache model responses.
- [Cancel a streaming story](cancel_run.py) using a timer.
- `compression_events.py` - Events during context compression.
- [Summarize three notes concurrently](concurrent_execution.py) with one editor.
- [Track a cancellation](custom_cancellation_manager.py) in a temporary JSON file.
- [Route logs to a file and the console](custom_logging.py). Run `python cookbook/02_agents/13_advanced/custom_logging.py` with Agno installed. No credentials are needed. Look for the warning on the console and both messages appended to `tmp/agent.log`.
- [Compare debug settings](debug.py) for an agent and a single request.
- [Keep suggestions on topic](followup_instructions.py) with separate follow-up instructions.
- `metrics.py` - Access agent run metrics.
- [Stream reasoning events](reasoning_agent_events.py) and print the entire answer. With `openai` and `OPENAI_API_KEY` set up, run `.venvs/demo/bin/python cookbook/02_agents/13_advanced/reasoning_agent_events.py`. This uses two models and can incur charges. Look for a start time of 2:30 pm.
- [retries.py](retries.py) - Retry configuration with exponential backoff.
- `tool_call_compression.py` - Compress tool call results in context.

## Compare repeated requests

Activate the [demo environment](../../../scripts/demo_setup.sh) and set `OPENAI_API_KEY`. Each script can make paid requests. Run from the repository root.

```bash
python cookbook/02_agents/13_advanced/cache_model_response.py
python cookbook/02_agents/13_advanced/retries.py
```

The cache example sends the same prompt twice. Look for one cache entry and matching answers. A temporary directory keeps each invocation independent. Try changing the second prompt and check the entry count again.

The retry example allows three retries with an increasing delay for transient errors. If the first request succeeds, it prints one reminder and exits.

### Try serialization and cancellation locally

Install `"agno[sqlite]"` and `openai`. Run these scripts separately. Neither needs a key. Compare the restored instructions and version number in the first. Watch the cancellation flag switch to true and the final mapping clear in the second. Its file lock works within one manager in a single process.

```bash
python cookbook/02_agents/13_advanced/agent_serialization.py
python cookbook/02_agents/13_advanced/custom_cancellation_manager.py
```

### Watch requests run

Set `OPENAI_API_KEY` for these examples. Each makes model calls that can incur charges. Use sample prompts for debugging because logs can include the full conversation.

```bash
python cookbook/02_agents/13_advanced/basic_agent_events.py
python cookbook/02_agents/13_advanced/concurrent_execution.py
python cookbook/02_agents/13_advanced/background_execution_concurrency.py
python cookbook/02_agents/13_advanced/debug.py
python cookbook/02_agents/13_advanced/followup_instructions.py
```

Look for the sample DEMO price of $42.00 and the full streamed answer. The editor prints results in input order. The background example limits active runs on the event loop, prints status changes and waits for up to 120 polls. Fast runs can finish between polls.

### Compress tool results

Install `agno` and `openai` and set `OPENAI_API_KEY`. The release feed is fictional and local. The agent and compression model make paid requests. Run one command from the repository root.

```bash
python cookbook/02_agents/13_advanced/tool_call_compression.py
python cookbook/02_agents/13_advanced/advanced_compression.py
python cookbook/02_agents/13_advanced/advanced_compression.py --count
python cookbook/02_agents/13_advanced/compression_events.py
```

Compare the prices with the three announcements. Look for the number of results summarized and their character counts. The custom manager uses a low token threshold. Add `--count` to trigger after two tool results instead. The asynchronous example prints the events during the run. If the model skips a lookup, the threshold may never be reached.

### Background runs and cancellation

From the repository root, install the dependencies and set `OPENAI_API_KEY` in
your environment. These scripts make paid requests. Cancellation can still
incur charges for work already done.

```bash
uv pip install --python .venvs/demo/bin/python -e "libs/agno[os,sqlite]" openai
```

The polling examples keep run state in temporary SQLite databases. Each script
reads its results before discarding the database on exit.

```bash
.venvs/demo/bin/python cookbook/02_agents/13_advanced/background_execution.py
.venvs/demo/bin/python cookbook/02_agents/13_advanced/background_execution_structured.py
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
.venvs/demo/bin/python cookbook/02_agents/13_advanced/cancel_run.py
```

### Read a saved cancellation

Install `agno`, `sqlalchemy` and `openai` and set `OPENAI_API_KEY`. The example makes paid requests. It saves a new session in `tmp/agent_cancellation.db` each time.

```bash
python cookbook/02_agents/13_advanced/agent_run_cancel_persistence.py
```

After 60 characters of the agent’s answer, the script requests cancellation. Compare the printed text with the saved run status, message count and text. A fast response may finish before cancellation. Raise the threshold to compare outcomes.

For PostgreSQL, install `psycopg`, set `COOKBOOK_DB_URL` to a disposable PostgreSQL database and add `--postgres`. This writes session records and leaves them for inspection.

### Resume a background stream

First, try the in-memory example. It closes the client after three indexed
events and lets the agent continue writing a museum tour. Compare the index
at disconnect with the last index after replay. If the run finished while
disconnected, there may be no more events to read.

```bash
.venvs/demo/bin/python cookbook/02_agents/13_advanced/background_streaming_resume.py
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
uv pip install --python .venvs/demo/bin/python "redis>=6.1"
.venvs/demo/bin/python cookbook/02_agents/13_advanced/redis_event_stream_resume.py
```

Two clients share events through Redis. The producer reads the saved tour
from its own in-memory database. Both stream demos keep the producer's
event loop alive while the client reconnects. If the process exits, a
buffer of events alone cannot restart the work.

### Domain-aware follow-ups

`followup_instructions.py` uses `FollowupConfig` with an agent that answers only
Python documentation questions. Look for a short refusal of a poetry request and up to three relevant questions. The same configuration works on `Team`.

`followups` takes `False`, `True` for the defaults, or a `FollowupConfig` that enables
follow-ups and carries the count, custom instructions and an optional separate model.
The top-level arguments still work on their own: `followups=True` with `num_followups`
or `followup_model`. Use one form or the other: passing a `FollowupConfig` together
with `num_followups` or `followup_model` raises `ValueError`.

| You write | You get |
|---|---|
| `followups=True` | exactly 3 suggestions |
| `followups=True, num_followups=5` | exactly 5 |
| `FollowupConfig()` | exactly 3, the same as `True` |
| `FollowupConfig(num_followups=5)` | exactly 5 |
| `FollowupConfig(max_followups=3)` | up to 3, possibly none |
| `FollowupConfig(min_followups=1, max_followups=3)` | 1 to 3 |
| `FollowupConfig(min_followups=1)` | 1 to 3 (the maximum defaults to 3) |

Inside the config, set the count with `num_followups` or with `min_followups` and
`max_followups`, not both. The maximum is enforced: extra suggestions are dropped. The
minimum is only requested from the model, so fewer can come back. With
`max_followups` alone, the model may return nothing when a declined request leaves no
useful in-scope continuation, so consumers should hide suggestion controls for an
empty list. Failed, cancelled or malformed generation produces `None`.

Every component with follow-ups enabled gets a prompt that asks the model to respect
refusals and stay within the answer's scope. This is prompt guidance, not enforcement.
Only the question, answer and follow-up instructions are sent to this call; the main
instructions, retrieved evidence and history are not copied as separate context.
Either model slot accepts a `Model` object or a `provider:model_id` string, resolved
when the component is built.

`to_dict()` and `from_dict()` on `Agent` and `Team` keep the follow-up settings in
whichever form was used. A follow-up model is stored by identity only (`id`, `name`,
`provider`), never with credentials or request headers; register the live model in a
`Registry` to keep custom endpoints or connection settings when the component is
recreated.

## Read individual tool timings

Run from the Agno repository root in an activated environment with `OPENAI_API_KEY` set. Each script below can make multiple paid model requests. Use sample data.

```bash
uv pip install -e libs/agno openai
```

[tool_call_metrics.py](tool_call_metrics.py) · Compare model usage with tool timings for two local inventory lookups. Look for separate calls for notebooks and folders, the overall token count and the per-model breakdown. Request just one product to compare.

```bash
python cookbook/02_agents/13_advanced/tool_call_metrics.py
```

## Compare token usage

Run from the repository root in the demo environment with `OPENAI_API_KEY` set. Use fictional details. These scripts call OpenAI and may incur charges.

[session_metrics.py](session_metrics.py) · Compare the tokens for France and Germany. The second run has its own count, while the session total includes both turns.

```bash
python cookbook/02_agents/13_advanced/session_metrics.py
```

[metrics.py](metrics.py) · The agent can call a sample bookstore inventory tool before answering. Compare assistant message counts, run usage and the session total. Text-only calls use no audio tokens. Cache and reasoning counts can also be zero.

```bash
python cookbook/02_agents/13_advanced/metrics.py
```

### Trace usage by model

Install `agno` and `openai` in your environment. Run one command from the repository root with `OPENAI_API_KEY` set. These examples send fictional data to OpenAI and may incur charges. Each process starts fresh. The first three scripts use an in-memory database.

```bash
python cookbook/02_agents/13_advanced/background_execution_metrics.py
python cookbook/02_agents/13_advanced/multi_model_metrics.py
python cookbook/02_agents/13_advanced/session_summary_metrics.py
python cookbook/02_agents/13_advanced/streaming_metrics.py
```

- [Background requests](background_execution_metrics.py) use a local sample price. Compare the run and session totals after completion. A recorded error or cancellation raises immediately on the next poll. If 60 polls pass without a terminal status, the script times out. Closing the event loop cancels unfinished tasks.
- [Memory updates](multi_model_metrics.py) compare `model` with `memory_model`. The memory manager decides whether to save the sample preference. Try a question without personal details and compare the saved count.
- [Session summaries](session_summary_metrics.py) compare `model` with `session_summary_model` on each turn. The summary feeds the next request. Watch the session total grow. Both this example and the memory example use `gpt-5.4-mini` for extra requests.
- [Streaming](streaming_metrics.py) prints the answer first. Finish reading the stream to get the final `RunOutput`. Compare the time to the first token with the total duration. In the background example the first response timing measures a complete nonstreaming response.

The run total already includes reported usage for memory or summary calls. If a model fails to report usage, its contribution can be missing.
