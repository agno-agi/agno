# TEST_LOG

### image_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Identify a landmark from a public image URL. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/image_agent.py`.

**Result:** The request passed the public image URL through unchanged. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

### image_agent_bytes.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Write alt text for a local JPEG using its bytes. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/image_agent_bytes.py photo.jpg`.

**Result:** The request carried the supplied bytes as image/jpeg without the local filename. Empty and missing files stopped locally. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

### image_agent_with_memory.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Use conversation history to revise a caption without attaching the photo again. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/image_agent_with_memory.py`.

**Result:** The second request referred back to the first response and asked for an eight-word caption. A failed first response stopped the follow-up. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

### pdf_input_bytes.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Summarize a PDF by passing its bytes and original filename. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/pdf_input_bytes.py report.pdf`.

**Result:** The request preserved the filename, supplied bytes and application/pdf type. Empty and missing files stopped locally. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

### pdf_input_local.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Ask for a reading guide by passing a local PDF path. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/pdf_input_local.py report.pdf`.

**Result:** The local path became inline application/pdf content with the original filename. Empty and missing files stopped locally. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

### pdf_input_file_upload.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Ask about a PDF already uploaded to OpenAI using its file ID. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/pdf_input_file_upload.py file-REPLACE_ME`.

**Result:** The input contained just the existing file reference. Missing and malformed IDs stopped locally. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

### pdf_input_url.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Choose a recipe by passing a public PDF URL to OpenAI. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/pdf_input_url.py`.

**Result:** The request passed the public PDF URL to the provider without a local download. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

### audio_input_local_file_upload.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Summarize a local MP3 recording by passing its file path. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/audio_input_local_file_upload.py recording.mp3`.

**Result:** The request encoded the supplied bytes as MP3 and printed the scripted transcript. Empty and missing files stopped locally. Both environments used the real SDK with simulated HTTP success and failure. No media or network access.

---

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
