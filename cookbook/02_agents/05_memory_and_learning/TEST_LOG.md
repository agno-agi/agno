# Test Log -- 05_memory_and_learning

## 28 December 2026 · Cross-session recall

**PASS** Both interpreters ran [memory_manager.py](memory_manager.py) and [learning_machine.py](learning_machine.py) with local SQLite and scripted model responses. Each second session received the saved preference or preferred name without using the earlier response ID. Skipped writes stopped both scripts. A profile containing only Alexandra now stops before the badge question. The partial profile has a regression test.

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### learning_machine.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/05_memory_and_learning/learning_machine.py` from the repository root.

**Result:** The profile tool saved Alex. A second session received the saved name without a previous response ID. Both runs started with fresh SQLite storage.

---

## 25 December 2026 · Agent guide checks

The development and demo interpreters imported the listed scripts without credentials, stdout or working-directory changes. Tests ran in temporary directories with network access blocked and simulated provider replies. Live model behavior and external data remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [memory_manager.py](memory_manager.py) | PASS (offline) | The memory tool and manager inserted a preference in temporary SQLite. A different session received the saved preference without the previous conversation. A skipped memory write raised an error. |

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### learning_machine.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates learning machine. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### memory_manager.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates memory manager. Ran successfully and produced expected output.
**Result:** Completed successfully in 9s.

---
