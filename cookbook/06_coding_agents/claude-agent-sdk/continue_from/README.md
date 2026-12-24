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

## Run one example

Follow the [Claude SDK setup](../README.md) and run a command from the repository root with that environment active. These examples make real provider requests and can incur charges.

| Example | What to inspect |
| --- | --- |
| [Continue a finished run](01_continue_finished_run.py) | Ask for test cases without naming the function again. Compare both run IDs with the stored parent ID. The generated code stays in the conversation. |
| [Fork at a checkpoint](02_fork_from_checkpoint.py) | Read two sales figures, then fork after the first tool result with tools disabled. With separate reads the branch knows only the order count. The script's saved report still contains both figures. |
| [Replay or rewrite](03_replay_user_turn.py) | List Markdown files, add one, then replay the same prompt. The rewritten prompt at message zero asks for bullet counts instead. |
| [Continue in the background](04_background_continue.py) | Follow the review of a FizzBuzz output file. Look for a Read event and a correction to line five. Compare the terminal event with the answer saved in SQLite. |
| [Fork over HTTP](#fork-a-sales-report-over-http) | Use AgentOS to inspect checkpoints, branch after a report and stream a follow-up. |
| [Recover after a tool call](06_recover_failed_tool_run.py) | A local MCP tool records a sample invoice. The first run deliberately hits its turn limit. A new branch uses the receipt with the tool removed. Add `--stream` to see the interrupted turn's events. |
| [Inspect a subagent](07_subagent_checkpoints.py) | A sales analyst reads three rows worth $400. Compare the nested Read with the parent Agent checkpoint. The branch calculates the average without delegating again. |

```bash
python cookbook/06_coding_agents/claude-agent-sdk/continue_from/01_continue_finished_run.py
python cookbook/06_coding_agents/claude-agent-sdk/continue_from/02_fork_from_checkpoint.py
python cookbook/06_coding_agents/claude-agent-sdk/continue_from/03_replay_user_turn.py
python cookbook/06_coding_agents/claude-agent-sdk/continue_from/04_background_continue.py
python cookbook/06_coding_agents/claude-agent-sdk/continue_from/06_recover_failed_tool_run.py
python cookbook/06_coding_agents/claude-agent-sdk/continue_from/07_subagent_checkpoints.py
```

Each script removes its temporary workspace and SQLite database when it exits. The SDK may retain separate state. These examples run locally. They limit the available tools and disable shell execution. A working directory alone does not isolate the filesystem.

The Python background example waits for `await_background_runs()` before closing its event loop. This gives Agno time to finish saving the stream. Keep the HTTP checkpoint requests below in the foreground.

The recovery example uses the invoice ID as a fixed filename and creates it exclusively. Repeating the call in this local exercise returns the existing receipt. For a real service, commit the operation ID, mutation and receipt together.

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
