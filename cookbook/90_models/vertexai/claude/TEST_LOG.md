# TEST_LOG

## 2026-12-28 · [betas.py](betas.py)

**PASS** — Checked the Vertex project and model path. The context management beta appeared only in the default request. The control used `--without-beta`. A simulated HTTP 400 stopped each mode. Used intercepted SDK requests in development and demo. No live requests.

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. A placeholder access token replaced Google authentication. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [betas.py](betas.py) | PASS | `claude-sonnet-4@20250514` | Listed the SDK beta options, sent `context-management-2025-06-27` on a Vertex request using a simulated token and printed the fixture response. Provider support remains unverified. |
| [adaptive_thinking.py](adaptive_thinking.py) | PASS | `claude-sonnet-4-6` | Verified project, region, adaptive thinking and high effort in complete and streaming requests. |
| [thinking.py](thinking.py) | PASS | `claude-sonnet-4-5@20250929` | Verified the Vertex endpoint and 1,024-token thinking budget in both response modes. |

---

## 2026-12-24 · Cloud provider guides

**Status:** PASS for offline checks in development and demo.

**Description:** Imported the scripts listed below in empty working directories with credentials removed. No script wrote to its directory or started a request on import. Ran the main blocks with temporary state, fixture credentials and intercepted provider calls. No live service was tested.

**Result:**

- `basic.py` and `tool_use.py` each selected one mode per invocation across sync, async and both streaming options. The search fixture returned a source that reached the follow-up provider call.
- `structured_output.py` accepted a valid movie, rejected malformed and failed replies, and printed agent events with `--stream`. Each path made one buffered provider request.
- `image_input_bytes.py` and `image_input_url.py` sent base64 image blocks containing fixture JPEG bytes. `image_search.py` sent the fixture photograph through the URL and `--bytes` paths, then used the search fixture and passed the result back. A failed explicit download stopped before the model call.
- `pdf_input_bytes.py`, `pdf_input_local.py` and `pdf_input_url.py` sent base64 fixture documents. The URL example rejected an HTTP error and a non-PDF body before contacting the model.

Intercepted Anthropic HTTP requests after substituting a fixture access token. Checked the Vertex project, region and Sonnet 4.6 model path. The Anthropic SDK was 2.25.0 in development and 1.2.0 in demo.
All image and document inputs used synthetic bytes.

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `basic_with_timeout.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Exercised sync and streaming calls with typed sample output. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_input_bytes.py` | PASS | Checked image bytes in the agent input. |
| `image_input_url.py` | PASS | Checked image URL in the agent input. |
| `pdf_input_bytes.py` | PASS | Checked PDF bytes in the agent input. |
| `pdf_input_local.py` | PASS | Checked PDF path in the agent input. |
| `prompt_caching.py` | PASS | Checked shared system text, cache settings and two prompts. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_input_bytes.py](image_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [pdf_input_bytes.py](pdf_input_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [pdf_input_local.py](pdf_input_local.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter.

**Result:** Validated a synchronous answer and a stream of run events. Incomplete fields and simulated failures on either request raised errors. Agno waited for the whole answer before parsing it. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/vertexai/claude/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/vertexai/claude/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/vertexai/claude/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Offline provider checks

All listed scripts imported without credentials in both the development and demo environments. Each ran twice using real Agno adapters and simulated SDK responses in both environments. No external requests were made. Live availability and responses remain unverified.

| Script | Status | Observed |
| --- | --- | --- |
| [basic_with_timeout.py](basic_with_timeout.py) | PASS offline | The Claude client received a five-second timeout, test region and project ID. |
| [image_input_url.py](image_input_url.py) | PASS offline | Checked the bridge URL, substituted placeholder image bytes and consumed a streamed text event. |
| [prompt_caching.py](prompt_caching.py) | PASS offline | Two requests shared an identical system prompt with ephemeral caching. Simulated cache write and read counters printed. Failures on either request propagated. |
