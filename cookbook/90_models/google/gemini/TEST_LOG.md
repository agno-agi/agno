# TEST_LOG

## 28 December 2026 · Setup guide attachments

**PASS** csv_input.py loaded the moved sample paths in both interpreters. Intercepted the response printer and verified the attached file bytes without sending a request.

## 2026-12-28 · [gemini_3_8_flash_market_brief.py](gemini_3_8_flash_market_brief.py)

**PASS** — Verified Google Search, URL context and the schema. The default sent one request. The watchlist sent two async requests and printed Qdrant before LangSmith. Malformed briefs stopped execution. A simulated HTTP 400 stopped each mode. Used intercepted SDK requests in development and demo. No live requests.

## 2026-12-28 · First request

**PASS** — [basic.py](basic.py) sent the library prompt once and printed the scripted reply in all four combinations of sync, async and streaming. Used the development and demo environments with network access blocked.

## Offline checks on 25 December 2026

In development and demo environments, imported each script from an empty folder with no credentials. Ran the scripts using the checked-out Agno code and Google Gen AI SDKs 3.12.0 and 2.20.0 with intercepted HTTP requests. The checks used synthetic responses, blocked network access and left live availability, billing and answer quality untested. The thinking and technology evaluation scripts also surfaced simulated request failures.

| Example | Status | Observation |
| --- | --- | --- |
| [gemini_3_8_flash_market_brief.py](gemini_3_8_flash_market_brief.py) | PASS | One sync and two concurrent async requests included Search, URL context and the brief schema. The synthetic briefs printed in watchlist order with sources and caveats. The schema rejected an invalid momentum value. |
| [thinking_agent.py](thinking_agent.py) | PASS | Both output modes sent a 1,280-token budget and requested summaries. The default printed the 32 reasoning tokens in the fixture. |
| [gemini_3_8_flash.py](gemini_3_8_flash.py) | PASS | All four invocation modes declared the web search tool on Gemini 3.8 Flash. |
| [search.py](search.py) | PASS | Declared Google Search on the GenerateContent request. |
| [timeout.py](timeout.py) | PASS | The sync and async HTTP requests both used a 30-second read timeout. |
| [gemini_4_argon.py](gemini_4_argon.py) | PASS | All four invocation modes declared the web search tool on Gemini 4 Argon. |
| [gemini_4_argon_tech_evaluation.py](gemini_4_argon_tech_evaluation.py) | PASS | Sent search, URL context, a multiline instruction and a response schema. Parsed the sample technology brief. |

---

### basic.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Run `python cookbook/90_models/google/gemini/basic.py`. Check the model FAQ example in both environments with simulated responses.

**Result:** The agent used Gemini directly and returned the story without an OpenAI request.

---

### 2026-12-24 · [Asynchronous File Search](file_search_rag_pipeline.py)

**Status:** PASS (offline, development and demo)

**Description:** Used the Gemini adapter with simulated async Google SDK methods. Exercised both samples, upload metadata, indexing, the store used by the query and citation extraction.

**Result:** Two successful runs and an uncited response each made one query. Repeated sources printed once with a 150-character preview. Missing or linked samples stopped before store creation. Upload, indexing, polling timeout, listing and model failures still requested cleanup of only the new store. Cleanup errors surfaced. Import was quiet. No real store, upload, indexing, answer or deletion was tested.

### 2026-12-24 · [Retry limits](retry.py)

**PASS** (offline, development and demo). The existing Gemini SDK configuration made four attempts on repeated simulated 503s, or one with `--no-retries`. A 400 stopped after one attempt and a 503 followed by success made two. No live requests.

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

## 2026-12-24 · Offline provider checks

All listed scripts imported without credentials in both the development and demo environments. Each ran twice using real Agno adapters and simulated SDK responses in both environments except where noted. Media, credentials and remote file operations used test doubles. Additional HTTP checks intercepted requests from the installed Google SDK before any connection. No external requests were made. Live availability and responses remain unverified.

| Script | Status | Observed |
| --- | --- | --- |
| [agent_with_thinking_budget.py](agent_with_thinking_budget.py) | PASS offline | Gemini 2.5 Pro received a thinking budget of 1,280 tokens. |
| [csv_input.py](csv_input.py) | PASS offline | The bundled travel expense CSV reached the model as inline bytes. |
| [external_url_input.py](external_url_input.py) | PASS offline | The request used the public PDF URI without downloading it locally. |
| [file_search_advanced.py](file_search_advanced.py) | PASS offline | The first request had the technical metadata filter. The second searched both stores without it. Partial creation, indexing, timeout and request failures ran cleanup in reverse order. |
| [file_search_basic.py](file_search_basic.py) | PASS offline | The request referenced its new manual store. Verified missing input, upload failure, indexing error, timeout and model error. Cleanup targeted only the created store. |
| [file_upload_with_cache.py](file_upload_with_cache.py) | PASS offline | An active upload populated a five-minute cache used by two requests. Checked stalled and failed uploads, failed cache creation and request errors. Cleanup removed the cache before the upload. |
| [gcs_file_input.py](gcs_file_input.py) | PASS offline | The Vertex AI request preserved the Cloud Storage PDF URI. |
| [gemini_2_to_3.py](gemini_2_to_3.py) | PASS offline | Flash used the real calculator. SQLite history transferred the first reply to Pro. The temporary database was removed. |
| [gemini_3_pro.py](gemini_3_pro.py) | PASS offline | The async prompts executed the calculator, returned 84 and carried the first answer into the follow-up. The temporary database was removed. |
| [gemini_3_pro_thinking_level.py](gemini_3_pro_thinking_level.py) | PASS offline | The asynchronous stream requested low thinking effort. |
| [grounding.py](grounding.py) | PASS offline | The request included the Google Search tool. |
| [image_editing.py](image_editing.py) | PASS offline | Checked the diagram path and image-capable model. Placeholder bytes reached a new temporary file. Empty and failed results raised errors. |
| [image_generation.py](image_generation.py) | PASS offline | Checked both text and image modalities. Placeholder bytes reached a new temporary file. Empty and failed results raised errors. |
| [parallel_grounding.py](parallel_grounding.py) | PASS offline | The Vertex AI request used the Parallel tool with a placeholder API key. |
| [pdf_input_url.py](pdf_input_url.py) | PASS offline | Verified the public PDF URI and in-memory history. A failed first request stopped the shopping list request. |
| [s3_url_file_input.py](s3_url_file_input.py) | PASS offline | Demo only. Boto3 signed a placeholder object for 600 seconds using synthetic credentials. The URL reached the fake model without appearing in output. The development environment lacks boto3. |
| [storage_and_memory.py](storage_and_memory.py) | PASS offline | Development only. A simulated search tool call retrieved 11 minutes and jasmine rice from temporary LanceDB with fixed embeddings. SQLite held the conversation and a simulated memory. Empty index and model failures stopped execution. The demo environment lacks LanceDB. |
| [text_to_speech.py](text_to_speech.py) | PASS offline | Substituted placeholder content and a fake converter. Checked temporary output and rejection of missing audio and provider errors. No speech was produced or played. |
| [url_context_with_search.py](url_context_with_search.py) | PASS offline | The request enabled both Google Search and URL Context. |
| [vertex_ai_search.py](vertex_ai_search.py) | PASS offline | The lookup referenced a global Vertex AI data store under the test project. |
| [vertexai.py](vertexai.py) | PASS offline | Verified Vertex AI routing using test credentials. |
| [vertexai_with_credentials.py](vertexai_with_credentials.py) | PASS offline | A fake credential loader received the requested scope and file path. Checked project and global location. No credential file was read. |
| [video_input_youtube.py](video_input_youtube.py) | PASS offline | Verified that Gemini received a YouTube URI. No video was fetched. |

### url_context.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Inspected Gemini request parameters in development and demo using simulated SDK responses.

**Result:** Both runs in each environment enabled URL context and supplied both recipe URLs. No network access. Recipe availability and live responses remain unverified.

### basic.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/google/gemini/basic.py` with and without `--stream` in synchronous and asynchronous modes in both environments.

**Result:** Imports were quiet. Each run made one simulated request and printed the story. Used Gemini response fixtures with no live requests.

---

### tool_use.py

**Status:** PASS (offline, 2026-12-24)

**Description:** Ran `cookbook/90_models/google/gemini/tool_use.py` with and without `--stream` in synchronous and asynchronous modes in both environments.

**Result:** Imports were quiet. Each run executed one web search against a fixture and passed its result to Gemini for the final answer. Used Gemini response fixtures with no live requests.

---

### video_input_file_upload.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Checked `cookbook/90_models/google/gemini/video_input_file_upload.py` in the development and demo environments with a simulated Files API, Google SDK file metadata and the Gemini attachment formatter. Exercised the sample, a custom MP4 path and an existing file name, including streaming.

**Result:** The agent received a URI and video MIME type only for an active, matching file. The script requested cleanup for its own named uploads on success and failure. It never uploaded or deleted files in reuse mode. Checked a 30-poll timeout, lookup and model failures, malformed metadata, invalid inputs and import without credentials. No media was read and no provider was contacted.

---

### structured_output.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Checked `cookbook/90_models/google/gemini/structured_output.py` in development and demo with intercepted SDK requests. Ran the default and `--stream` paths with a nested event plan, a missing field and a simulated provider error.

**Result:** Both modes sent the event schema in one `generateContent` request per run. The streaming path printed progress and read the validated plan from an Agno completion event. Checked local rejection of invalid dates, times, durations, statuses, contact methods, budgets and attendee counts. Invalid responses and provider failures stopped the script. Imports were quiet without credentials. No live requests.

---

### reuse_uploaded_file.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Tested `python cookbook/90_models/google/gemini/reuse_uploaded_file.py --reuse files/existing` and `--path` with and without `--search` in development and demo. Used temporary state, inert inputs and intercepted SDK requests. Imports, missing options and conflicting inputs made no calls.

**Result:** Each interpreter passed 38 scenarios plus input checks. Verified the streamed first answer, file URI and MIME type in history, simulated news lookup, rejection of incomplete metadata and a five-minute polling limit. Failures stopped the follow-up or surfaced at cleanup. Existing files were never uploaded again or deleted. No media was read and no service was contacted.

---
