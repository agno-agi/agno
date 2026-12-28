# Restore variables in a fresh kernel

Follow the [Code Mode setup and safety guidance](../README.md#before-you-run).
Run this command from the repository root.

[restore_variables.py](restore_variables.py) needs SQLAlchemy, `openai` and `OPENAI_API_KEY`.
It makes paid model calls, runs generated code and persists sessions and
snapshots in `tmp/code_mode.db`. Reruns reuse the same session.

**Only use a trusted database.** Restoring a `dill` snapshot can run code.
Keep the `code-mode` namespace private and separate from all writable tools.

```bash
.venvs/demo/bin/python cookbook/18_code_mode/03_persistence/restore_variables.py
```

The first call creates `readings` and `notes`. The example flushes the
snapshot, shuts down the kernel and asks again in the same session. Look
for a sum of 31, the text `first pass` and the `<code_mode_restored>` notice.
If the agent skips a cell, the script can exit without a restore notice.
Check the tool output for skipped variables. Try changing the value of
`notes` in the first prompt and run both turns again.

By default, CodeMode batches writes after successful cells. Here,
`snapshot_debounce=0.0` schedules a snapshot immediately. It serializes
variables independently, so an unpicklable object can be skipped and
reported. Size limits count base64-encoded bytes and respect the store's
file and namespace limits. CodeMode restores variables before binding live
toolkit handles, then reports what it restored and what it skipped.
