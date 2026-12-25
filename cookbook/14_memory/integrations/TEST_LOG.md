# Memory integration checks

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### memori_integration.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/14_memory/integrations/memori_integration.py` from the repository root.

**Result:** Cached Memori 3.3.6 registered the same OpenAI client used by Agno, created SQLite tables and supplied the first exchange to the second request. Both model replies, fact search and background augmentation were controlled. No live processing or cross-session recall was verified.

---

## 2026-12-24

Use `.venvs/demo/bin/python cookbook/14_memory/integrations/<file>` after reviewing the [setup and write behavior](README.md). The checks used the demo interpreter, synthetic inputs and local substitutes for service operations and agent output. No provider account, model request or live feedback was used. All six files imported without their optional clients starting.

| File | Offline status | Observed result |
| --- | --- | --- |
| `inspeximus_integration.py` | PASS with fixture | A temporary store supplied db-7, then db-3 after revert |
| `mem0_integration.py` | PASS with local transport | The installed SDK issued one add and one filtered read for page 1, size 10. The returned fact reached the agent |
| `membase_integration.py` | PASS with fixture | Two seed writes and a source-labeled result reached the expected paths |
| `memori_integration.py` | PASS with fixture | Constructed the OpenAI client, passed it to a stand-in registrar and submitted four prompts to a local handler |
| `mnemoverse_integration.py` | PASS with fixture | Blank and invalid selections sent nothing. Selecting 1,2,2 rated two notes once |
| `zep_integration.py` | PASS with fixture | Two sample messages were submitted in seed mode. The read path supplied the returned context and disabled the add tool |

The real inspeximus, Membase, Memori and Mnemoverse SDKs were unavailable in the demo environment. Memori's Responses API instrumentation needs confirmation with its installed SDK. The historical Dakera script matched its archived Git blob. Its old server contract is incompatible with the documented replacement.

## Earlier checks before the folder move

### check_cookbook_pattern.py

**Status:** PASS

**Description:** Ran `.venvs/demo/bin/python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/11_memory/integrations --recursive` to validate module docstrings, section banners, create/run section order, main gates, and emoji rules.

**Result:** Validation passed with zero violations. Runtime execution of individual cookbook scripts was not performed in this pass.

---

### mnemoverse_integration.py

**Status:** PASS

**Description:** Ran the cookbook live with Mnemoverse SDK 0.6.0 and OpenAI. Importing it with the real SDK made no service calls.

**Result:** The cookbook listed three recalled memories, sent feedback only for the selected entries, and sent no feedback for blank or invalid input.

---
