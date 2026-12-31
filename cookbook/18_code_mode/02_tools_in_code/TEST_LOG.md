# Test Log - 02_tools_in_code

## 28 December 2026

The checks used local kernels with scripted model responses. The commands below make paid model calls and execute generated code.

### count_inventory.py

**Status:** PASS (offline)

**Description:** Used the inventory handle inside a kernel and awaited each stock lookup.

**Result:** The cell returned 197 units and identified the flange as the only missing part.

**Run command:** `.venvs/demo/bin/python cookbook/18_code_mode/02_tools_in_code/count_inventory.py`

---

### append_statistics.py

**Status:** PASS (offline)

**Description:** Used the filesystem handle in a kernel with a temporary SQLite database. Repeated the append.

**Result:** The two lines in the note each contained a mean of 16.14 and a population standard deviation of 7.40.

**Run command:** `.venvs/demo/bin/python cookbook/18_code_mode/02_tools_in_code/append_statistics.py`

---

## 2026-12-24

### count_inventory.py and append_statistics.py

**Status:** PASS for offline construction and inventory checks.

**Description:** Imported both scripts and ran their main blocks with
`Agent.print_response` replaced by a local recorder. Checked tool names and
called the inventory methods directly.

**Result:** The `inventory` and `filesystem` handles were configured. The
inventory contained 197 units and only the flange had zero stock. No files
were created on import. Live model calls and appending the note remain
unverified.

---

## Historical runs

Tested 2026-08-21 against `gpt-5.5` (OpenAIResponses), ipykernel 7.3.0, jupyter_client 8.9.1, dill 0.4.1, with the worktree's Python (agno from this branch, `from agno.tools.code import CodeMode`).

Every run prints one ipykernel line on stderr, `[IPKernelApp] WARNING | Kernel is running over TCP without encryption...`. It comes from ipykernel 7 at kernel start, does not apply to the loopback-only kernel CodeMode runs, and is not something this branch changes.

### count_inventory.py

**Status:** PASS

**Description:** `InventoryTools` is passed to `CodeMode(tools=[...])` and bound into the kernel as the awaitable handle `inventory`.

**Result:** The model called the toolkit with `await inventory.<method>(...)` inside a cell, composed the results in Python, and answered correctly for the generated inventory. Exit 0, no traceback.

---

### append_statistics.py

**Status:** PASS

**Description:** The agent filesystem is composed into CodeMode as the awaitable `filesystem` handle.

**Result:** The agent read the data file through the handle, computed mean 16.1429 and sample standard deviation 7.9881 in the kernel, and wrote the report back through the same handle. Exit 0, no traceback.

---
