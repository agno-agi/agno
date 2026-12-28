# Test Log - 00_quickstart

## 28 December 2026

The command below needs a local IPython kernel and no API key.

### run_cells.py

**Status:** PASS (offline)

**Description:** Executed the fixed cells with both interpreters in fresh local IPython kernels.

**Result:** The first cell returned 8. The host retrieved the readings and the mean remained 3.875 after a deliberate ZeroDivisionError.

**Run command:** `.venvs/demo/bin/python cookbook/18_code_mode/00_quickstart/run_cells.py`

---

## 2026-12-24

### run_cells.py

**Status:** PASS for two local runs after the move.

**Description:** Ran `python cookbook/18_code_mode/00_quickstart/run_cells.py`
using the absolute script path from a temporary working directory with a
clean environment. IPython needed loopback sockets, which the first restricted
baseline attempt could not open. The original script passed with local sockets
enabled. Both runs of the moved script used the same arrangement.

**Result:** Both runs matched the original. The first cell returned 8, the
second printed and returned 3.875, and the host retrieved the original list.
The third cell returned a `ZeroDivisionError`. The following cell still
returned 3.875. Both processes exited successfully.

---

## Historical runs

Tested 2026-08-21 against `gpt-5.5` (OpenAIResponses), ipykernel 7.3.0, jupyter_client 8.9.1, dill 0.4.1, with the worktree's Python (agno from this branch, `from agno.tools.code import CodeMode`).

Every run prints one ipykernel line on stderr, `[IPKernelApp] WARNING | Kernel is running over TCP without encryption...`. It comes from ipykernel 7 at kernel start, does not apply to the loopback-only kernel CodeMode runs, and is not something this branch changes.

### run_cells.py

**Status:** PASS

**Description:** The developer-facing surface: `run`, `variables`, `value`, `shutdown`, with no model.

**Result:** Ran clean three times with deterministic, correct output at all five print sites. Exit 0, no traceback.

---
