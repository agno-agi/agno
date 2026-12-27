# Agent example checks

## 27 December 2026

**Status:** PASS for the offline subset

**Description:** Checked all 194 scripts for the cookbook pattern, verified the pinned documentation index and followed the commands and links affected by the chapter move. The focused tooling, Quickstart, human review and fallback suites passed 447 tests.

**Result:** Ran 27 examples with temporary data and scripted provider responses. This included a child process exiting after a checkpoint and an HTTP continuation that preserved its original timeline. Two result store examples ran without a model. The PostgreSQL layout example was checked statically. Live model calls and external services were excluded.

- [First agent](00_quickstart/TEST_LOG.md) and [tools](03_tools/TEST_LOG.md)
- [Fallbacks](15_fallback_models/TEST_LOG.md) and [checkpointing](16_checkpointing/TEST_LOG.md)
- [Regeneration](17_regenerate/TEST_LOG.md), [time travel](18_time_travel/TEST_LOG.md) and [session forks](19_fork_session/TEST_LOG.md)
- [Result offloading](20_result_offloading/TEST_LOG.md)
