# Test log

## 28 December 2026 · Pass values across a team

**PASS** Replayed the agenda, school and college audience overrides, and completion rate with local data and scripted replies in both interpreters. No external model calls.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### dependencies_in_context.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/16_dependencies/dependencies_in_context.py` from the repository root.

**Result:** Both profile and agenda appeared in the leader instructions.

---

### dependencies_in_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/16_dependencies/dependencies_in_tools.py` from the repository root.

**Result:** The completion tool returned 75 percent using run dependencies.

---

### dependencies_to_members.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/16_dependencies/dependencies_to_members.py` from the repository root.

**Result:** The second coach request received engineering students in place of first graders.

---

## 2026-12-24 · Compare three ways to use dependencies

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### dependencies_in_context.py

**Status:** PASS (offline)

**Description:** Fill two placeholders in team instructions with a profile and an agenda.

`python cookbook/03_teams/16_dependencies/dependencies_in_context.py`

**Result:** Both the profile and agenda resolved in the leader instructions. The request used the planner.

### dependencies_to_members.py

**Status:** PASS (offline)

**Description:** Compare a team's default context with an override for a single request.

`python cookbook/03_teams/16_dependencies/dependencies_to_members.py`

**Result:** The leader and coach received the workshop and first graders on the first request. The second used engineering students with the same workshop and no old audience.

### dependencies_in_tools.py

**Status:** PASS (offline)

**Description:** Read sprint metrics inside a team tool and share only the result.

`python cookbook/03_teams/16_dependencies/dependencies_in_tools.py`

**Result:** The first user message contained no raw sprint counts. The tool returned 75%. Zero planned items produced the unavailable result.

# Validation run 2026-02-15T00:42:30

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### dependencies_in_tools.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### dependencies_to_members.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

### dependencies_in_context.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---
