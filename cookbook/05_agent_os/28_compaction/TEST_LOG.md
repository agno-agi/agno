# Test Log -- 28_compaction

## 2026-12-25 · REST compaction

Both development and demo environments imported the script without credentials and ran it with temporary state and network access blocked.

### rest_api_compaction.py

**Status:** PASS (offline)

**Description:** Drive the REST example against intercepted HTTP responses.

**Result:** All six turns shared a session. The missing session returned 404. The script displayed the simulated token savings and counted 12 messages before and after. A repeat request reported an existing fold. A separate decline ended without a repeat request.

---

## Offline checks, 2026-12-25

Development and demo Python both passed. Imports were silent with optional SDKs hidden. Direct launches reached loopback app factories with Uvicorn intercepted. All checks ran in temporary directories with networking blocked. No live services or model calls.

### compaction_os.py

**Status:** PASS

**Description:** Streamed four turns per agent with SQLite, scripted models and deterministic token estimates.

**Result:** Only the automatic agent emitted both compaction events. Manual requests returned compacted then already_compacted. Both stored sessions retained four runs.

---

## Earlier checks

> Note: entries below predate the removal of `compact_at_runs` / `compact_at_messages`.
> Compaction now triggers on `compact_at_tokens` only, or on an explicit `agent.compact()`.
> The configurations quoted here no longer construct; the observations still stand.


**Tested:** 2026-09-03
**Environment:** .venvs/demo/bin/python

---

### compaction_os.py

**Status:** PASS

**Description:** Builds an AgentOS serving one agent with
`Compaction(compact_at_runs=4, uncompacted_runs=2)` and a cheaper summarization
model. Verified the FastAPI app constructs and the agent resolves its Compaction
config with the expected thresholds.

**Result:** App built successfully; compaction resolved with runs=4, keep=2.

---
