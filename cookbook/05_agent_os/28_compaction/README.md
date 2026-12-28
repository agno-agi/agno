# Compact a conversation

Keep recent turns in context and summarize older ones. Compare the stored
messages before and after compaction to see what the agent keeps.

## Run the example

Activate a virtual environment at the repository root. Set `OPENAI_API_KEY`
in the server terminal. The client sends six research questions and requests
a summary. Model calls can incur charges.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai httpx
python cookbook/05_agent_os/28_compaction/compaction_os.py
```

The server listens on loopback and stores conversations in `tmp/compaction.db`.
To use PostgreSQL, install the `postgres` extra and set `COMPACTION_DB_URL`
to a dedicated PostgreSQL connection URL before starting the server.

In another terminal, run the client against the manual agent.

```bash
python cookbook/05_agent_os/28_compaction/rest_api_compaction.py
```

The first request returns 404 because no message has created the session yet.
After a successful summary, expect the same stored messages and a second
result of `already_compacted`. If the server declines, read the status and
message. A failed turn stops the client before it sends more questions.

To see automatic compaction, connect to `http://127.0.0.1:7777` and ask the
Research Agent several detailed questions in one session. Stop the server
with Ctrl+C. Each client invocation starts a new session.

## Events and status codes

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
