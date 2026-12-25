# Checkpointing & Crash Recovery

The persistence foundation. `checkpoint="tool-batch"` writes a run to the DB
**after each tool batch** (a post-gather barrier) instead of only at terminal
states. For a run with K tool batches plus a final no-tool turn you get K + 1
writes (K mid-run + 1 terminal). That mid-run durability is what makes a run
recoverable after a crash, and what the `/continue` features build on.

The three `/continue` capabilities that operate on a persisted run live in
sibling folders:

- [`../19_regenerate/`](../19_regenerate/) — redo the last response
- [`../20_time_travel/`](../20_time_travel/) — rewind to an earlier point (`continue_from`, `fork`)
- [`../21_fork_session/`](../21_fork_session/) — copy a whole session

## Recover a question after an outage

Install `openai` and `sqlalchemy` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Run `python cookbook/02_agents/18_checkpointing/02_tool_error_persistence.py` from the repository root. The departure board raises an error on purpose. Look for the saved tool error and the agent’s advice. If the model skips the lookup, the script says so.

The next question goes to a simulated unavailable model. That call stays local and leaves your credentials alone. The initial inquiry and the retry use OpenAI and can incur charges. Compare the interrupted and resumed run IDs. The second session should contain one completed run in `tmp/agent_departures.db`.

## Examples

| Example | What it shows |
|---|---|
| [`01_crash_recovery.py`](./01_crash_recovery.py) | Stop a worker after a shipment lookup and resume the saved run in a fresh agent. |
| [`02_tool_error_persistence.py`](./02_tool_error_persistence.py) | Read a failed departure lookup from SQLite and resume a separate run after a simulated model outage. |
| [`03_checkpoint_endpoints.py`](./03_checkpoint_endpoints.py) | The two GET endpoints — `/checkpoints` (timeline) and `/checkpoints/{message_index}` (snapshot) — and feeding a returned `message_index` back into `/continue`. |

## When to use `checkpoint="tool-batch"`

The default `checkpoint="runs"` writes only at terminal states (`COMPLETED`,
`PAUSED`, `CANCELLED`, `ERROR`). If a worker crashes mid-run, the session row
exists but this `run_id` was never recorded — the work is lost.

`checkpoint="tool-batch"` trades extra writes for recoverability. Use it when you want to resume after a completed tool batch.

`checkpoint="tools"` currently raises `NotImplementedError`.

## Running

Run one example at a time from the repository root. Model calls require
`OPENAI_API_KEY` and can incur charges. The third example starts a server.

```bash
.venvs/demo/bin/python cookbook/02_agents/18_checkpointing/01_crash_recovery.py
.venvs/demo/bin/python cookbook/02_agents/18_checkpointing/02_tool_error_persistence.py
.venvs/demo/bin/python cookbook/02_agents/18_checkpointing/03_checkpoint_endpoints.py
```

For crash recovery, install `"agno[sqlite]"` and `openai`. Start the script without arguments. A child process exits abruptly after it saves the order lookup. The parent resumes the same `delivery` run. Look for `RUNNING`, the parcel status and then `COMPLETED`. The temporary SQLite file is removed on exit. The other two examples keep their databases in `tmp/`.

## Inspect and continue a run

Start `03_checkpoint_endpoints.py` with `OPENAI_API_KEY` set. The server listens
on `127.0.0.1:7777` and keeps runs in `tmp/agent_checkpoint_endpoints.db`.
The sample population figures are illustrative. Creating and continuing runs
can incur model charges. In another
terminal with `curl` and `jq`, ask for a comparison and list the checkpoints.

```bash
runs=http://127.0.0.1:7777/agents/travel-agent/runs
result=$(curl -fsS "$runs" -F stream=false \
  -F 'message=Use the sample figures to compare Paris, Tokyo and Lagos.')
run_id=$(printf '%s' "$result" | jq -er '.run_id')
session_id=$(printf '%s' "$result" | jq -er '.session_id')
timeline=$(curl -fsS "$runs/$run_id/checkpoints?session_id=$session_id")
printf '%s' "$timeline" | jq '.checkpoints'
```

Look for a boundary with `is_latest` set to `false`. If you only see the final
entry, repeat the request and explicitly ask for the get_population tool.
Otherwise, inspect the first earlier snapshot and continue from its
`message_index`.

```bash
index=$(printf '%s' "$timeline" | jq -er 'first(.checkpoints[] | select(.is_latest == false) | .message_index)')
curl -fsS "$runs/$run_id/checkpoints/$index?session_id=$session_id" | jq '.checkpoint, .snapshot.messages'
curl -fsS "$runs/$run_id/continue" -F stream=false -F "session_id=$session_id" \
  -F "continue_from=$index" -F 'input=Use just the figure for Paris.' \
  | jq '{content, run_id, forked_from_run_id, forked_from_message_index}'
```

The new run should point back to the original run ID and the selected message
index. Fetch the original timeline again to see that it is unchanged.
Stop the server with Ctrl+C.
