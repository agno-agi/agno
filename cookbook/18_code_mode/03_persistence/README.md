# Keep state across cells and restarts

Follow the [Code Mode setup and safety guidance](../README.md#before-you-run).
Run both commands from the repository root.

## Inspect a live kernel without a model

[developer_surface.py](developer_surface.py) uses fixed Python cells.
It needs no API key. It starts a local kernel and shuts it down in `finally`.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/03_persistence/developer_surface.py
```

`run` returns a cell's result and captured output. `variables` lists names
and types. `value` brings the readings back into the host process using
`dill`. Look for the mean of `3.875` again after the deliberate division
by zero. Try changing the readings and inspecting the new result.
Async callers can use `arun`, `avariables`, `avalue` and `ashutdown`.

## Restore variables in a fresh kernel

[basic.py](basic.py) needs SQLAlchemy, `openai` and `OPENAI_API_KEY`.
It makes paid model calls, runs generated code and persists sessions and
snapshots in `tmp/code_mode.db`. Reruns reuse the same session.

**Only use a trusted database.** Restoring a `dill` snapshot can run code.
Keep the `code-mode` namespace private and separate from all writable tools.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/03_persistence/basic.py
```

The first call creates `readings` and `notes`. The example flushes the
snapshot, shuts down the kernel and asks again in the same session. Look
for a sum of 31, the text `first pass` and the `<code_mode_restored>` notice.

CodeMode batches snapshot writes after successful cells. It serializes
variables independently, so an unpicklable object can be skipped and
reported. Size limits count base64-encoded bytes and respect the store's
file and namespace limits. CodeMode restores variables before binding live
toolkit handles, then reports what it restored and what it skipped.
