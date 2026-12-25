# Test Log

## 25 December 2026 · Offline checks

Development and demo used temporary state with external connections blocked. Provider responses, where needed, were simulated.

### cookbook/91_tools/models/azure_openai_tools.py

**Status:** PASS

**Description:** See how AzureOpenAITools maps a deployment name to a model and constructs its URL.

**Result:** The illustrative URL contained the deployment, the printed model was dall-e-3 and only generate_image was registered.

---

### cookbook/91_tools/models/nebius_tools.py

**Status:** PASS

**Description:** Compare the registered tools with image generation enabled and disabled.

**Result:** All three model options printed their IDs. Disabling the tool left the list empty and the run never created an API client.

---

### cookbook/91_tools/models/gemini_image_generation.py

**Status:** PASS

**Description:** Show which Imagen model GeminiTools selects and which tools it registers.

**Result:** Only generate_image was registered. The default Imagen identifier printed. The Vertex AI setting stopped execution before client creation.

---

### cookbook/91_tools/models/aimlapi_tools.py

**Status:** PASS

**Description:** Give the agent one generation tool or transcribe a file selected by the caller.

**Result:** Image, speech and video modes each exposed a single function. Inert bytes reached distinct temporary files after one simulated chat request. Transcription sent only the selected placeholder file to the intercepted request. Missing input, missing credentials, ambiguous choices, skipped tools and empty results stopped the example. No real media was created, uploaded, downloaded or played.

---

## 25 December 2026 · Model toolkits

### [morph.py](morph.py)

**Status:** PASS offline in the development and demo environments.

**Description:** Intercepted OpenAI and Morph requests under a network guard.
Applied a scripted edit to a temporary function and inspected the diff.

**Result:** The tool accepted editing instructions and code only. No existing
file changed. The temporary folder closed after the run. Empty and unchanged
replies and a model rejection stopped the example. Returned code was never run.

### [gemini_video_generation.py](gemini_video_generation.py)

**Status:** PASS for configuration and failure handling only.

**Description:** Both interpreters used a simulated Vertex AI client with
an empty result or a service error. The guard blocked network access.

**Result:** Only the video tool appeared. The selected model, location,
project and prompt enhancement reached the fixture. Missing setup, an empty
result and service errors stopped the example. No media was generated,
downloaded or played. The hosted deployment was not verified.

## 24 December 2026

Ran both environments with scripted responses and placeholder bytes. Each path ran twice and handled a simulated failure. No live providers, media generation or playback.

### gemini_video_generation.py

**Status:** PASS (offline)

**Description:** Save a Vertex AI video with GeminiTools. Run `.venvs/demo/bin/python cookbook/91_tools/models/gemini_video_generation.py` from the repository root.

**Result:** The fixture observed one video tool, the configured model and one polling cycle. The returned bytes matched the output file. An empty result stopped the script.

---

### openai_tools.py

**Status:** PASS (offline)

**Description:** Choose one OpenAI media tool. Run `.venvs/demo/bin/python cookbook/91_tools/models/openai_tools.py --audio recording.wav` from the repository root.

**Result:** The transcription used the explicit fixture path and closed the file after success and failure. The image path saved the returned bytes once. Empty image results stopped the script.

---

## Latest Verification — 2026-09-21

**Environment:** `.venv/bin/python` (Python 3.13), editable `libs/agno` 3.0.10 on branch `feat/aimlapi-tools`

**Model:** `gpt-5.6-luna` via `AIMLAPI`

**Key:** `AIMLAPI_API_KEY` (live gateway, `https://api.aimlapi.com`)

---

### aimlapi_tools.py

**Status:** PASS

**Description:** One agent with `AIMLAPITools` (image + speech + transcription, `base_dir=tmp`), a second agent with only the video tool. Examples 1–3 run through `agent.run`, example 4 through `agenerate_video` directly.

**Result:**
- Example 1 — `generate_image` called once; `image/png`, format `png`, 1.9 MB written to `tmp/`.
- Example 2 — `generate_speech` called once; `audio/mpeg`, format `mp3`, 44 KB.
- Example 3 — `transcribe_audio` on the file from example 2 (path relative to `base_dir`); transcript `the quick brown fox jumps over the lazy dog`, exact.
- Path guard — asking for `../../.zshrc` answers `Failed to transcribe audio: ... is outside the allowed directory tmp`; nothing is uploaded.
- Example 4 — `agenerate_video` (`bytedance/seedance-2-5`, 480p, 4 s): `video/mp4`, format `mp4`, 2.0 MB after 179 s of polling.

Unit tests: `pytest libs/agno/tests/unit/tools/models/test_aimlapi.py` — 31 passed.

---

### Pending

**Status:** NOT RUN

**Description:** The other examples in this directory have not been executed yet in this workspace.

**Result:** Add individual run results after executing them.

---
