# Test Log - 03_persistence

## 28 December 2026

The checks used local kernels with scripted model responses. The commands below make paid model calls and execute generated code.

### restore_variables.py

**Status:** PASS (offline)

**Description:** Saved two variables, stopped the kernel and resumed the same session with a scripted model. Also tried a second answer without a cell.

**Result:** The new kernel restored both variables, returned 31 and first pass, and reported the restore. The missing cell caused an explicit exit. Scheduling the snapshot immediately removed a pending timer warning seen in the first short run.

**Run command:** `.venvs/demo/bin/python cookbook/18_code_mode/03_persistence/restore_variables.py`

---

## 2026-12-24

### restore_variables.py

**Status:** PASS for offline construction.

**Description:** Used local stand-ins for `Agent.print_response` and `Agent.run`
to check both calls, the SQLite-backed snapshot namespace and cleanup.

**Result:** The example configured the `code-mode` namespace and issued both
requests. No model calls or snapshot restores ran. Live persistence remains
unverified.

---

## Historical runs

Tested 2026-08-21 against `gpt-5.5` (OpenAIResponses), ipykernel 7.3.0, jupyter_client 8.9.1, dill 0.4.1, with the worktree's Python (agno from this branch, `from agno.tools.code import CodeMode`).

Every run prints one ipykernel line on stderr, `[IPKernelApp] WARNING | Kernel is running over TCP without encryption...`. It comes from ipykernel 7 at kernel start, does not apply to the loopback-only kernel CodeMode runs, and is not something this branch changes.

### restore_variables.py

**Status:** PASS

**Description:** Variables survive a deliberate kernel kill. The example stores `readings` and `notes`, flushes a snapshot, kills the kernel, then asks again; it also prints the in-band `<code_mode_restored>` notice the model received.

**Result:** The second run answered sum 31 and note text "first pass" from the restored state, and printed `<code_mode_restored> Restored 2 variables: notes, readings. </code_mode_restored>` as the tool message the model was given. Exit 0, no traceback.

---
