# Fallback model checks

Both environments ran these examples with simulated HTTP responses. Neither provider's live model behavior was tested.

### 01_basic_fallback.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/17_fallback_models/01_basic_fallback.py`. Summarize a room change with a backup available.

**Result:** The primary answered normally. A simulated HTTP 503 sent the prompt to Claude. HTTP 401 stopped the run.

---

### 02_error_specific_fallbacks.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/17_fallback_models/02_error_specific_fallbacks.py`. Choose a fallback for the provider error.

**Result:** HTTP 429 selected the smaller model and a second failure selected Sonnet. Context overflow selected Sonnet directly. HTTP 503 used Haiku and HTTP 401 stopped the run.

---

### 03_mid_run_fallback.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/17_fallback_models/03_mid_run_fallback.py`. Use a read-only tool before answering.

**Result:** The room lookup ran once on both paths. When the next request failed with HTTP 503, the Claude request included the existing result. HTTP 401 stopped the run.

---

### 04_fallback_callback.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/02_agents/17_fallback_models/04_fallback_callback.py`. Notify the caller after streaming a fallback response.

**Result:** Only the successful backup stream printed the replacement model. A primary success triggered no callback.

---

### 01_basic_fallback.py

**Status:** PASS (local, 2026-12-25)

**Description:** Summarize the meeting change on primary success and a rate limit.

**Result:** The primary success made no fallback call. A simulated 429 sent the original meeting details to the Anthropic adapter and printed its simulated reply. Verified with the development and demo interpreters with external connections blocked.

---
