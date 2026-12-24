# Test Log -- 15_dependencies

## 2026-12-24 · Add context to a single request

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### dependencies_on_run.py

**Status:** PASS (offline)

**Description:** Pass a reader profile and a time budget to one agent run.

`python cookbook/02_agents/15_dependencies/dependencies_on_run.py`

**Result:** The model input included the reader’s interest in puzzles and the 15-minute time budget.

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### dependencies_in_context.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates dependencies in context. Ran successfully and produced expected output.
**Result:** Completed successfully in 19s.

---

### dependencies_in_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates dependencies in tools. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### dynamic_tools.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates dynamic tools. Ran successfully and produced expected output.
**Result:** Completed successfully in 3s.

---
