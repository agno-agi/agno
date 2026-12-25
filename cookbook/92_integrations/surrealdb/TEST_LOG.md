# Verification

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
