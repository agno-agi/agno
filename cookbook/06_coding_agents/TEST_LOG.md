# Coding agents test log

## 28 December 2026 · Testing guide

**PASS** The [testing guide](TESTING.md) now lives alongside the coding examples. Its eight starting example pattern checks and the updated relative links passed. Live CLI and HTTP checks were not repeated.

## 28 December 2026 · Offline checks

**Status:** PASS (offline)

**Description:** Checked all 90 Python files, the local guide links, the relocated shipping project and the pinned documentation index. See the individual section logs for details.

**Result:** All 90 scripts imported in isolation. Checked 86 further with local runs, simulated responses, app configuration or command help. Four Docker scripts had import checks only. The focused pytest run passed 384 cases and skipped 13 live SDK cases. No provider CLI, external database, Docker daemon or cloud account was used.

---

## Offline verification, 2026-12-24

The checks used temporary state and blocked network access. No live models, containers, cloud services or external databases ran.

### Standalone examples

**Status:** PASS (offline)

**Description:** Checked the execution guards and imported 71 coding scripts outside their main blocks with provider credentials removed. The optional boto3 module was stubbed.

**Result:** All 89 coding examples passed the pattern check. The shipping policy is an input fixture. The local batch selected only the checkpoint example and skipped the other 89 files.

---

### 06_sandbox/docker/checkpoint_files.py

**Status:** PASS (offline)

**Description:** Ran the local archive and restore example using the cookbook runner.

**Result:** The replacement workspace recovered the conversation, transcript and ignored file. The credential placeholder stayed out of the archive.

---

### Provider and workflow examples

**Status:** PASS (offline)

**Description:** Verified the session, tool, structured output, retry, workspace and routing lessons with local substitutes.

**Result:** See the provider, team, workflow and sandbox logs for the checks performed. The server checks intercepted startup. Live behavior remains unverified.

---
