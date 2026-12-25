# 28_compaction

Conversation compaction served on AgentOS, with the fold visible in the chat UI.

Compaction keeps a long session inside the model's context window: once the
conversation crosses a threshold, older turns are folded into a summary and the
recent ones are kept verbatim. The stored transcript is never rewritten, so the
session still holds every message - only what is sent to the model gets shorter.

Two events stream to the UI while a fold runs:

| Event | Carries |
|---|---|
| `CompactionStarted` | run and session ids |
| `CompactionCompleted` | `messages_compacted`, `tokens_before`, `tokens_after`, `archived` |

Agno OS renders these in the Behind the Scenes panel of a chat, so a long
conversation shows what happened to its context instead of silently losing turns.

Compaction also folds on demand, without waiting for the threshold:

```
POST /agents/{agent_id}/sessions/{session_id}/compact
```

For a session that exists, the route answers 200 with a `status`, because declining is a
normal outcome (a session that does not exist is a 404):
a summary costs a few hundred tokens whatever it replaces, so folding a smaller span
would leave the context bigger. Branch on `compacted`, and show `message` verbatim.

| status | meaning |
|---|---|
| `compacted` | the fold happened; `record` carries token counts when available |
| `not_worth_it` | with `enforce_min_fold_ratio=True`: the span is too small to pay for its summary |
| `nothing_to_fold` | the kept tail covers the whole conversation |
| `already_compacted` | a previous fold already covers everything foldable |
| `no_history` | the session exists but has no history this agent can compact yet |
| `not_enabled` | compaction is not configured on this agent |
| `summary_failed` | the summarizer returned nothing |
| `not_supported` | on-demand compaction is unavailable for this agent in AgentOS |

Host-run Codex compacts its saved thread and stores a compaction record, without token counts, which Codex does not report. A session without a resumable thread returns `no_history`. Compacting while a run or another compaction is in flight on the session returns HTTP 409, a run sent while it compacts is refused with HTTP 409, and a timeout returns HTTP 504. Claude Code and sandboxed Codex return `not_supported`.

## Files
- `compaction_os.py` - An AgentOS serving two agents:
  - **Research Agent** (`compaction-agent`) folds automatically at `compact_at_tokens`.
  - **Manual Compaction Agent** (`manual-compaction-agent`) has `compact_at_tokens=None`,
    so it folds only when the API asks.
- `rest_api_compaction.py` - Drive a fold over HTTP against the manual agent.

The automatic trigger checks a 25,000-token threshold. Both agents keep the
most recent turn intact. The first fold depends on how much context the
session accumulates. Use the manual agent to observe an on-demand fold
without racing the automatic one.

## Prerequisites

Set `OPENAI_API_KEY` and use the demo environment. Both agent runs and
summaries use paid model calls. Start a dedicated PostgreSQL instance on
port 5532 with `./cookbook/scripts/run_pgvector.sh` if needed.

## Run

```bash
.venvs/demo/bin/python cookbook/05_agent_os/28_compaction/compaction_os.py
```

Connect to `http://127.0.0.1:7777`. Ask the Research Agent several detailed
questions in one session and watch Behind the Scenes for a compaction.
For the manual path, use a second terminal.

```bash
.venvs/demo/bin/python cookbook/05_agent_os/28_compaction/rest_api_compaction.py
```

Compare the two requests. After a successful fold, repeating it immediately
should report `already_compacted`. Stop the server with Ctrl+C.
