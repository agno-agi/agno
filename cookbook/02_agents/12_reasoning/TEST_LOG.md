# Test Log -- 12_reasoning

## 28 December 2026 · Native and separate reasoning requests

**PASS** In both interpreters, [basic_reasoning.py](basic_reasoning.py) sent medium effort on a single request. [reasoning_with_model.py](reasoning_with_model.py) sent high effort to the preliminary model and passed its result to the final one. Replies were simulated. Live reasoning quality was not tested.

## 24 December 2026

Ran twice in each of the development and demo environments with network access blocked. Model replies were scripted. The local tools and event handlers ran directly.

### basic_reasoning.py

**Status:** PASS (offline)

**Description:** Set native reasoning effort. Run `.venvs/demo/bin/python cookbook/02_agents/12_reasoning/basic_reasoning.py` from the repository root.

**Result:** The single request used medium effort. The scripted answer printed both prices and a simulated provider error stopped the run.

---

### reasoning_with_model.py

**Status:** PASS (offline)

**Description:** Choose a separate reasoning model. Run `.venvs/demo/bin/python cookbook/02_agents/12_reasoning/reasoning_with_model.py` from the repository root.

**Result:** The first request used high effort. The second received the scripted first response and printed the answer.

---

## Previous results

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### basic_reasoning.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates basic reasoning. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### reasoning_with_model.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates reasoning with model. Ran successfully and produced expected output.
**Result:** Completed successfully in 18s.

---

### basic_reasoning.py

**Status:** PASS

**Description:** Moved the reasoning model off `o3-mini`, which OpenAI shut down on 2026-10-23 (404), to its listed replacement `gpt-5.6-sol`.

**Result:** Reasoning steps print before the answer. Real OpenAI calls, no mocks.

---

### reasoning_with_model.py

**Status:** PASS

**Description:** Moved the reasoning model off `o3-mini`, which OpenAI shut down on 2026-10-23 (404), to its listed replacement `gpt-5.6-sol`.

**Result:** Reasoning steps print before the answer. Real OpenAI calls, no mocks.

---
