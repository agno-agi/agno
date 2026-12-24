# TEST_LOG

### citations.py

**Status:** PASS

**Description:** Runs `OpenAIChat(id="gpt-4o-search-preview")` with a web-search query and prints the response. Verifies that the model's `url_citation` annotations are surfaced on `response.citations.urls`.

**Result:** Content rendered with a populated Citations panel; `response.citations.urls` contains title/url pairs from the web search.

---

### agent_flex_tier.py

**Status:** PASS

**Description:** Moved off `o4-mini`, which OpenAI shut down on 2026-10-23 (404 `model_not_found`), to its listed replacement `gpt-5.6-terra`. Runs `OpenAIChat(id="gpt-5.6-terra", service_tier="flex")` against the live API.

**Result:** The flex tier request is accepted and the two-sentence story prints.

---

### citations.py

**Status:** PASS

**Description:** `gpt-4o-search-preview` was shut down on 2026-07-23. Moved to `gpt-5-search-api`, the search model Chat Completions still serves.

**Result:** Content rendered with a populated Citations panel (21 sources).

---

### generate_images.py

**Status:** PASS

**Description:** Switched from `DalleTools` to `OpenAITools` with only image generation enabled, and saves returned image bytes under `tmp/`. Two fixes that `main` also needed: `reasoning_effort="none"` on `OpenAIChat(id="gpt-5.6-luna")`, which otherwise returns 400 "Function tools with reasoning_effort are not supported ... in /v1/chat/completions", and `db=InMemoryDb()`, without which `get_last_run_output()` finds no stored run. Ran against the live OpenAI API.

**Result:** The agent called `generate_image` and the script saved the returned PNG under `tmp/`.

---

### 2026-12-24 · `retry.py` and `with_retries.py`

**PASS** for [offline retry checks](../../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `text_to_speech_agent.py` | PASS | Intercepted a file write with sample bytes. Empty responses raised an error. |

## 2026-12-24 · OpenAI audio, images and PDF retrieval

All five scripts imported without credentials, network access or file writes. Each ran twice with simulated OpenAI responses and surfaced an HTTP 400 failure. The checks used temporary files, placeholder bytes and a local in-memory substitute for PostgreSQL. No live model, media or database service was tested.

| Script | Status | Observed offline |
| --- | --- | --- |
| `audio_input_agent.py` | PASS | Sent WAV bytes for text output, streamed the answer and stopped on a provider error. |
| `audio_input_and_output_multi_turn.py` | PASS | Verified three turns with prior audio IDs and distinct outputs. Missing and malformed audio failed before a write. |
| `image_agent_file.py` | PASS | Both requests sent identical JPEG data and the same question. Missing files and incorrect extensions failed locally. |
| `generate_images.py` | PASS | Retrieved one image per run through in-memory history. Empty image data and a tool failure produced no output files. |
| `knowledge.py` | PASS | Retrieved passages from two separate PDFs and reused the first index on a repeat question. Missing configuration, an empty index and a blank PDF stopped the run. |

Focused unit tests for OpenAI media inputs, file inputs, tools and PgVector passed (142 tests).
