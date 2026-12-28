# Test Log -- 08_hooks

## 28 December 2026 · Hook sequence and failure paths

**PASS** All nine scripts ran in both Python environments with scripted provider responses. Checked the rewritten question, a rejected empty rewrite, a formatted checklist, fallback to the original plan, draft review, budget checks and topic deduplication. Verified the weather result, argument names, lookup timer and one notification preview. [background_hook.py](background_hook.py) returned a run ID matching the background log in an in-process AgentOS request. No live model or public server was used.

## 25 December 2026 · Local execution

Development and demo interpreters ran these examples in isolated directories. Model and external service responses were simulated. No live provider behavior was tested.

### message_history_hooks.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/08_hooks/message_history_hooks.py` from the repository root.

**Result:** Both hooks saw the same system, user and assistant roles. The post-hook also saw the result that reached the next model request.

---

### stream_hook.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/08_hooks/stream_hook.py` from the repository root.

**Result:** The async post-hook printed the complete summary once. A direct call without recipient metadata printed nothing.

---

### tool_hooks.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/08_hooks/tool_hooks.py` from the repository root.

**Result:** The argument log preceded the timing line. The next model request received the capacity of Maple.

---

## Offline checks on 24 December 2026

The development and demo interpreters ran each example with simulated OpenAI responses in a temporary directory. Imports made no requests. Ruff, mypy and the cookbook pattern check passed. No live API calls were made.

### post_hook_output.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Check a reply locally and optionally ask for a review. Entry point `python cookbook/02_agents/08_hooks/post_hook_output.py`.

**Result:** Eleven cases covered accepted drafts, both length limits, failed generation and failed, malformed or negative reviews. Rejected text stayed out of the printed reply.

---

### input_transformation_pre_hook.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Rewrite meeting notes before planning. Entry point `python cookbook/02_agents/08_hooks/input_transformation_pre_hook.py`.

**Result:** Four cases verified the rewritten question reached the planner, blank or failed edits stopped before planning, and a failed planner produced no answer.

---

### output_transformation_post_hook.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Format a dated workshop handout. Entry point `python cookbook/02_agents/08_hooks/output_transformation_post_hook.py`.

**Result:** Five cases verified local formatting, a structured checklist, fallback after malformed or failed formatting and no handout after failed generation.

---

## 2026-12-24 · Review a budget question before answering

Each command below identifies an entry point replayed twice in both the development and demo environments. The offline checks used temporary state and local model responses. Imports made no requests or `tmp/` directory. Ruff, scoped mypy and the pattern check passed. Live responses, timing and provider access remain unverified.

### pre_hook_input.py

**Status:** PASS (offline)

**Description:** Check a budget question with a second agent before answering it.

`python cookbook/02_agents/08_hooks/pre_hook_input.py`

**Result:** Four assessments produced one planning request and three rejected inputs. The hook also rejected an exception, a malformed result and an unsuccessful status.

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### post_hook_output.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates post hook output. Ran successfully and produced expected output.
**Result:** Completed successfully in 22s.

---

### pre_hook_input.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates pre hook input. Ran successfully and produced expected output.
**Result:** Completed successfully in 65s.

---

### session_state_hooks.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates session state hooks. Ran successfully and produced expected output.
**Result:** Completed successfully in 43s.

---

### stream_hook.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates stream hook. Ran successfully and produced expected output.
**Result:** Completed successfully in 19s.

---

### tool_hooks.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates tool hooks. Ran successfully and produced expected output.
**Result:** Completed successfully in 6s.

---

### session_state_hooks.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/02_agents/08_hooks/session_state_hooks.py` twice in development and demo with simulated model responses.

**Result:** Each question triggered one analysis and one answer. The second topic list contained both turns and no repeated topic. A fresh run started empty. No database file or live calls.

---

### background_hook.py

**Status:** PASS (local, 2026-12-25)

**Description:** Exercise the server factory, reply check and background hook.

**Result:** Checked the loopback launch options without binding a port. An in-process AgentOS form request returned the simulated reply and logged the same run ID. The check rejected null, empty and whitespace replies. Verified with the development and demo interpreters with external connections blocked.

---
