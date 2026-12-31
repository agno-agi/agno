# Fallback model checks

## 31 December 2026 · Offline checks

### sticky_fallback.py

**Status:** PASS

**Description:** Built the sticky fallback and intercepted both response calls.

**Result:** Both prompts ran with sticky selection enabled. The fallback unit tests passed. No provider received a request.

---

### sticky_fallback.py

**Status:** PASS

**Description:** Primary `OpenAIResponses` points at an unreachable server; `FallbackConfig(sticky=True, retry_primary_after=300)` with a Claude fallback. Run 1 fails on the primary, falls back to Claude and fires the callback. `get_sticky_fallback(agent.model)` then reports the Claude model. Run 2 goes straight to Claude: no primary connection error, no fallback warning, no callback.

**Result:** Both runs answered by the fallback; the primary was attempted only once.

---

## 28 December 2026 · Exercise backup selection

**PASS** Ran all four scripts with scripted provider replies in both interpreters. The primary answered normally, a 401 stopped the run, a 429 selected the smaller OpenAI model, context overflow selected Sonnet and a service error selected Haiku in error_specific_fallbacks.py. Checked the streamed callback and that the backup received the Room 8 result after a single lookup.

## 27 December 2026 · Local checks

Temporary data and scripted model responses. No live provider calls.

### basic_fallback.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/15_fallback_models/basic_fallback.py` from the repository root.

**Result:** The primary response returned without invoking a backup.

---

### error_specific_fallbacks.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/15_fallback_models/error_specific_fallbacks.py` from the repository root.

**Result:** The configured agent returned a successful primary response.

---

### fallback_callback.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/15_fallback_models/fallback_callback.py` from the repository root.

**Result:** The primary response streamed. The callback was not needed.

---

### mid_run_fallback.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/02_agents/15_fallback_models/mid_run_fallback.py` from the repository root.

**Result:** The primary received the Room 8 result from the local tool. Separate fallback unit tests covered provider failures.

---

Both environments ran these examples with simulated HTTP responses. Neither provider's live model behavior was tested.

### basic_fallback.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/15_fallback_models/basic_fallback.py`. Summarize a room change with a backup available.

**Result:** The primary answered normally. A simulated HTTP 503 sent the prompt to Claude. HTTP 401 stopped the run.

---

### error_specific_fallbacks.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/15_fallback_models/error_specific_fallbacks.py`. Choose a fallback for the provider error.

**Result:** HTTP 429 selected the smaller model and a second failure selected Sonnet. Context overflow selected Sonnet directly. HTTP 503 used Haiku and HTTP 401 stopped the run.

---

### mid_run_fallback.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/15_fallback_models/mid_run_fallback.py`. Use a read-only tool before answering.

**Result:** The room lookup ran once on both paths. When the next request failed with HTTP 503, the Claude request included the existing result. HTTP 401 stopped the run.

---

### fallback_callback.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/15_fallback_models/fallback_callback.py`. Notify the caller after streaming a fallback response.

**Result:** Only the successful backup stream printed the replacement model. A primary success triggered no callback.

---

### basic_fallback.py

**Status:** PASS (local, 2026-12-25)

**Description:** Summarize the meeting change on primary success and a rate limit.

**Result:** The primary success made no fallback call. A simulated 429 sent the original meeting details to the Anthropic adapter and printed its simulated reply. Verified with the development and demo interpreters with external connections blocked.

---
