# Codex: SDK to AgentOS

Start with the [shared setup](../README.md#set-up-agno), then install the tested
SDK version in that environment:

```bash
uv pip install 'openai-codex==0.162.1'
```

Export `OPENAI_API_KEY` to authenticate `CodexAgent` automatically. Agno uses
the key from the Codex process environment, including overrides in `env` or
`client_options.env`, before starting or resuming a thread or compacting it.
An existing ChatGPT or other non-API-key login is preserved. Without a key,
Codex uses its existing authentication (`codex login`).

The native SDK example requires an existing login. To authenticate it directly
with an API key, run:

```bash
python - <<'PY'
import os
from openai_codex import Codex

with Codex() as codex:
    codex.login_api_key(os.environ["OPENAI_API_KEY"])
PY
```

This stores authentication using the SDK's login mechanism. Do not put
credentials in the example files. Check each script for its model. Scripts that read `CODEX_MODEL` let you override it in the environment.
The Python SDK supplies a pinned Codex app-server runtime.

## 1. Run the smallest example

```bash
python cookbook/06_coding_agents/00_quickstart/codex_basic.py
```

Inspect the answer and Agno run ID. An order of exactly 100 dollars qualifies
for free shipping. This prompt contains the policy, so no file read is needed.
The script uses `print_response(..., stream=True)`, which displays the terminal status and raises
on failed or cancelled runs, so errors exit nonzero. The method returns the final
`RunOutput`; its async equivalent is `aprint_response()`. See the shared
[3.2 migration notes](../README.md#adapter-api-changes-for-32).

## 2. Compare with the native SDK

```bash
python cookbook/06_coding_agents/02_codex/codex_native_sdk.py
```

The prompt, model and corresponding execution settings match [codex_basic.py](../00_quickstart/codex_basic.py).
The native example creates an `AsyncCodex` client, a thread and a turn, then
prints text deltas from `turn.stream()`. If no text deltas arrive, it uses the completed message. An incomplete or failed turn exits nonzero. Set `CODEX_MODEL` to override the default `gpt-6.1-terra` for both examples.
Agno manages those calls and returns a `RunOutput`. Codex still executes the
agent loop; its native thread ID is distinct from an Agno run/session ID.

The comparison is about API shape, not identical prose or latency. These
one-shot scripts do not configure an Agno database or establish durable resume.

Official reference: [Codex Python SDK](https://learn.chatgpt.com/docs/codex-sdk#python-library).

## Configure the adapter and native SDK

Use named settings for common configuration, including `mcp_servers`,
`model_provider` and `service_tier`. Advanced settings have three distinct scopes:

```python
from openai_codex import CodexConfig
from agno.agents.codex import CodexAgent, ThreadOptions, TurnOptions

thread_options: ThreadOptions = {"ephemeral": True}
turn_options: TurnOptions = {"effort": "low"}

agent = CodexAgent(
    model="gpt-6.1-terra",
    sandbox_mode="read-only",
    approval_mode="deny_all",
    client_options=CodexConfig(client_name="shipping_review"),
    thread_options=thread_options,
    turn_options=turn_options,
)
agent.print_response("Explain when a shipping fee should be waived.", stream=True)
```

- `client_options` accepts the native `CodexConfig`: executable, process environment,
  launch arguments and client identity. Named `codex_bin` and `env` override it.
- `thread_options` configures thread creation/resume. Agno filters start-only and
  resume-only keys for the relevant operation. Ephemeral threads are never saved
  as resumable, including when configured through this dictionary.
- `turn_options` configures each turn. Both option dictionaries expose typed keys
  for editor completion; they use native SDK parameter names.
- `config` remains the native **thread** configuration dictionary. `mcp_servers`
  replaces its `mcp_servers` entry; use `mcp_servers={}` to clear that entry.

Explicit non-`None` named settings win over matching thread and turn options,
including empty strings, empty dictionaries and `False`. `None` inherits the
option/SDK default. Options are copied before use; the adapter does not mutate
caller-owned dictionaries or `CodexConfig`.

Commands that exit non-zero, declined commands, and failed MCP tools are stored
with `tool_call_error=True` and their output or error message as the result.

`thread_kwargs` and `turn_kwargs` are deprecated aliases. Rename them to
`thread_options` and `turn_options`; do not pass both forms. Named settings now
win over aliases too, which changes calls that previously supplied conflicting
values. Unknown option keys fail clearly.

Agno currently accepts **string prompts** for Codex. Native `TextInput`, image,
skill, mention and external-message objects are rejected instead of being silently
stringified. Use the native SDK for those input types. This restriction applies
to both streaming and non-streaming, sync and async runs.

## 3. Watch actual tools

```bash
python cookbook/06_coding_agents/00_quickstart/codex_tools.py
```

Compare the answer with the tool result previews printed below it. Codex needs to read `shipping.py` and `orders.json` in the [sample project](../data/sample_project/). Expect fees of 8, 0 and 0 dollars. A missing successful tool result stops the script, even if the model offered an answer.

This example uses native read-only permissions and denies escalation. Codex can still issue local read commands and inherit local configuration. Use the bundled project and check your SDK settings. The working directory does not isolate the process.

## 4. Serve the same review through AgentOS

```bash
python cookbook/06_coding_agents/02_codex/codex_agentos.py
```

In another terminal:

```bash
curl -fsS http://127.0.0.1:7777/health
curl -fsS http://127.0.0.1:7777/agents
curl --no-buffer -fsS http://127.0.0.1:7777/agents/codex-reviewer/runs \
  -F 'message=Read shipping.py and orders.json. Explain the fee for each order. Do not modify files.' \
  -F 'session_id=codex-shipping-review' -F 'stream=true'
```

This streams SSE. Use `stream=false` for a single JSON response. Run one provider
server at a time, or set `PORT=7778` for the second server.

Copy the returned `run_id` and read the stored result:

```bash
curl -fsS 'http://127.0.0.1:7777/agents/codex-reviewer/runs/RUN_ID?session_id=codex-shipping-review'
```

Agno stores product-facing run/tool data in `tmp/harnesses/codex/runs.db`.
The Agno session stores `codex_thread_id`; Codex's authoritative rollout
files remain in its local Codex home, not this SQLite database. A stored thread
ID alone is insufficient on a different machine. See the
[existing session examples](#how-sessions-work).

The local server has no authentication. Use PostgreSQL and explicit
authorization for production. Background jobs, disconnects and recovery are
follow-up exercises, not guarantees demonstrated here.

## Validate and continue

Use [TEST_PROMPT.md](../../93_frameworks/TEST_PROMPT.md) for reproducible live tests and
[TEST_LOG.md](TEST_LOG.md) for observations. Continue with the session, MCP and background examples below.


## More Codex examples

- [codex_session.py](codex_session.py) asks two shipping questions under one new session ID. Look for the $100 threshold in the second answer. The SQLite file is `tmp/codex_sessions.db`.
- [codex_session_agentos.py](codex_session_agentos.py): sessions through AgentOS.
- [codex_mcp_tools.py](codex_mcp_tools.py): connect native MCP tools.
- [codex_structured_output.py](codex_structured_output.py): parsed Pydantic models or JSON Schema objects, configured on the agent or per run. Schemas require an object root. Streaming text may include commentary; the completed run carries the parsed answer.
- [codex_metrics.py](codex_metrics.py): per-run token usage and session totals.
- [codex_metrics_agentos.py](codex_metrics_agentos.py): metrics through the AgentOS API.
- [codex_retries.py](codex_retries.py): transient failures, retry limits and permanent errors.
- [codex_compaction.py](codex_compaction.py): compact and resume a stored thread.
- [background_cancel.py](background_cancel.py): background execution and cancellation.

Each exercise has its own setup and validation history in [TEST_LOG.md](TEST_LOG.md).

## How sessions work

Each Agno `session_id` maps to one Codex thread. The thread id is stored on the
Agno session (`session_data["codex_thread_id"]`) when a `db` is configured, so
the mapping survives restarts. Without a `db` the mapping is kept in memory for
the lifetime of the agent object.

If a thread cannot be resumed (for example `ephemeral=True`, or the Codex
session files were removed), the adapter starts a fresh thread and prepends the
persisted chat history to the prompt so context is not lost.

## Retries

Try [codex_retries.py](codex_retries.py) after the SDK setup above. Each run checks a single shipping rule. The SDK takes its native model name. Set `CODEX_MODEL` to override `gpt-6.1-terra`. The thread is read-only and denies approval requests. Provider requests can incur charges.

```bash
python cookbook/06_coding_agents/02_codex/codex_retries.py
```

On the first attempt, expect `COMPLETED`, an attempt count of 1 and a suggestion to replace `>` with `>=`. A transient failure can trigger two more attempts after one and two seconds. The script prints each retry notice, discards provisional text and displays only the final answer. It exits nonzero if the run fails or is cancelled.

`retries=0` is the default. Codex can resume the same thread once it has started. The script uses temporary SQLite and a fresh working directory. The SDK may keep its own data outside that directory. Session budgets, usage limits, context overflow, authentication and policy failures can stop retries early. Cancelled runs are never retried.

### Retry budgets and side effects

- The durable job queue can invoke the adapter up to `max_attempts × (retries + 1)` times. A single invocation may make multiple SDK requests. Errors classified as permanent also stop queue retries.
- The `retry` warning reports the failed `attempt`, total allowed `attempts` and next `delay`. For a retried run, `metadata["attempts"]` records the actual count. A stream may already have displayed text from the failed attempt. Use the terminal `RunOutput` for the final answer.
- Tool calls remain in run history. A retry resends the prompt and may repeat completed operations. Use read-only work or make changes idempotent before enabling retries.

## Compaction

Run [codex_compaction.py](codex_compaction.py) after setting up the SDK. This sends a 240-line sample test log and makes several provider requests. Compaction can also incur charges.

```bash
python cookbook/06_coding_agents/02_codex/codex_compaction.py
```

The agent waits for each turn before calling `compact()` on the session. Look for the completion message and the codename `ember-kite-42` in the next answer. A missing native thread returns `False`. A busy session must finish before you compact it. The SDK keeps the native thread files separately from the temporary SQLite database, which stores the thread ID.

Summaries can omit details. Compare the answer with the original fact. The script removes its temporary workspace and database on exit. Codex may retain thread files outside that directory.

## Metrics

Run [codex_metrics.py](codex_metrics.py) after the SDK setup. The two turns can incur charges.

```bash
python cookbook/06_coding_agents/02_codex/codex_metrics.py
```

Look for the streamed answer of 51 and two saved runs. Codex counts cached tokens in its input total. When a turn makes several requests, Agno tracks changes in cumulative thread usage to measure the whole turn. The SDK can report cached input and reasoning tokens. This integration does not report cost.

Read the first turn's `RunOutput.metrics` and the second turn's `RunCompletedEvent.metrics`. Agno adds duration and, when available, time to the first token. Compare the two turns with `session_data["session_metrics"]` in SQLite. Missing usage can leave token counts at zero.

### Compare two runs in AgentOS

Start the local server from the repository root. The requests below use your signed-in SDK and can incur charges. Keep the unauthenticated server on loopback. The Codex workspace is read-only.

```bash
.venvs/demo/bin/python cookbook/06_coding_agents/02_codex/codex_metrics_agentos.py
```

In another terminal with curl and jq installed, send one JSON request and one streamed request in the same session.

```bash
base=http://127.0.0.1:7777
runs="$base/agents/codex-metrics/runs"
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

Run [codex_media.py](codex_media.py) from the repository root with the SDK configured. This turn can incur charges.

```bash
python cookbook/06_coding_agents/02_codex/codex_media.py
```

Codex receives a [workflow diagram](../../04_workflows/assets/step_io_flow.png) as a native image and a path to the timing CSV. Look for “Custom Execution Function”, a total of 200 milliseconds and a cleanup result of `True`. The native runtime needs permission to read the CSV. This example uses `sandbox_mode="read-only"` and denies requests for additional permissions.

The SDK may keep separate thread files. Relative attachment paths are resolved against the effective working directory. The named `cwd` takes precedence over the turn and thread workspaces.

Agno stages attachment bytes under the active workspace's `.agno/uploads/<run_id>/` and normally removes them after the turn. `keep_uploads=True` retains the staging files. The stored run input keeps the original attachments. Later turns can restore attachments from up to ten recent runs on the active branch. The adapter uses the current workspace and reports relocated paths when needed. Audio and video inputs are unsupported.

## Sandbox and approvals

| Setting | Values | Notes |
|---|---|---|
| `sandbox_mode` | `read-only`, `workspace-write`, `full-access` | Filesystem access for commands and edits |
| `approval_mode` | `auto_review`, `deny_all` | How escalated permission requests are handled. There is no interactive prompt, so `deny_all` is the safe choice for unattended servers |

Test results are tracked in `TEST_LOG.md`.

## One turn per session

Codex keeps one conversation per Agno session (the thread); overlapping turns can corrupt it. Reuse one agent instance and serialize turns for each session. When the adapter detects an in-flight turn on that instance, or a pending/running run in the stored session, it raises `SessionBusyError` before execution (HTTP 409 from AgentOS, or a `RunError` event with `error_type: session_busy` on a stream). The error names the blocking run.

This check is not an atomic claim across agent instances or replicas. Simultaneous requests can race, and a direct foreground run has no in-flight database row before execution. Applications must serialize same-session submissions across replicas; the check alone does not provide distributed mutual exclusion. If the Codex app-server reports "already has an active writer", the adapter maps it to `SessionBusyError`; configured agent retries can retry after backoff. This backstop does not replace application-side serialization.

A run row left pending or running by a crash keeps its session busy until that run is cancelled. The durable queue sweeps crashed queued runs on its own; cancel an orphaned background run through the run cancellation endpoint. With the built-in Postgres, Redis or in-memory queue store, durably queued turns on one session are admitted one at a time in the order the store accepted them: a waiting turn stays queued and spends no attempt or worker slot until the active turn finishes (see `cookbook/05_agent_os/30_background_tasks/queue_per_session.py`). A third-party queue store that does not advertise `serializes_sessions = True` falls back to re-driving a busy turn after the retry delay, where attempts can run out before the active turn finishes. Direct, non-queued calls on the same session are not admitted this way; serialize those in the application.

## Structured output

After the SDK setup, choose one command. Each submits a separate prompt in a temporary workspace and can incur charges.

```bash
python cookbook/06_coding_agents/02_codex/codex_structured_output.py
python cookbook/06_coding_agents/02_codex/codex_structured_output.py --title
```

The default streams a movie pitch, then prints the genres from a parsed `Movie`. The second command overrides the schema for one turn and prints a documentary title from the returned dictionary. Check the final object before using its fields. Streamed commentary is provisional and an unparseable answer can remain text.

## Background runs and cancellation

Run the cancellation example from the repository root after the SDK setup above. Provider requests can incur charges.

```bash
python cookbook/06_coding_agents/02_codex/background_cancel.py --demo
```

This starts a background turn in a temporary directory. The script requests cancellation as soon as text arrives and reads the final status from SQLite. Look for `CANCELLED`. A fast answer can finish first and report `COMPLETED`. The demo removes the temporary database on exit. The SDK may retain its native history separately.

To drive the same operation over HTTP, run the server without `--demo`. Keep this unauthenticated example on loopback.

```bash
python cookbook/06_coding_agents/02_codex/background_cancel.py
```

From a second terminal, start a turn. Use the `run_id` from the HTTP 202 response in the following requests.

```bash
RUNS=http://127.0.0.1:7777/agents/codex-background/runs
curl -sS "$RUNS" -F 'message=Draft ten shipping policy test cases. Do not use tools.' \
    -F 'session_id=shipping-checks' -F 'background=true' -F 'stream=false'
```

```bash
RUN_ID="replace-with-the-run-id"
curl -sS -X POST "$RUNS/$RUN_ID/cancel?session_id=shipping-checks"
curl -sS "$RUNS/$RUN_ID?session_id=shipping-checks"
```

Poll the last URL again if the run is still active. Submit with `stream=true` for indexed server-sent events. Disconnecting leaves the run active. A non-streaming submission has no live event stream to resume. Across replicas, configure shared cancellation and event-stream backends.

Stop the server with Ctrl+C. Runs persist in `tmp/codex-background.db`. Codex uses a read-only workspace and denies approval requests.
