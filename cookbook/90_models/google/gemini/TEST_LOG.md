# TEST_LOG

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `agent_with_thinking_budget.py` | PASS | Captured one prompt with the configured model. |
| `grounding.py` | PASS | Built a Gemini request with Google Search enabled. |
| `url_context_with_search.py` | PASS | Captured one prompt with the configured model. |
| `vertex_ai_search.py` | PASS | Checked that the request referred to a sample data store. |
| `vertexai.py` | PASS | Captured one prompt with the configured model. |
| `vertexai_with_credentials.py` | PASS | Used a substitute service account and checked Vertex AI selection. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `gemini_2_to_3.py` | PASS | The second agent received the first agent’s response via the shared SQLite session. |
| `gemini_3_pro.py` | PASS | The async follow-up included the streamed first turn. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `storage_and_memory.py` | PASS | The search tool retrieved the recipe from LanceDB. The next turn included the earlier answer. |

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `audio_input_bytes_content.py` | PASS | Checked audio bytes in the agent input. |
| `audio_input_file_upload.py` | PASS | Checked upload, activation, processing failure, timeout and cleanup. |
| `audio_input_local_file_upload.py` | PASS | Verified that Gemini sent the local MP3 inline as audio/mpeg. |
| `csv_input.py` | PASS | Built the request from the sample travel expense CSV. |
| `external_url_input.py` | PASS | Checked image URL in the agent input. |
| `file_search_advanced.py` | PASS | Tested filtered and unfiltered queries and cleanup after partial store creation. |
| `file_search_basic.py` | PASS | Simulated indexing, query and store cleanup, including failed requests. |
| `file_search_image_upload.py` | PASS | Simulated indexing, query and store cleanup, including failed requests. |
| `gcs_file_input.py` | PASS | Built a Gemini file part for the sample GCS URI. |
| `image_editing.py` | PASS | Intercepted a file write with sample bytes. Empty responses raised an error. |
| `image_input.py` | PASS | Checked image path in the agent input. |
| `image_input_file_upload.py` | PASS | Checked upload, activation, processing failure, timeout and cleanup. |
| `pdf_input_file_upload.py` | PASS | Checked upload, activation, processing failure, timeout and cleanup. Verified follow-up history. |
| `pdf_input_local.py` | PASS | Checked PDF path in the agent input. The follow-up included the first answer. |
| `pdf_input_url.py` | PASS | Checked PDF URL in the agent input. The follow-up included the first answer. |
| `s3_url_file_input.py` | PASS | Verified S3 signing parameters with a stand-in and passed the sample URL to Gemini. |
| `video_input_bytes_content.py` | PASS | Checked video bytes in the agent input. |
| `video_input_file_upload.py` | PASS | Checked upload, activation, processing failure, timeout and cleanup. |
| `video_input_local_file_upload.py` | PASS | Verified that Gemini sent the local MP4 inline as video/mp4. |
| `video_input_youtube.py` | PASS | Checked video URL in the agent input. |

### 2026-12-24 · `file_upload_with_cache.py`

**PASS** for [offline execution checks](../../TEST_LOG.md#2026-12-24--import-safety-and-reruns). No requests on import. Both questions used the same simulated cache. The request used the Knowledge index section, and the example printed cache metrics. Tested upload failure, processing failure and timeout, cache creation and deletion failures, a request exception and an error result. A failed first request prevented the second. File cleanup ran even when cache deletion failed. Live requests remain unverified.

## 2026-12-24 · Import and provider checks

[Offline checks](../../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `gemini_3_pro_thinking_level.py` | PASS | The async stream used a low thinking level. |
| `image_generation.py` | PASS | Checked image and text modalities, intercepted the output write and rejected an empty image result. |
| `parallel_grounding.py` | PASS | Vertex AI request configuration included the Parallel search tool. |
| `text_to_speech.py` | PASS | Checked audio modality and Kore voice. Intercepted conversion and output and rejected an empty response. |

## 2026-12-24 · Gemini image tools

**Offline** · Ran both [image tool examples](README.md#use-gemini-as-an-image-tool) twice with simulated OpenAI and Google responses. Imports made no requests. HTTP 400s, skipped tools, provider errors and missing image data each stopped the script without creating a file. Only placeholder bytes were used. No real generation, regional availability or credentials were tested.

| Script | Status | Observed offline |
| --- | --- | --- |
| `imagen_tool.py` | PASS | The Gemini API client received the test key. PNG bytes reached separate files through the tool result. |
| `imagen_tool_advanced.py` | PASS | Vertex AI received the configured project and location. JPEG bytes reached separate files through the tool result. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [audio_input_bytes_content.py](audio_input_bytes_content.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [audio_input_file_upload.py](audio_input_file_upload.py) | PASS (offline) | The uploaded ID was used and removed on success and model error. A simulated failed state stopped the run before inference and triggered cleanup. |
| [audio_input_local_file_upload.py](audio_input_local_file_upload.py) | PASS (offline) | The request referenced the correct bundled file. |
| [file_search_image_upload.py](file_search_image_upload.py) | PASS (offline) | A simulated temporary store was removed on success, failed indexing and model error. |
| [image_input.py](image_input.py) | PASS (offline) | The request referenced the correct bundled file. |
| [image_input_file_upload.py](image_input_file_upload.py) | PASS (offline) | The uploaded ID was used and removed on success and model error. A simulated failed state stopped the run before inference and triggered cleanup. |
| [pdf_input_file_upload.py](pdf_input_file_upload.py) | PASS (offline) | The uploaded ID was used and removed on success and model error. A simulated failed state stopped the run before inference and triggered cleanup. |
| [pdf_input_local.py](pdf_input_local.py) | PASS (offline) | The request referenced the correct bundled file. The second turn included the previous answer. |
| [video_input_bytes_content.py](video_input_bytes_content.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [video_input_file_upload.py](video_input_file_upload.py) | PASS (offline) | The uploaded ID was used and removed on success and model error. A simulated failed state stopped the run before inference and triggered cleanup. |
| [video_input_local_file_upload.py](video_input_local_file_upload.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/google/gemini/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/google/gemini/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.
