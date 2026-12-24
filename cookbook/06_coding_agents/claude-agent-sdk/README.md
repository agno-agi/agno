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

`ClaudeAgent` takes `retries`, `delay_between_retries` and `exponential_backoff`, the same settings an Agno `Agent` takes. A failed run is retried with the same run id and resumes the SDK session the failed attempt started, so Claude sees the work already done. Errors that would fail again are not retried: `max_turns` and `max_budget_usd` limits, authentication and billing errors, and invalid requests. Cancelled runs are not retried, and cancelling during the backoff wait ends the run.

Three things to know before turning retries on:

- **Combined budget with the job queue.** The durable queue retries a job up to its `max_attempts`, and this setting retries attempts inside each job, so the SDK can be invoked up to `max_attempts × (retries + 1)` times for one run. Set one of the two unless you want that product. On top of both, Claude Code retries transient API errors on its own before reporting a failure, so one Agno attempt can already be several model requests. An error the agent classifies as permanent (limits, authentication, billing, invalid requests) is marked on the run, and the queue fails the job at once instead of re-driving it.
- **Streaming clients see the failed attempt's output first.** The events of a failed attempt have already been sent when the retry starts. The stream then emits a warning event with `type: "retry"` and the new attempt's events follow. Treat everything before that event as superseded: reset the text you have buffered for the run and start again from the event; keep the tool events, since those tools ran. The event carries `attempt` (the attempt that failed, counting from 1), `attempts` (the total allowed) and `delay`, and a run that was retried stores `metadata["attempts"]`. Everything before that event is superseded: either discard it or label it as a failed attempt. The final `RunCompleted` content and the stored run hold only the last attempt's answer; tool calls from every attempt are kept because they ran.
- **Tools are not exactly-once.** The retry resumes the same SDK session and re-sends the prompt, so Claude sees what the failed attempt did but may run a tool again. A tool that completed before the failure is not undone. The same holds when the durable queue re-drives a job after a worker crash: the job restarts from the beginning and tools that already ran run again. Anything a tool changes outside the workspace (an API call, a message, a payment) must be idempotent, or keyed so a repeat is a no-op, before enabling agent retries or queue `max_attempts` above 1.

`claude_retries.py` makes the failure happen on purpose so the retry can be watched: it cuts the first attempt off with a simulated transient error after Claude has answered, then shows the retry resuming the same SDK session, a run that exhausts its retries, a `max_turns` limit that is not retried, and the default of no retries.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/claude_retries.py
```

## Continue from a step

The `continue_from/` folder has one cookbook per scenario: continue a finished run with a new instruction, fork from a tool checkpoint, replay or rewrite the prompt, continue in the background, and the same flow over the AgentOS API. See `continue_from/README.md`.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/continue_from/01_continue_finished_run.py
```

`ClaudeAgent.continue_run` / `acontinue_run` take the same `continue_from` and `fork` arguments as `Agent.continue_run`, and AgentOS serves them through `/agents/{id}/runs/{run_id}/continue` and `/checkpoints`. Each tool result is a checkpoint. Continuing forks the Claude SDK transcript at that message, so the model only remembers what happened up to it; `continue_from="last_user"` without `input` re-sends the original prompt. A finished run is never rewritten in place: like native agents, its continuation is a new sibling run with `forked_from_run_id`, whatever `fork` is set to. Later turns in the session continue from the newest branch.

Requires a database with transcript storage, and only runs recorded with it can be continued. Files the agent changed after the checkpoint are not rewound. `regenerate` and HITL `requirements` are not supported.

## Compaction

Claude Code compacts a long conversation into a summary on its own when the context window fills, or when asked with `/compact`. Through `ClaudeAgent` the slash command is an ordinary run input, and a `PreCompact` hook passed in `options_kwargs` sees every compaction. With transcript storage the compaction lands in `agno_transcripts` like any other line: a `compact_boundary` system entry followed by the summary. A later turn on any replica resumes from the database and continues from that summary.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/compaction.py
```

A very short conversation returns "Not enough messages to compact"; the cookbook adds a few turns first.

## Metrics

Every run reports the tokens, cache usage and cost Claude Code returned for the turn on `RunOutput.metrics`, with one entry per model in `metrics.details["model"]` (Claude Code uses a small helper model next to the main one, and subagents may use others). Agno adds wall-clock `duration` and, when streaming, `time_to_first_token`. The `RunCompleted` event carries the same metrics. Completed runs are added to `session_data["session_metrics"]`, which AgentOS reads for the sessions list, the session view and the metrics page. Like the native Anthropic model, `input_tokens` excludes the cached prefix; cached tokens are in `cache_read_tokens` and `cache_write_tokens`.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/metrics.py
```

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

`cache_read_tokens` counts every API call inside the turn. Claude Code's system prompt, tool schemas and project context are a cached prefix of roughly 15k tokens, and a turn with one tool call makes two API calls, so a cache read figure around 30k for such a turn is expected. Cached reads are billed at a tenth of the input price, which is why cost stays low.

## Images and files

Attachments use the effective SDK workspace, including `options.cwd` and the legacy `options_kwargs` precedence. Relative workspaces produce absolute attachment paths so Claude can open them after changing directories.

Claude Code reads files itself, so attachments reach it the way they reach a person at a terminal. `ClaudeAgent` writes each image or file passed to `run` / `arun` (or uploaded through the AgentOS API and UI) under `cwd/.agno/uploads/<run_id>/` and names the paths in the prompt; Claude opens them with its Read tool, which handles images and PDFs. The folder is removed when the run ends unless `keep_uploads=True`. Before any later turn of the session, the attachments of earlier runs are written back to the uploads folder the session recorded when they were first staged, so the paths Claude already knows resolve again on whichever replica runs that turn (replicas normally share the same layout). If that folder cannot be written there, the files go under the replica's own working directory and the prompt names the new location. A continued or forked run gets the same treatment. The run's `input` records what was attached. Audio and video are rejected before the run starts, with a 400 or a `RunError` event through AgentOS, because Claude Code has no way to use them. The Read tool must be allowed for attachments to be useful.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/claude_media.py
```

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

`output_schema` takes a Pydantic model or a JSON Schema dict, on the agent or per run (`agent.run(..., output_schema=...)`), the same as an Agno `Agent`. The run content is the parsed model, or a dict for a JSON Schema, and `content_type` names it. Claude Code returns the object through a `StructuredOutput` tool call and then replies in prose: the streamed text is that reply, and the `RunCompleted` event and the stored run carry the parsed object. An answer that cannot be parsed stays text and a warning is logged. AgentOS's per-request `output_schema` form field reaches the agent the same way. The schema must describe a JSON object: Claude Code's structured output tool takes an object, and the API rejects an array or scalar root, so a `RootModel[List[...]]` or `{"type": "array"}` is refused with `ValueError` before the run; wrap the value in a model field. The `StructuredOutput` call Claude Code makes to deliver the object is not recorded as a tool call.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/structured_output.py
.venvs/demo/bin/python cookbook/06_coding_agents/claude-agent-sdk/structured_output_tools.py
```

`structured_output_tools.py` pairs a schema with a Bash call and shows that only Bash is recorded as a tool, on both paths, and that a list-rooted schema is refused before the run.

## Background runs and cancellation

`background_cancel.py` serves the agent through AgentOS. Submit runs with `background=true`, poll the run endpoint, or use `stream=true` for indexed SSE. Runs continue after disconnects; the resume endpoint reads the configured event stream. Cancel through the run cancellation endpoint. A run submitted with `stream=false` has no event stream to attach to later: nothing is published while it runs and no events are stored with it, so the resume endpoint answers with its status and zero events. Choose `stream=true` at submission when live or replayed events are needed, and poll the run endpoint otherwise.

Run `background_cancel.py --verify` to start a real streamed turn, cancel after its first content event, and verify CANCELLED in the database. Multi-replica resume and cancellation require shared event-stream and cancellation-manager backends. Stored-event replay after the event-stream TTL is a follow-up.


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
