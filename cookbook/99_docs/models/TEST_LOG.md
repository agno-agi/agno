# Model guide checks

## 25 December 2026 · Model and reasoning guides

Both environments used temporary state and simulated provider responses. Live model access and external data remain unverified.

### model_string.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/models/model_string.py`. Stream a short answer using a model string.

**Result:** The OpenAI client sent the Terra model ID to Responses and printed the streamed text.

---

### team_models.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/models/team_models.py`. Select the leader and member models by name.

**Result:** Terra delegated to GPT-5.4 mini and received the member response before producing the answer.

---

### response_cache.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/99_docs/models/response_cache.py`. Compare two requests, then repeat with `--stream`.

**Result:** Both the regular and streamed modes sent one provider request for two answers. Each removed its temporary cache on exit.

---

## 2026-12-24

Both development and demo environments ran these commands from isolated working directories. Imports used no credentials and left each directory empty. The installed clients serialized requests to an in-process HTTP fixture. No live provider requests or model availability checks.

### [claude_response_cache.py](claude_response_cache.py)

**PASS offline** · `python cookbook/99_docs/models/claude_response_cache.py`

Two identical agent runs produced the same text and one Anthropic request. A temporary cache entry appeared before the second call. Repeating the script started with an empty cache. HTTP 400 stopped the script before a second call. The directory was removed after success and failure.

### [mercury_output_modes.py](mercury_output_modes.py)

**PASS offline** · `python cookbook/99_docs/models/mercury_output_modes.py` with and without `--schema`

The OpenAI client addressed the Inception endpoint. The default request sent `json_object`. The flag sent `json_schema` with all four fields. Both modes printed the validated fixture on two runs and stopped on missing fields and HTTP 400. Native schema support depends on the endpoint.

### [gemini_postgres.py](gemini_postgres.py)

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/models/gemini_postgres.py` twice in both environments with Gemini SDK fixtures.

**Result:** The adapter sent a local JPEG fixture in place of the remote image. The web search tool returned a fixture to the next request. No live services.

---

### [gemini_pgvector.py](gemini_pgvector.py)

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/models/gemini_pgvector.py` twice in both environments with Gemini SDK fixtures.

**Result:** The script printed streamed text, saved inert bytes at a fresh path and rejected a text-only reply without creating a file. No live services.

---

### [gemini_image_search.py](gemini_image_search.py)

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/models/gemini_image_search.py` twice in both environments with Gemini SDK fixtures.

**Result:** A disposable PostgreSQL 18 database retained four separate two-turn sessions. Each follow-up included the earlier country. A missing database URL stopped execution before any request. No live services beyond the local database.

---

### [gemini_image_stream.py](gemini_image_stream.py)

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/99_docs/models/gemini_image_stream.py` twice in both environments with Gemini SDK fixtures.

**Result:** A disposable PostgreSQL 18 database with pgvector stored one row from a one-page PDF fixture. Reruns reused that row. Each prompt included the retrieved recipe. A missing database URL stopped execution before any request. No live services beyond the local database.

---
