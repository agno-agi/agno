# Test log

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [01_team_metrics.py](01_team_metrics.py)

**PASS** · The two leader calls totaled 34 tokens, the delegated member used 17 and the session included all 51.

---

## 2026-12-24 · Time one member tool

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### 04_team_tool_metrics.py

**Status:** PASS (offline)

**Description:** Compare team, member and tool metrics for a single inventory lookup.

`python cookbook/03_teams/22_metrics/04_team_tool_metrics.py`

**Result:** The lookup returned 42. The team and member token counts and a tool duration printed separately.

# Validation run 2026-02-15T00:45:24

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### 01_team_metrics.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---

