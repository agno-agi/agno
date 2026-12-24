# Continue a ClaudeAgent run from a step

`ClaudeAgent.continue_run` / `acontinue_run` take the same `continue_from` and `fork` arguments as `Agent.continue_run`, and AgentOS serves them through the same `/continue` and `/checkpoints` endpoints.

## How it works

Every run stores its messages in Agno, and with transcript storage the Claude conversation itself is mirrored into the `agno_transcripts` table. Each fully recorded top-level tool batch is a checkpoint. Continuing from a checkpoint forks the Claude conversation at that message, so the model only remembers what happened up to it, and the continuation runs as a new turn on that branch.

| Call | Effect |
|------|--------|
| `continue_from="end"` (default) with `input` | Append a new instruction after the last message. |
| `continue_from=<message_index>` with `input` | Branch at that checkpoint; the model forgets everything after it. |
| `continue_from="last_user"` without `input` | Re-send the original prompt and produce a fresh answer. |
| `continue_from=0` with `input` | Branch before the prompt, so `input` replaces it. |

A finished run is never rewritten in place. Whatever `fork` is set to, the continuation is a new run in the same session with `forked_from_run_id` and `forked_from_message_index` set, and the source run is kept as is. Later turns in the session continue from the newest branch.

If a later turn cannot resume its SDK session, history recovery follows the active branch's ancestry. Discarded sibling replies are excluded, and the retained source messages appear only once. AgentOS streams and buffers continuation events under the new run's ID, including when a completed run forks automatically; use that ID to resume the branch's stream.

## Cookbooks

Each example starts with a small task in a temporary workspace. Check the files, tool results and run lineage to see what each branch retained.

| File | Scenario | What it shows |
|------|----------|---------------|
| `01_continue_finished_run.py` | Write a Python module and run it, then ask for tests for "the function you just wrote". | A continuation remembers the source run; it is a new run with `forked_from_run_id`. |
| `02_fork_from_checkpoint.py` | Three Bash steps over a CSV file: count rows, sum a column, write a summary. Fork after step one. | The branch knows the row count and not the total; checkpoint listing; files are not rewound. |
| `03_replay_user_turn.py` | List markdown files, add a file, replay the prompt; then rewrite the prompt from message 0. | Replay re-runs tools against the current workspace; `continue_from=0` replaces the prompt. |
| `04_background_continue.py` | Write a script, then run it in a background continuation with `stream=True`. | Live tool and content events from a background run, the final `RunOutput`, and the stored result. |
| `05_agentos_api.py` | [Compare daily sales over HTTP](#fork-a-sales-report-over-http). | `/checkpoints`, `/continue` with `fork=true`, a streamed follow-up, and the session's run lineage. |
| `06_recover_failed_tool_run.py` | Record an invoice once, deliberately exhaust the turn limit, then recover from the stored result. | Completed tool results survive a failed run; continuation does not repeat the write. Add `--stream` to test streaming recovery. |
| `07_subagent_checkpoints.py` | Delegate CSV analysis to a sales analyst subagent, inspect checkpoints, and continue from its parent result. | Internal subagent steps are excluded from checkpoints; the top-level result can be continued. |

A script that consumes a background stream and exits at once can log "Failed to complete event stream": the final output reaches the client before the run finishes its event-stream bookkeeping, and closing the loop cancels that step. `await_background_runs()` from `agno.run.background` waits for it; a server keeps its loop alive and does not need it.

The SDK's default system prompt does not tell the model its working directory, so the cookbooks that create files set `system_prompt` to name it. Bash already runs in `cwd`.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/01_continue_finished_run.py
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/02_fork_from_checkpoint.py
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/03_replay_user_turn.py
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/04_background_continue.py
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/06_recover_failed_tool_run.py
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/06_recover_failed_tool_run.py --stream
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/07_subagent_checkpoints.py
```

### Fork a sales report over HTTP

Follow the [Claude SDK setup](../README.md) first. Start the local server from the repository root. The requests below use your signed-in SDK and can incur charges. Keep the unauthenticated server on loopback. The agent uses only Read. The temporary workspace holds two CSVs. A working directory alone does not isolate the filesystem.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/05_agentos_api.py
```

In another terminal with curl and jq installed, run the commands one step at a time. Check for separate Monday and Tuesday reads before forking. If both files were read in one batch, both results will be part of the same checkpoint.

```bash
base=http://127.0.0.1:7777
runs="$base/agents/continue-demo/runs"
run=$(curl -fsS "$runs" -F session_id=demo -F stream=false \
  -F 'message=Read monday.csv first. Wait for its result, then read tuesday.csv. Report sales totals for each day.')
printf '%s' "$run" | jq '{run_id, content}'
run_id=$(printf '%s' "$run" | jq -er .run_id)
steps=$(curl -fsS "$runs/$run_id/checkpoints?session_id=demo")
printf '%s' "$steps" | jq '.checkpoints[] | {message_index, reason}'
first=$(printf '%s' "$steps" | jq -er 'first(.checkpoints[] | select(.reason=="checkpoint") | .message_index)')
curl -fsS "$runs/$run_id/continue" -F session_id=demo -F stream=false -F fork=true \
  -F "continue_from=$first" -F 'input=Without tools, which sales totals do you already know?' \
  | jq '{content, forked_from_run_id, forked_from_message_index}'
curl -fsSN "$runs/$run_id/continue" -F session_id=demo -F stream=true -F continue_from=end \
  -F 'input=Without tools, which day had higher sales?'
curl -fsS "$base/sessions/demo/runs?type=agent" | jq '.[] | {run_id, forked_from_run_id}'
```

Expect Monday sales of 200 and Tuesday sales of 300. With separate reads, the first branch should know only Monday’s numbers. The follow-up from the end can compare both days. Look for the original run and two new runs with the same parent.

Stop the server with Ctrl+C to discard its temporary workspace and SQLite database.

## Limits

- Requires a database with transcript storage (SqliteDb, AsyncSqliteDb, PostgresDb, AsyncPostgresDb). Only runs recorded with it can be continued.
- Files the agent changed after a checkpoint are not rewound; only the conversation is.
- Cancelled runs cannot be continued.
- Failed runs retain completed tool results. The error stays in the run's content; it is not treated as an assistant transcript entry when continuing.
- Only fully recorded top-level tool batches are checkpoints. Subagent tool steps are not checkpoints. When Claude issues several tool calls in parallel, the batch is a single checkpoint and a branch keeps all of its results; an incomplete batch cannot be used as a continuation boundary.
- `regenerate` and HITL `requirements` are not supported for ClaudeAgent.
