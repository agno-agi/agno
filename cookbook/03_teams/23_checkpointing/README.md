# Team Checkpointing & Crash Recovery

Direct parity with the agent surface — same verbs, same flags, same
auto-fork-on-COMPLETED semantics. `Team(checkpoint="tool-batch")` writes the
team run after each team-level tool batch (a delegation to a member **is** a tool
batch), giving mid-run durability and crash recovery.

Members are out of scope of the team's checkpoint: from the team's perspective a
member is just a tool it delegated to (its output becomes a tool-role message in
the team's conversation). Fork / regenerate / time-travel operate on the team's
own state, not member state.

The three `/continue` capabilities live in sibling folders:

- [`../24_regenerate/`](../24_regenerate/) — redo the last response
- [`../25_time_travel/`](../25_time_travel/) — rewind (`continue_from`, `fork`)
- [`../26_fork_session/`](../26_fork_session/) — copy a whole session

## Resume after a worker stops

Run [the crash example](01_crash_recovery.py) from the repository root with an activated virtual environment and `OPENAI_API_KEY` set privately. OpenAI calls by the leader and member, including the resumed request, may incur charges.

```bash
uv pip install -e libs/agno openai sqlalchemy
python cookbook/03_teams/23_checkpointing/01_crash_recovery.py
```

The script launches one copy of itself in a temporary directory. A member looks up a sample parcel. Once the team’s delegation result reaches SQLite, the worker exits abruptly without running shutdown handlers. Graceful cancellation would leave a cancelled run. The parent waits up to 90 seconds for the worker and checks the checkpoint before resuming.

Look for `tracking` in both the saved `RUNNING` row and the resumed `COMPLETED` result. The parent removes the temporary directory on exit. If the leader skips delegation or the member fails, the example stops. No live parcel service is involved.

## Recover a question after an outage

Install `openai` and `sqlalchemy` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Run `python cookbook/03_teams/23_checkpointing/02_tool_error_persistence.py` from the repository root. The departure board raises an error on purpose. Look for the saved tool error and the team leader’s advice. The team has no members so you can follow the leader’s own tool call. If the model skips the lookup, the script says so.

The next question goes to a simulated unavailable model. That call stays local and leaves your credentials alone. The initial inquiry and the retry use OpenAI and can incur charges. Compare the interrupted and resumed run IDs. The second session should contain one completed run in `tmp/team_departures.db`.

## Examples

| Example | What it shows |
|---|---|
| [`01_crash_recovery.py`](./01_crash_recovery.py) | Let a child exit after a delegation, then recover the running checkpoint in the parent. |
| [`02_tool_error_persistence.py`](./02_tool_error_persistence.py) | Read a failed departure lookup from SQLite and resume a separate run after a simulated model outage. |
| [`03_checkpoint_endpoints.py`](./03_checkpoint_endpoints.py) | The two GET endpoints — `/checkpoints` (timeline) and `/checkpoints/{message_index}` (snapshot) — and feeding a returned index back into `/continue`. |

## Checkpoint policies (`Team(checkpoint=...)`)

- `"runs"` (default) — write only at terminal states. Same as agent default.
- `"tool-batch"` — write after each team-level tool batch. Enables crash recovery.
- `"tools"` — currently raises `NotImplementedError`.

## Running

Run the two remaining examples from the repository root. Model calls require
`OPENAI_API_KEY` and can incur charges. The third example starts a server.

```bash
.venvs/demo/bin/python cookbook/03_teams/23_checkpointing/02_tool_error_persistence.py
.venvs/demo/bin/python cookbook/03_teams/23_checkpointing/03_checkpoint_endpoints.py
```

## Inspect and continue a run

Start `03_checkpoint_endpoints.py` with `OPENAI_API_KEY` set. The server listens
on `127.0.0.1:7777` and keeps runs in `tmp/team_checkpoint_endpoints.db`.
The sample population figures are illustrative. Creating and continuing runs
can incur model charges, including calls by the delegated agent. In another
terminal with `curl` and `jq`, ask for a comparison and list the checkpoints.

```bash
runs=http://127.0.0.1:7777/teams/pop-team/runs
result=$(curl -fsS "$runs" -F stream=false \
  -F 'message=Use the sample figures to compare Paris, Tokyo and Lagos.')
run_id=$(printf '%s' "$result" | jq -er '.run_id')
session_id=$(printf '%s' "$result" | jq -er '.session_id')
timeline=$(curl -fsS "$runs/$run_id/checkpoints?session_id=$session_id")
printf '%s' "$timeline" | jq '.checkpoints'
```

Look for a boundary with `is_latest` set to `false`. If you only see the final
entry, repeat the request and explicitly ask for delegation to the Population Agent.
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
index. Fetch the original timeline again to see that it is unchanged. The
team checkpoint records the delegation. The member's tool calls belong to its
own run.
Stop the server with Ctrl+C.
