# Agent example checks

## 28 December 2026 · Agent chapter review

**PASS** Checked all 193 scripts for imports in separate processes, cookbook patterns, guide coverage and formatting. The pinned documentation index and 249 focused tests passed. See the section logs for behavior checks with local databases, scripted replies and simulated services. Live providers and a fresh PostgreSQL run remain unverified.

## 28 December 2026 · First seven sections

**PASS** After moving the callable team roster to Teams, 193 scripts passed the pattern and guide checks. The tests for agent examples, knowledge imports, memory, learning and Quickstart passed (233 cases). See the section logs for offline behavior checks and limits.

## 27 December 2026 · Import and behavior checks

**Status:** PASS (offline)

**Description:** Imported the 194 scripts in separate processes with isolated home directories and outbound requests blocked. The first run found an eager Fal dependency. After deferring that import, all 194 passed.

**Result:** Eight additional checks covered fixed and per-user context, two history searches, a short output rejection, a missing Fal key, a cache hit and a retry after a temporary failure. The Fal check ended before any provider call.

## 27 December 2026

**Status:** PASS for the offline subset

**Description:** Checked all 194 scripts for the cookbook pattern, verified the pinned documentation index and followed the commands and links affected by the chapter move. The focused tooling, Quickstart, human review and fallback suites passed 447 tests.

**Result:** Ran 27 examples with temporary data and scripted provider responses. This included a child process exiting after a checkpoint and an HTTP continuation that preserved its original timeline. Two result store examples ran without a model. The PostgreSQL layout example was checked statically. Live model calls and external services were excluded.

- [First agent](00_quickstart/TEST_LOG.md) and [tools](03_tools/TEST_LOG.md)
- [Fallbacks](15_fallback_models/TEST_LOG.md) and [checkpointing](16_checkpointing/TEST_LOG.md)
- [Regeneration](17_regenerate/TEST_LOG.md), [time travel](18_time_travel/TEST_LOG.md) and [session forks](19_fork_session/TEST_LOG.md)
- [Result offloading](20_result_offloading/TEST_LOG.md)
