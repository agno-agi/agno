# CodingTools Test Log

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested.

[all_tools.py](all_tools.py), [basic_usage.py](basic_usage.py).

[all_tools.py](all_tools.py) found the temporary Python file and its datetime import using grep.

## 24 December 2026

Ran twice in each of the development and demo environments with network access blocked. Model replies were scripted. The local tools and event handlers ran directly.

### basic_usage.py

**Status:** PASS (offline)

**Description:** Give a coding agent read-only tools. Run `.venvs/demo/bin/python cookbook/91_tools/coding_tools/basic_usage.py` from the repository root.

**Result:** Only ls and read_file were registered. Tool calls listed the temporary project and returned the command. No tests or shell tool ran. An injected failure stopped the script.

---

### all_tools.py

**Status:** PASS (offline)

**Description:** Explore the full coding toolkit locally. Run `.venvs/demo/bin/python cookbook/91_tools/coding_tools/all_tools.py` from the repository root.

**Result:** All seven tools were registered. Direct find and grep calls returned calendar_view.py and its import. No model or run_shell call occurred. Both temporary projects were removed.

---

## Previous results

### basic_usage.py

**Status:** PASS

**Description:** Agent with 4 core tools (read_file, edit_file, write_file, run_shell) asked to list files and read README.md. Agent used run_shell to list directory and read_file to display the README with line numbers.

**Result:** Agent successfully used both tools, displayed directory listing and full README contents. Response completed in ~15s.

---

### all_tools.py

**Status:** PASS

**Description:** Agent with all 7 tools (core + grep, find, ls) asked to find Python files and grep for imports. Agent used find with `**/*.py` glob, then grep with `--include='*.py'` and a regex pattern for import statements.

**Result:** Agent found 500+ Python files (hit the limit cap), then grep returned 118,442 import matches. Full output saved to temp file due to truncation. Agent summarized results clearly. Response completed in ~27s.

---
