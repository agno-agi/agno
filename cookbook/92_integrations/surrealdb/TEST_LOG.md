# Verification

## 28 December 2026 · Embedded memory examples

**PASS** Ran all five [examples](README.md) against real embedded SurrealDB 2.0.0 in development and demo Python. Development used a cached client on the test import path. All model responses were simulated, and network access was blocked.

- [Manual changes](standalone_memory_surreal.py) returned only Jane Mary Doe across fresh runs. A missing ID stopped the script before deletion.
- [Memory search](memory_search_surreal.py) returned hiking first and reading last. The optional weekend question selected hiking.
- [Memory creation](memory_creation.py) kept John’s note separate from Jane’s extracted chess preference. Checked server selection with a blocked connection. No Docker server was started.
- [Custom instructions](custom_memory_instructions.py) kept the two policies separate and routed the optional comparison to Claude.
- [Agent memory tools](db_tools_control.py) stored and recalled hiking and photography, then replaced photography with rock climbing.

## 2026-12-25 · Embedded memory checks

Both development and demo environments imported the scripts without credentials. Runs used an embedded SurrealDB 2.0.0 client in place of the server and simulated model decisions. Development loaded the client from a local wheel cache. No external database or live model was contacted.

### db_tools_control.py

**Status:** PASS (offline)

**Description:** Supply three sample turns and simulate the model decisions.

**Result:** The agent enabled memory creation and updates for the same user. The fixture stored photography, read it back and replaced it with rock climbing. Tool choice by a live model remains unverified.

---

### memory_creation.py

**Status:** PASS (offline)

**Description:** Store John’s note and extract Jane’s preference from a chat history.

**Result:** An intercepted response invoked the add-memory tool for Jane. Her chess preference and John’s original note were retrieved under separate users.

---

### memory_search_surreal.py

**Status:** PASS (offline)

**Description:** Compare first, last and query-based retrieval.

**Result:** With distinct timestamps, the first memory was hiking and the last was reading. Simulated selection returned hiking for the weekend question. Entries saved in the same second can tie. No order is assumed for a tie.

---

### standalone_memory_surreal.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/92_integrations/surrealdb/standalone_memory_surreal.py`. Use the embedded SurrealDB 2.0.0 client to add two memories, delete one and replace the other.

**Result:** Each environment passed four fresh runs with and without Python optimization. Every final read returned only Jane Mary Doe. Two missing-ID fixtures per interpreter stopped before deletion. No external database or model ran.

---

## 2026-12-24 provider configuration

**Status:** PASS for offline checks.

**Description:** Exercised local configuration with test values and network access blocked.

**Result:** Constructed both memory managers in `custom_memory_instructions.py` with
in-memory storage. The second selected the Claude adapter and
`claude-sonnet-4-6`. Extraction calls were intercepted. No service or live
model availability was tested.

## 2026-12-24

**Status:** PASS for offline checks.

**Description:** Checked imports and entry points with networking disabled
in a temporary directory. The static check ran from the repository root.

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations --recursive
```

**Result:** Imported all five scripts without connecting to a server. Exercised the
entry points with an in-memory database replacing SurrealDB and model-backed
operations replaced. The standalone example added, deleted and replaced
sample records, and printed Jane Mary Doe. No live database connection or
model response was tested.

## Earlier checks

Paths below reflect the new folder names.

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/92_integrations/surrealdb --recursive` to validate module docstrings, section banners, create/run section order, main gates, and emoji rules.

**Result:** Validation passed with zero violations. Runtime execution of individual cookbook scripts was not performed in this pass.

---
