# TEST_LOG for cookbook/04_workflows/06_advanced_concepts/early_stopping

### early_stop_basic.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/early_stopping/early_stop_basic.py`. Compare 20 and 24 seats for 24 people.

**Result:** With and without `--group`, the shortage skipped badges and setup. With `--seats 24`, both steps ran. Verified in development and demo environments.

---

### early_stop_condition.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/early_stopping/early_stop_condition.py`. Test a missing host and two valid invitations.

**Result:** Only `--host Ada` and `--public` reached the invitation step. Verified in development and demo environments.

---

### early_stop_loop.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/early_stopping/early_stop_loop.py`. Read a three-row badge list.

**Result:** The empty name stopped row two. With `--complete`, all three names reached the badge step. Verified in development and demo environments.

---

### early_stop_parallel.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/early_stopping/early_stop_parallel.py`. Check a room and equipment in parallel.

**Result:** Both checks ran. Only `--projector` reached workshop preparation. Verified in development and demo environments.

---

### early_stop_report.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/04_workflows/06_advanced_concepts/early_stopping/early_stop_report.py`. Count requests across empty and populated reports.

**Result:** No API key or request was needed by default. With `--guests 24`, one intercepted model request contained the validated count. Verified in development and demo environments.

---

Generated: 2026-02-08 16:39:09

### early_stop_basic.py

**Status:** FAIL

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Timed out after 35s. ┃ • Endpoint breakdown: top routes by latency and errors ┃

---

### early_stop_condition.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ddgs.exceptions.DDGSException: No results found.

---

### early_stop_loop.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. Completed in 14.3s

---

### early_stop_parallel.py

**Status:** PASS

**Description:** Executed with `.venvs/demo/bin/python` (mode: normal, timeout: 35s).

**Result:** Executed successfully. ┃ responsible for AI-driven errors or harms. ┃

---
