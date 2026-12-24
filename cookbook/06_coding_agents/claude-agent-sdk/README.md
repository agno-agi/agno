# Claude: SDK to AgentOS

Start with the [shared setup](../README.md#start-here), then install the tested
SDK version in that environment:

```bash
uv pip install 'claude-agent-sdk==0.2.165'
```

Authenticate through your existing Claude CLI login, or export
`ANTHROPIC_API_KEY` in your shell. Do not put credentials in these files.
The examples use `claude-sonnet-5-5` directly.

## 1. Run the smallest example

```bash
python cookbook/06_coding_agents/claude-agent-sdk/claude_basic.py
```

Inspect the answer and Agno run ID. An order of exactly 100 dollars qualifies
for free shipping. This prompt contains the policy, so no file read is needed.
The script uses `print_response(..., stream=True)`, which displays the terminal status and raises
on failed or cancelled runs, so errors exit nonzero.

For interactive use, Agno also provides formatted output:

```python
from agno.agents.claude import ClaudeAgent

agent = ClaudeAgent(model="claude-sonnet-5-5", tools=[])
agent.print_response("What is a Python context manager?", stream=True)
```

In an async application, use `await agent.aprint_response(..., stream=True)`. Both methods
return the final `RunOutput`; use `raise_on_error=False` only when you want to
handle failed or cancelled results yourself. See the shared
[3.2 migration notes](../README.md#adapter-api-changes-for-32).

## 2. Compare with the native SDK

```bash
python cookbook/06_coding_agents/claude-agent-sdk/claude_native_sdk.py
```

The prompt, model and corresponding execution settings match `claude_basic.py`.
The native example iterates `query()` messages and checks `ResultMessage`.
The Agno adapter uses a per-run `ClaudeSDKClient`, wraps output in `RunOutput`,
and translates streaming messages into Agno events. Both delegate the actual
loop to Claude; Agno does not replace it.

The comparison is about API shape, not identical prose or latency. These
one-shot scripts do not configure an Agno database or establish durable resume.

Official reference: [Claude Python SDK](https://code.claude.com/docs/en/agent-sdk/python).

## 3. Watch actual tools

```bash
python cookbook/06_coding_agents/claude-agent-sdk/claude_tools.py
```

This time the policy is not supplied in the prompt: the harness must read
`shipping.py` and `orders.json`. `print_response(..., stream=True)` displays
streaming text and a Tool Calls panel. Expect fees of 8, 0 and 0 dollars.
The returned `result.tools` retains the full tool results; the live test checks
those results contain the fixture data, rather than trusting the explanation.
Use `agent.run(..., stream=True)` when you need to handle individual events.

Only the SDK's `Read` tool is exposed, and `dontAsk` denies permission
requests instead of waiting for unattended approval. `allowed_tools` alone
does not remove other tools, so `tools=["Read"]` specifies the actual
built-in tool set. User/project settings are not loaded and ambient MCP configuration
is disabled. The working directory is a starting point, not a filesystem jail.

## 4. Serve the same review through AgentOS

```bash
python cookbook/06_coding_agents/claude-agent-sdk/claude_agentos.py
```

In another terminal:

```bash
curl -fsS http://127.0.0.1:7777/health
curl -fsS http://127.0.0.1:7777/agents
curl --no-buffer -fsS http://127.0.0.1:7777/agents/claude-reviewer/runs \
  -F 'message=Read shipping.py and orders.json. Explain the fee for each order. Do not modify files.' \
  -F 'session_id=claude-shipping-review' -F 'stream=true'
```

This streams SSE. Use `stream=false` for a single JSON response. Run one provider
server at a time, or set `PORT=7778` for the second server.

Copy the returned `run_id` and read the stored result:

```bash
curl -fsS 'http://127.0.0.1:7777/agents/claude-reviewer/runs/RUN_ID?session_id=claude-shipping-review'
```

Agno stores product-facing run/tool data in `tmp/harnesses/claude/runs.db`.
The SQLite adapter also enables Claude's native transcript mirror.
A completed answer can still carry a `transcript_persistence_failed` warning;
inspect metadata before treating native state as durable. This exercise does
not validate cross-process restoration. See the
[existing transcript exercise](#durable-transcripts).

The local server has no authentication. Use PostgreSQL and explicit
authorization for production. Background jobs, disconnects and recovery are
follow-up exercises, not guarantees demonstrated here.

## Configure Claude without a keyword dictionary

Use named parameters for ordinary configuration: `model`, `effort`, `system_prompt`,
`cwd`, `tools`, `allowed_tools`, `disallowed_tools`, `permission_mode`,
`max_turns`, `max_budget_usd`, `mcp_servers`, `setting_sources`,
`strict_mcp_config`, `skills` and `plugins`. These retain the SDK's semantics.
For example, `skills` accepts exact skill names or `"all"`; if you explicitly
select `tools`, include `"Skill"` to make those skills invocable. Plugin
configurations use the native SDK's local plugin shape.

You can also reuse the SDK's typed options object:

```python
from claude_agent_sdk import ClaudeAgentOptions
from agno.agents.claude import ClaudeAgent

options = ClaudeAgentOptions(
    tools=["Read"],
    allowed_tools=["Read"],
    permission_mode="dontAsk",
    setting_sources=[],
    strict_mcp_config=True,
)
agent = ClaudeAgent(model="claude-sonnet-5-5", cwd="./my-project", options=options)
```

- Non-`None` named parameters override `options`. Empty lists/dictionaries,
  empty strings, zero and `False` are explicit overrides; `None` inherits.
- Agno copies configuration containers per run. It does not deep-copy native
  callbacks, MCP server instances or session-store objects.
- Use `run`/`arun` with `session_id` and `stream` for Agno conversations and
  streaming. Native `resume`, `session_id`, `continue_conversation` and
  `fork_session` cannot select a different conversation through `options`.
  Conflicting `include_partial_messages` and raw CLI lifecycle flags raise
  errors rather than silently overriding Agno's run settings.
- A native `session_store` supplied through `options` takes precedence over
  Agno's transcript mirror. `enable_file_checkpointing=True` disables that
  mirror because the SDK cannot combine the two. These options do not change
  where Agno saves product-facing runs.

`options_kwargs` is deprecated. Existing dictionaries still work and emit a
`DeprecationWarning`; they retain their old precedence over named parameters.
Do not pass both forms. When migrating to `options=ClaudeAgentOptions(...)`,
remove duplicate settings or place the intended override in a named parameter.
Native session/streaming conflicts are rejected for the legacy form too.

## Validate and continue

Use [TEST_PROMPT.md](../../93_frameworks/TEST_PROMPT.md) for reproducible live tests and
[TEST_LOG.md](TEST_LOG.md) for observations. Continue with the session, MCP and background examples below.


## More Claude examples

- [claude_session.py](claude_session.py) saves two turns in PostgreSQL. See its docstring for database setup.
- [claude_session_agentos.py](claude_session_agentos.py): sessions through AgentOS.
- [claude_mcp_tools.py](claude_mcp_tools.py): connect native MCP tools.
- [transcript_store.py](transcript_store.py): inspect transcript mirroring and restoration.
- [background_cancel.py](background_cancel.py): background execution and cancellation.

Each exercise has its own setup and validation history in [TEST_LOG.md](TEST_LOG.md).

## Durable transcripts

Claude Code keeps each conversation as a JSONL transcript on the local disk of the machine that ran it. When `ClaudeAgent` has a database that supports transcript storage, every transcript line is also mirrored into the `agno_transcripts` table, and a later turn on any machine resumes the conversation from the database instead of the local file.

`transcript_store.py` runs the whole flow and prints the table after each step. Replica A runs a turn and stores a fact. Replica B is a second agent instance with a different working directory, so replica A's local transcript is invisible to it. It resumes from the database, answers from the stored conversation, and appends its own lines to the same transcript.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/transcript_store.py
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/transcript_store.py --postgres
```

The `--postgres` flag uses the container from `cookbook/scripts/run_pgvector.sh`. A normal `claude login` or `ANTHROPIC_API_KEY` is enough: for a store-backed resume the SDK writes the transcript into a temporary config directory and copies the caller's credentials into it, including macOS Keychain logins.

Use PostgreSQL in production. Transcript storage supports PostgresDb, AsyncPostgresDb, SqliteDb, and AsyncSqliteDb. `project_key` defaults to the agent id; set a stable tenant-specific value when sharing a database. Other database adapters retain local-file resume behavior. Workspace files are not persisted by this store.

The `agno_transcripts` table is created on first use. A development database that ran an earlier build of this feature has an older table shape and raises a schema mismatch; drop the table and it is recreated.

## Retries

Try [claude_retries.py](claude_retries.py) after the SDK setup above. Each run checks a single shipping rule. The agent disables built-in tools and limits turns and cost per attempt. Provider requests can incur charges.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/claude_retries.py
```

On the first attempt, expect `COMPLETED`, an attempt count of 1 and a suggestion to replace `>` with `>=`. A transient failure can trigger two more attempts after one and two seconds. The script prints each retry notice, discards provisional text and displays only the final answer. It exits nonzero if the run fails or is cancelled.

`retries=0` is the default. Claude can resume the same SDK session once it has started. The script uses temporary SQLite and a fresh working directory. The SDK may keep its own data outside that directory. Turn and budget limits, authentication, billing and invalid requests can stop retries early. Cancelled runs are never retried.

### Retry budgets and side effects

- The durable job queue can invoke the adapter up to `max_attempts × (retries + 1)` times. A single invocation may make multiple SDK requests. Errors classified as permanent also stop queue retries.
- The `retry` warning reports the failed `attempt`, total allowed `attempts` and next `delay`. For a retried run, `metadata["attempts"]` records the actual count. A stream may already have displayed text from the failed attempt. Use the terminal `RunOutput` for the final answer.
- Tool calls remain in run history. A retry resends the prompt and may repeat completed operations. Use read-only work or make changes idempotent before enabling retries.

## Continue from a step

The `continue_from/` folder has one cookbook per scenario: continue a finished run with a new instruction, fork from a tool checkpoint, replay or rewrite the prompt, continue in the background, and the same flow over the AgentOS API. See `continue_from/README.md`.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/01_continue_finished_run.py
```

`ClaudeAgent.continue_run` / `acontinue_run` take the same `continue_from` and `fork` arguments as `Agent.continue_run`, and AgentOS serves them through `/agents/{id}/runs/{run_id}/continue` and `/checkpoints`. Each tool result is a checkpoint. Continuing forks the Claude SDK transcript at that message, so the model only remembers what happened up to it; `continue_from="last_user"` without `input` re-sends the original prompt. A finished run is never rewritten in place: like native agents, its continuation is a new sibling run with `forked_from_run_id`, whatever `fork` is set to. Later turns in the session continue from the newest branch.

Requires a database with transcript storage, and only runs recorded with it can be continued. Files the agent changed after the checkpoint are not rewound. `regenerate` and HITL `requirements` are not supported.

## Compaction

Run [compaction.py](compaction.py) after setting up the SDK. This sends a 240-line sample test log and makes several provider requests. Compaction can also incur charges.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/compaction.py
```

Claude receives `/compact` as a turn in the same session. Look for the `manual` trigger from the `PreCompact` hook and a summary preview from SQLite. A second agent in a different working directory opens the same database with the same project key and session ID. Check its answer for `ember-kite-42`. The demo requires native resume so a missing SDK session cannot silently switch to reconstructed history.

Summaries can omit details. Compare the answer with the original fact. If the conversation is too short to compact, increase the length of the sample log. Claude can also compact automatically as context fills. This example requests manual compaction. Its temporary workspace and database are removed on exit.

## Metrics

Run [metrics.py](metrics.py) after the SDK setup. The first turn answers without tools. The streamed follow-up can read one sample test report. Both turns can incur charges.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/metrics.py
```

Look for an answer of 15, the token counts for each turn and two saved runs. Claude Code reports cache reads and writes separately from uncached input. It can also supply costs and a model breakdown in `metrics.details["model"]`. The example prints optional fields only when available.

Read the first turn's `RunOutput.metrics` and the second turn's `RunCompletedEvent.metrics`. Agno adds duration and, when available, time to the first token. Compare the two turns with `session_data["session_metrics"]` in SQLite. Missing usage can leave token counts at zero.

### Compare two runs in AgentOS

Start the local server from the repository root. The requests below use your signed-in SDK and can incur charges. Keep the unauthenticated server on loopback. The agent has no built-in tools.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/metrics_agentos.py
```

In another terminal with curl and jq installed, send one JSON request and one streamed request in the same session.

```bash
base=http://127.0.0.1:7777
runs="$base/agents/claude-metrics/runs"
curl -fsS "$runs" -F session_id=demo -F stream=false -F 'message=Reply with just OK.' | jq .metrics
curl -fsSN "$runs" -F session_id=demo -F stream=true -F 'message=What is 17 times 3? Reply with just the number.' \
  | sed -n 's/^data: //p' | jq 'select(.event=="RunCompleted") | .metrics'
curl -fsS "$base/sessions/demo?type=agent" | jq .metrics
curl -fsS "$base/sessions?type=agent" | jq '.data[] | {session_id, total_tokens}'
curl -fsS -X POST "$base/metrics/refresh"
curl -fsS "$base/metrics" | jq .
```

Add the first two `total_tokens` values. The session total and the sessions list should agree with the sum. After a refresh, look for `agent_runs_count` of two and a model breakdown for the day. If a refresh is already running, retry the last two requests once it finishes.

Stop the server with Ctrl+C to discard its temporary workspace and SQLite database.

## Images and files

Run [claude_media.py](claude_media.py) from the repository root with the SDK configured. Both turns can incur charges.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/claude_media.py
```

Claude receives the paths of a [workflow diagram](../../04_workflows/assets/step_io_flow.png) and release notes. It uses `Read` to open both. Look for “Custom Execution Function” and the codename `tangerine-walrus-88`. A second agent using the same session and SQLite database asks for the owner without attaching the notes again. Expect “platform team” and both cleanup checks to print `True`.

The two workspaces are local directories. The SDK can retain separate state. A working directory alone does not isolate the filesystem.

Agno stages attachment bytes under the active workspace's `.agno/uploads/<run_id>/` and normally removes them after the turn. `keep_uploads=True` retains the staging files. The stored run input keeps the original attachments. Later turns can restore attachments from up to ten recent runs on the active branch. The adapter uses the current workspace and reports relocated paths when needed. Audio and video inputs are unsupported.

## One turn per session

Claude Code keeps one conversation per Agno session (the transcript); overlapping turns can corrupt it. Reuse one agent instance and serialize turns for each session. When the adapter detects an in-flight turn on that instance, or a pending/running run in the stored session, it raises `SessionBusyError` before execution (HTTP 409 from AgentOS, or a `RunError` event with `error_type: session_busy` on a stream). The error names the blocking run.

This check is not an atomic claim across agent instances or replicas. Simultaneous requests can race, and a direct foreground run has no in-flight database row before execution. Applications must serialize same-session submissions across replicas; the check alone does not provide distributed mutual exclusion.

A run row left pending or running by a crash keeps its session busy until that run is cancelled. The durable queue sweeps crashed queued runs on its own; cancel an orphaned background run through the run cancellation endpoint. With the built-in Postgres, Redis or in-memory queue store, durably queued turns on one session are admitted one at a time in the order the store accepted them: a waiting turn stays queued and spends no attempt or worker slot until the active turn finishes (see `cookbook/05_agent_os/background_tasks/queue_per_session.py`). A third-party queue store that does not advertise `serializes_sessions = True` falls back to re-driving a busy turn after the retry delay, where attempts can run out before the active turn finishes. Direct, non-queued calls on the same session are not admitted this way; serialize those in the application.

### Try two turns in the same session

Start [the local server](session_busy_agentos.py) with the Claude setup above. This example disables Claude's tools. Keep the unauthenticated server on loopback. Each accepted turn can incur charges.

```bash
uv pip install "agno[os]"
python cookbook/06_coding_agents/claude-agent-sdk/session_busy_agentos.py
```

From another terminal, start a background run and immediately ask a follow-up. Both requests use the same session ID.

```bash
curl -i http://127.0.0.1:7777/agents/claude/runs \
  -F 'session_id=garden' -F 'stream=false' -F 'background=true' \
  -F 'message=Write a twelve-week guide to growing tomatoes in pots.'

curl -i http://127.0.0.1:7777/agents/claude/runs \
  -F 'session_id=garden' -F 'stream=false' \
  -F 'message=What supplies should I buy for the first week?'
```

The first response returns HTTP 202 and a run ID. If the first turn is still running, the second returns HTTP 409 with `session_busy`. AgentOS keeps the connection open. If the first turn has already finished, the follow-up can succeed immediately.

Replace `RUN_ID` with the ID from the first response to check progress.

```bash
curl 'http://127.0.0.1:7777/agents/claude/runs/RUN_ID?session_id=garden'
```

After `COMPLETED`, retry any refused follow-up. Look for HTTP 200 and a list of supplies. Stop the server with Ctrl+C. Agno keeps run state in memory for this process. Claude may retain its own transcript.

## Structured output

Choose one command after the SDK setup. Each invocation submits a separate review and can incur charges.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/structured_output.py
python cookbook/06_coding_agents/claude-agent-sdk/structured_output.py --stream
python cookbook/06_coding_agents/claude-agent-sdk/structured_output.py --count
```

The first two commands summarize the Python files in the shared sample project. Look for `shipping.py` in the final `ProjectSummary`. Only `Read` and `Glob` are enabled. The last command overrides the model for one run with a JSON Schema and prints the number of Python files.

To see how tools appear in run history, try a checklist extraction with or without streaming.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/structured_output_tools.py
python cookbook/06_coding_agents/claude-agent-sdk/structured_output_tools.py --stream
```

Claude reads a temporary release note. Look for Nina, her two tasks and a recorded `Read`. The SDK's internal `StructuredOutput` call stays out of public tool history.

Use an object as the schema root and put lists inside named fields. Streamed text is provisional. Check the final content type before using it, since an unparseable response can remain text even on a completed run.

## Background runs and cancellation

Run the cancellation example from the repository root after the SDK setup above. Provider requests can incur charges.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/background_cancel.py --demo
```

This starts a background turn in a temporary directory. The script requests cancellation as soon as text arrives and reads the final status from SQLite. Look for `CANCELLED`. A fast answer can finish first and report `COMPLETED`. The demo removes the temporary database on exit. The SDK may retain its native history separately.

To drive the same operation over HTTP, run the server without `--demo`. Keep this unauthenticated example on loopback.

```bash
python cookbook/06_coding_agents/claude-agent-sdk/background_cancel.py
```

From a second terminal, start a turn. Use the `run_id` from the HTTP 202 response in the following requests.

```bash
RUNS=http://127.0.0.1:7777/agents/claude-agent-sdk-background/runs
curl -sS "$RUNS" -F 'message=Draft ten shipping policy test cases. Do not use tools.' \
    -F 'session_id=shipping-checks' -F 'background=true' -F 'stream=false'
```

```bash
RUN_ID="replace-with-the-run-id"
curl -sS -X POST "$RUNS/$RUN_ID/cancel?session_id=shipping-checks"
curl -sS "$RUNS/$RUN_ID?session_id=shipping-checks"
```

Poll the last URL again if the run is still active. Submit with `stream=true` for indexed server-sent events. Disconnecting leaves the run active. A non-streaming submission has no live event stream to resume. Across replicas, configure shared cancellation and event-stream backends.

Stop the server with Ctrl+C. Runs persist in `tmp/claude-agent-sdk-background.db`. Claude runs without built-in tools or workspace settings.

### Transcript write failures

If the SDK exhausts transcript-store retries, the response remains completed and retains its content.
`RunOutput.metadata["warnings"]` contains a `transcript_persistence_failed` warning, also saved in run
history. Streaming callers receive a `CustomEvent` with the same `warning` object. The warning means
another replica may be unable to recover the complete conversation. The adapter does not reexecute
completed model work or tool side effects to repair the mirror.

### When transcripts stay on local disk

A database without transcript storage logs a warning once and the agent continues with the SDK's
local-disk transcripts, so resume works on the machine that ran the session. Transcript storage is also
skipped, with a warning, when `enable_file_checkpointing` is set in `options=ClaudeAgentOptions(...)`, because the SDK
does not allow the two together. A `session_store` supplied through these native `options` is used as is.
The legacy `options_kwargs` dictionary is deprecated; see the
[current configuration guide](#configure-claude-without-a-keyword-dictionary).
