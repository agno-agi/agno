# Recover an interrupted run

When a worker stops after a tool call, a new worker needs to know what the tool returned. Set `checkpoint="tool-batch"` to save each completed tool batch. The agent can then resume from the saved result. This costs one extra database write per batch.

Start with [crash recovery](crash_recovery.py). The script starts a child process, stops it after a shipment lookup and continues the run from a temporary SQLite file. Set `OPENAI_API_KEY` and run from the repository root. Model requests can incur charges.

```bash
.venvs/demo/bin/python cookbook/02_agents/16_checkpointing/crash_recovery.py
```

Look for the same run ID, `delivery`, first in the running state and then completed. The shipment lookup should appear in the saved checkpoint.

## Recover a question after an outage

Install `openai` and `sqlalchemy` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Run `python cookbook/02_agents/16_checkpointing/tool_error_persistence.py` from the repository root. The departure board raises an error on purpose. Look for the saved tool error and the agent’s advice. If the model skips the lookup, the script says so.

The next question goes to a simulated unavailable model. That call stays local and leaves your credentials alone. The initial inquiry and the retry use OpenAI and can incur charges. Compare the interrupted and resumed run IDs. The second session should contain one completed run in `tmp/agent_departures.db`.

## Inspect a checkpoint through AgentOS

Start the [local server](checkpoint_endpoints.py) and keep the terminal open.

```bash
.venvs/demo/bin/python cookbook/02_agents/16_checkpointing/checkpoint_endpoints.py
```

The server listens
on `127.0.0.1:7777` and keeps runs in `tmp/agent_checkpoint_endpoints.db`.
The sample population figures are illustrative. Creating and continuing runs
can incur model charges. In another terminal with `curl` and `jq`, ask for a comparison and list the checkpoints.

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

## Related examples

[Regenerate an answer](../17_regenerate/), [rewind a run](../18_time_travel/) or [copy a session](../19_fork_session/).
