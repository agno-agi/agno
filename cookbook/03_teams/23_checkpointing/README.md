# Team Checkpointing & Crash Recovery

Direct parity with the agent surface — same verbs, same flags, same
auto-fork-on-COMPLETED semantics. With SQLite or PostgreSQL, `Team(checkpoint="tool-batch")` writes the
fresh foreground run before its first model call and after each team-level tool batch (a delegation to a member **is** a tool
batch), giving mid-run durability and crash recovery.

Members are out of scope of the team's checkpoint: from the team's perspective a
member is just a tool it delegated to (its output becomes a tool-role message in
the team's conversation). Fork / regenerate / time-travel operate on the team's
own state, not member state.

The three `/continue` capabilities live in sibling folders:

- [`../24_regenerate/`](../24_regenerate/) — redo the last response
- [`../25_time_travel/`](../25_time_travel/) — rewind (`continue_from`, `fork`)
- [`../26_fork_session/`](../26_fork_session/) — copy a whole session

## Examples

| Example | What it shows |
|---|---|
| [`01_crash_recovery.py`](./01_crash_recovery.py) | Cancel an in-flight team run to simulate a crash; the DB has the last checkpoint (status `RUNNING`) and `/continue` resumes it in place. |
| [`02_tool_error_persistence.py`](./02_tool_error_persistence.py) | A tool exception is caught and recorded; a model-call failure escapes the loop but the in-flight conversation is flushed onto the `ERROR` row, and `/continue` retries it. |
| [`03_checkpoint_endpoints.py`](./03_checkpoint_endpoints.py) | The two GET endpoints — `/checkpoints` (timeline) and `/checkpoints/{message_index}` (snapshot) — and feeding a returned index back into `/continue`. |

## Checkpoint policies (`Team(checkpoint=...)`)

- `"runs"` (default) — write only at terminal states. Same as agent default.
- `"tool-batch"` — write at the start and after each team-level tool batch. Enables crash recovery.
- `"tools"` — reserved for 3.0 (raises `NotImplementedError`).

## Foreground recovery across workers

Super Agent enables startup checkpoints on SQLite and PostgreSQL. On other
run stores, including Redis, it saves turns when they finish. Teams explicitly
configured with `checkpoint="tool-batch"` on those stores also save tool batches.

Foreground Agent and Team checkpoints on SQLite and PostgreSQL use a file lock
held for the lifetime of the worker. With
PostgreSQL the lock directory defaults to `~/.agno/checkpoint-owners`. Set
`AGNO_CHECKPOINT_OWNER_DIR` to a persistent directory on a volume shared by all
replicas to recover across hosts or container replacements. The filesystem must
support POSIX `flock` across those workers. Run them with the same UID and give
the directory mode `0700`. File-backed SQLite uses a directory alongside the database.

A database disconnect leaves a live worker's lock in place. If the lock file
is unavailable, or a checkpoint carries an older PostgreSQL advisory-lock
token, Super Agent leaves the run in place because it cannot verify worker exit.
A worker logs a warning when it finds a checkpoint whose lock file does not
exist on its host. Without `AGNO_CHECKPOINT_OWNER_DIR`, a replaced container
starts with a fresh home directory and cannot verify the runs of the one before it.

If a worker cannot hold a lock (no `flock`, or a directory that is not mode
`0700` and owned by the worker's user, as on many group-writable volumes), it
logs a warning. Its checkpoints are never taken over: they cannot be continued
or reported as interrupted, because no worker can verify that it exited.

## Running

```bash
.venvs/demo/bin/python cookbook/03_teams/23_checkpointing/01_crash_recovery.py
.venvs/demo/bin/python cookbook/03_teams/23_checkpointing/02_tool_error_persistence.py
.venvs/demo/bin/python cookbook/03_teams/23_checkpointing/03_checkpoint_endpoints.py
```
