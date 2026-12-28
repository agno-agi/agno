# Test log

## 28 December 2026 · Account for each turn

**PASS** The two session totals were 33 and 66 with scripted usage. Both interpreters passed with in-memory SQLite, a missing URL and the PostgreSQL option using a SQLite substitute. Verified different session IDs and the configured table. Also checked leader, tool, stream, evaluation and nested member usage. No live providers or PostgreSQL.

## 27 December 2026 · Offline replay

**PASS** · All 6 scripts in this section passed offline checks.

The checks used temporary state and simulated responses where needed. Live services and model choices remain unverified.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### team_metrics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/22_metrics/team_metrics.py` from the repository root.

**Result:** The script printed leader, member and session usage after delegation.

---

### team_tool_metrics.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/03_teams/22_metrics/team_tool_metrics.py` from the repository root.

**Result:** The member tool returned 42 pencils and the script printed its duration. Token values are synthetic.

---

## 25 December 2026 · Offline team checks

Both development and demo interpreters imported each script with no credentials, output or working-directory changes. Network access was blocked. Model responses came from local HTTP fixtures. Live provider behavior and usage remain unverified.

| Script | Status | Observed result |
| --- | --- | --- |
| [team_streaming_metrics.py](team_streaming_metrics.py) | PASS (offline) | Two streamed fragments formed the answer. The final event reported 22 leader tokens and the matching model details. A rejected request raised. |
| [team_session_metrics.py](team_session_metrics.py) | PASS (offline) | Constructed the PostgreSQL adapter without connecting. SQLite stored two runs at 33 and 66 cumulative tokens. A rerun used a new session and the second request referenced the first answer. A missing URL stopped execution. |
| [team_eval_metrics.py](team_eval_metrics.py) | PASS (offline) | The binary judge received the team's answer. Its 11 tokens and 22 leader tokens produced a total of 33, excluding the member. |
| [loop_team_and_member_metrics.py](loop_team_and_member_metrics.py) | PASS (offline) | A leader, nested team and two agents accounted for 77 tokens in both modes. Seven Azure requests used the chosen deployment. Missing deployment configuration stopped before a request. |

## 25 December 2026 · Session and history checks

The development and demo environments both used isolated temporary directories and local imports without credentials. OpenAI responses were simulated with network access blocked. Token counts are fixture values.

### [team_metrics.py](team_metrics.py)

**PASS** · The two leader calls totaled 34 tokens, the delegated member used 17 and the session included all 51.

---

## 2026-12-24 · Time one member tool

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### team_tool_metrics.py

**Status:** PASS (offline)

**Description:** Compare team, member and tool metrics for a single inventory lookup.

`python cookbook/03_teams/22_metrics/team_tool_metrics.py`

**Result:** The lookup returned 42. The team and member token counts and a tool duration printed separately.

# Validation run 2026-02-15T00:45:24

## Pattern Check
**Status:** PASS
**Notes:** Passed.

## OpenAIChat references
- TEST_LOG.md

---

### team_metrics.py

**Status:** FAIL

**Description:** Cookbook execution attempt

**Result:** Timeout after 30s

---
