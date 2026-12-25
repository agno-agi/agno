# TEST_LOG

### with_retries.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/90_models/openai/chat/with_retries.py`. Check the model FAQ example in both environments with simulated responses.

**Result:** A simulated HTTP 429 triggered one retry. The second request kept the same input and printed the answer.

---

## 2026-12-24 — Native OpenAI guides

Offline checks used the development and demo environments. Each listed script imported without a key. Runs used temporary storage, real Agno and SDK request construction, and simulated provider transports. No live model, search, price or media service was called. File and media tests used inert placeholders. No media was generated or played.

Replay the corresponding commands from the repository root with `python cookbook/90_models/openai/chat/<script>`. Pass a WAV path to the audio input script. Live runs send data to OpenAI and may incur charges.

| Script | Status | Observation |
| --- | --- | --- |
| [audio_input_agent.py](audio_input_agent.py) | PASS | A stand-in path and inert bytes exercised the WAV input and streamed text reply. A missing file stopped before transport. |
| [audio_output_agent.py](audio_output_agent.py) | PASS | The second request referenced the earlier reply ID. Two in-memory buffers received inert bytes. Missing output raised an error. |
| [image_agent.py](image_agent.py) | PASS | The OpenAI Responses request contained the original public image URL. |
| [image_agent_with_memory.py](image_agent_with_memory.py) | PASS | Only the first Responses request carried the image URL. The follow-up referenced the first response ID. |

## Earlier checks

### reasoning_with_constraints.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `.venvs/demo/bin/python cookbook/90_models/openai/chat/reasoning_with_constraints.py` to find the one meeting slot that meets all three constraints. This replaces the earlier o3-mini example.

**Result:** The Responses request used gpt-6.1-terra with high effort in both environments. A simulated provider failure stopped the script. The old documentation link resolved to this file. No live request was made.

### basic.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Choose how to run a single prompt. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/basic.py`.

**Result:** The four flag combinations each made one SDK request, selected the intended streaming mode and printed the scripted answer. Ran in both environments with simulated HTTP and no network access.

---

### structured_output.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Turn a film idea into a typed movie pitch. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/structured_output.py`.

**Result:** The SDK sent a strict schema, a guided schema and JSON mode respectively. Each response parsed into a MoviePitch and printed both character names. Ran in both environments with simulated HTTP and no network access.

---

### tool_use.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Find museum hours using a search tool. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/tool_use.py`.

**Result:** A scripted tool request triggered one simulated DDGS search. Its URL reached the second model request. Ran in both environments with simulated HTTP and no network access.

---

### citations.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Read the source titles and URLs from OpenAI web search. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/citations.py`.

**Result:** A supplied citation printed its source name and URL. A separate request without annotations printed the fallback message. Ran in both environments with simulated HTTP and no network access.

---

### audio_output_agent.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Save a short story and its sequel separately. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/audio_output_agent.py`.

**Result:** Two offline runs each sent the first reply reference with the follow-up and routed the two placeholder responses to separate destinations. Both environments used simulated HTTP, conversion and file output. Missing or invalid data and a provider error stopped before writing. No audio was generated or played.

---

### audio_output_stream.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Inspect a transcript while a reply streams. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/audio_output_stream.py`.

**Result:** Two offline runs printed transcript fragments and metrics. The simulated converter received the two placeholder chunks in order and the script reported one destination. Both environments used simulated HTTP, conversion and file output. Missing or invalid data and a provider error stopped before writing. No audio was generated or played.

---

### agent_flex_tier.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Choose the service tier for one OpenAI Responses request. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/agent_flex_tier.py`.

**Result:** The SDK sent flex and default in separate requests. Both environments used the SDK with simulated HTTP responses. The provider error case stopped the script.

---

### custom_role_map.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Map developer instructions to a system message on a compatible Mistral endpoint. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/custom_role_map.py`.

**Result:** Only the Mistral credential reached the simulated endpoint. The request mapped developer to system. A missing key stopped locally. Both environments used the SDK with simulated HTTP responses. The provider error case stopped the script.

---

### db.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Reopen a local SQLite session and answer a follow-up from its saved history. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/db.py`.

**Result:** Two separate runs each restored two messages and sent the previous exchange with the follow-up. The temporary database was removed. Both environments used the SDK with simulated HTTP responses. The provider error case stopped the script.

---

### memory.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Compare what the agent remembers about a rider with its summary of the trip. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/memory.py`.

**Result:** With scripted memory and summary updates, both turns displayed the saved preference and the trip summary. Repeating the script started with a fresh store. Both environments used the SDK with simulated HTTP responses. The provider error case stopped the script.

---

### access_memories_in_memory_completed_event.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Read the memories and summary delivered by a streaming agent run. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/access_memories_in_memory_completed_event.py`.

**Result:** Two runs each streamed text and printed the scripted preference and summary from the actual completion events. Both environments used the SDK with simulated HTTP responses. The provider error case stopped the script.

---

### reasoning_o3_mini.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Use high reasoning effort to find a meeting slot that satisfies three constraints. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/reasoning_o3_mini.py`.

**Result:** The request used o3-mini with high reasoning effort. Live model availability and puzzle answers were not checked. Both environments used the SDK with simulated HTTP responses. The provider error case stopped the script.

---

### verbosity_control.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Choose how much detail an agent puts into a release note. Run from the repository root with `.venvs/demo/bin/python cookbook/90_models/openai/chat/verbosity_control.py`.

**Result:** Three runs sent high, low and medium verbosity in the Responses text settings. Both environments used the SDK with simulated HTTP responses. The provider error case stopped the script.

---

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

## 2026-12-24 · Offline request and output checks

The development and demo interpreters imported each module in an empty folder. Entry points ran with network access blocked and scripted provider responses. Real OpenAI SDK requests were intercepted at the HTTP transport. Media contents and output files were replaced with placeholders. No external services, actual media or playback were used. Provider availability, prices and live results remain unverified.

| Example | Status | Observed |
| --- | --- | --- |
| [retry.py](retry.py) | PASS (offline) | HTTP 400 and 404 each stopped at one request. |
| [text_to_speech_agent.py](text_to_speech_agent.py) | PASS (offline) | A scripted Gemini tool call passed placeholder MP3 data through the OpenAI SDK to an in-memory file. |
| [with_retries.py](with_retries.py) | PASS (offline) | Two 503s recovered on attempt three. Persistent 503s failed on attempt four after simulated waits of one, two and four seconds. |

## Audio adapter checks, 2026-12-25

The development and demo environments exercised the SDK with temporary placeholder data and intercepted requests. Chat Completions preserved audio inputs and output settings. A comparison request through Responses omitted audio input after a warning. There were no live provider requests, audio processing or playback.

| Command | Status | Result |
| --- | --- | --- |
| `python cookbook/90_models/openai/chat/audio_input_agent.py test.wav` | PASS offline | WAV bytes reached the request and the written summary streamed. Missing input and HTTP errors stopped the script. |
| `python cookbook/90_models/openai/chat/audio_input_local_file_upload.py test.mp3` | PASS offline | MP3 data from the selected path reached a text-only request. Missing and empty files stopped before submission. |
| `python cookbook/90_models/openai/chat/audio_input_and_output_multi_turn.py test.wav` | PASS offline | Follow-ups carried prior audio IDs. Three spoken replies went to separate paths. Failure on turn two left only turn one's result. |
| `python cookbook/90_models/openai/chat/audio_output_agent.py` | PASS offline | Story and sequel reused the first audio ID. Missing or malformed output stopped the run. |
| `python cookbook/90_models/openai/chat/audio_output_stream.py` | PASS offline | The transcript streamed and ordered bytes reached the simulated PCM wrapper once. Empty or malformed audio and HTTP errors produced no final file. |
