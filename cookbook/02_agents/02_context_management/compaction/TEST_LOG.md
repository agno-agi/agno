# Compaction checks

## 28 December 2026 · Manual and async compaction

**PASS** Ran [compaction.py](compaction.py), [compaction_manual.py](compaction_manual.py) and [compaction_async.py](compaction_async.py) in both environments with scripted replies, in-memory SQLite and the character estimate. Confirmed a second attempt reported already_compacted and that the travel and workshop summaries reached the follow-up requests.

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Every script ran twice with fresh in-memory SQLite databases and simulated provider responses. Token counts and summary frequency can vary with another model or tokenizer. No live provider behavior was tested.

### compaction.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction.py` from the repository root.

**Result:** One explicit summary reached the follow-up request without a previous response ID. All eight chat messages remained in SQLite.

---

### compaction_manual.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_manual.py` from the repository root.

**Result:** The first attempt returned `compacted` and the next returned `already_compacted` without another model call.

---

### compaction_async.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_async.py` from the repository root.

**Result:** The asynchronous summary supplied the class size to the final request without a previous response ID.

---

### compaction_events.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_events.py` from the repository root.

**Result:** Two compaction start and completion pairs reported archived originals. All four release runs completed.

---

### compaction_searchable_archive.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_searchable_archive.py` from the repository root.

**Result:** Part 23 was absent from the supplied summary. The real archive tool returned lot 82137 to the model.

---

### compaction_thresholds.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_thresholds.py` from the repository root.

**Result:** Only the summary requests used gpt-5-mini. Four batches triggered two summaries.

---

### compaction_threshold_room.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_threshold_room.py` from the repository root.

**Result:** The smaller threshold triggered two summaries. The larger one triggered none with the same data and simulated replies.

---

### compaction_tail_budget.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_tail_budget.py` from the repository root.

**Result:** One summary replaced four messages in the prompt. SQLite still contained ten chat messages.

---

### compaction_token_counter.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_token_counter.py` from the repository root.

**Result:** Model counting and the separate local tokenizer option triggered real compaction. Both Tokenizers 0.23.1 and 1.0.0 read a local test vocabulary.

---

### compaction_async_token_counter.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_async_token_counter.py` from the repository root.

**Result:** The callback awaited four simulated counts, rounded each estimate up with a ten percent margin and triggered a summary.

---

### compaction_with_tools.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_with_tools.py` from the repository root.

**Result:** The saved session contained four requests and four results. The first request after compaction contained one complete pair with matching IDs.

---

### compaction_anthropic.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_anthropic.py` from the repository root.

**Result:** The request included a summary and the two latest batches. The first batch no longer appeared verbatim.

---

### compaction_anthropic_thinking.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/02_context_management/compaction/compaction_anthropic_thinking.py` from the repository root.

**Result:** The retained exchange kept its synthetic thinking signatures and matching tool IDs. Four original calls and four results remained available.

---
