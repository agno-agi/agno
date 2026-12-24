# Test Log - 03_persistence

## 2026-12-24

### developer_surface.py

**Status:** PASS for two local runs after the move.

**Description:** Ran `python cookbook/18_code_mode/03_persistence/developer_surface.py`
using the absolute script path from a temporary working directory with a
clean environment. IPython needed loopback sockets, which the first restricted
baseline attempt could not open. The original script passed with local sockets
enabled. Both runs of the moved script used the same arrangement.

**Result:** Both runs matched the original. The first cell returned 8, the
second printed and returned 3.875, and the host retrieved the original list.
The third cell returned a `ZeroDivisionError`. The following cell still
returned 3.875. Both processes exited successfully.

---

### basic.py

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

### basic.py

**Status:** PASS

**Description:** Variables survive a deliberate kernel kill. The example stores `readings` and `notes`, flushes a snapshot, kills the kernel, then asks again; it also prints the in-band `<code_mode_restored>` notice the model received.

**Result:** The second run answered sum 31 and note text "first pass" from the restored state, and printed `<code_mode_restored> Restored 2 variables: notes, readings. </code_mode_restored>` as the tool message the model was given. Exit 0, no traceback.

---

### developer_surface.py

**Status:** PASS

**Description:** The developer-facing surface: `run`, `variables`, `value`, `shutdown`, with no model.

**Result:** Ran clean three times with deterministic, correct output at all five print sites. Exit 0, no traceback.

---

