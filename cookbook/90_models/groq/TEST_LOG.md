# TEST_LOG

## 2026-12-28 · Command-line options and tool use

**PASS** — Each script imported without credentials and printed `--help` with the provider module unavailable. Ran the examples in the development and demo interpreters using installed or locally cached provider SDKs. Blocked outbound connections and supplied scripted replies for model and search requests. No live provider checks.

- [basic.py](basic.py) printed a story in all four combinations of streaming and sync or async execution.
- [tool_use.py](tool_use.py) sent a search result and a sample article back to the model on both streaming paths.

## Offline checks on 25 December 2026

Both development and demo imported the scripts in empty directories without credentials and ran them against simulated responses. The requests used synthetic credentials and intercepted SDK traffic. Network access was blocked. Development used the cached Groq SDK. Demo used the development environment’s LanceDB dependencies. The local database and hybrid searches ran with fixture embeddings. Each example also surfaced a simulated HTTP error. No live service, billing or model behavior was verified.

| Example | Status | Observation |
| --- | --- | --- |
| [deep_knowledge.py](deep_knowledge.py) | PASS | Indexed three notes in temporary LanceDB. Three hybrid searches returned the matching notes. SQLite supplied the earlier conversation on a later invocation. A failed embedding and a skipped search both stopped the example. |

---

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

Tested 2026-09-01 with a live `GROQ_API_KEY`, agno @ main (1b7800746). Only the
file below has been run; no other cookbook in this directory has a recorded
result yet.

### image_agent.py

**Status:** PASS

**Description:** Sends an image by URL to `qwen/qwen3.6-27b` (with
`reasoning_effort="none"`) and streams a description. The image is the public
`agno-public` S3 photo of Krakow's Main Market Square (the previous Wikimedia
URL returned 403 to Groq's server-side fetch — Wikimedia blocks non-browser
user agents).

**Result:** Two streamed runs completed cleanly with genuine, accurate
descriptions of the image. `reasoning_effort="none"` matters: with qwen's
default thinking enabled, the raw `<think>` tokens stream into the response
and the run can end before the answer appears (observed in 2 of 2 streamed
and 2 of 3 non-streamed runs without the flag). The flag disables thinking so
the streamed answer is immediate and complete; verified 4 of 4 with it (two
raw API calls, two full cookbook runs).

---

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The optional SDK was unavailable, so a substitute model class used the same Agno retry loop. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `agent_team.py` | PASS | Constructed two member agents and captured one team request. |
| `browser_search.py` | PASS | Captured one prompt with the configured model. |
| `reasoning_agent.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. The optional SDK was unavailable, so a substitute model class also handled setup. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent.py` | PASS | Checked image path in the agent input. |
| `research_agent_exa.py` | PASS | Used a search stand-in and verified Agno saved a simulated report. |
| `research_agent_seltz.py` | PASS | Used a search stand-in and verified Agno saved a simulated report. |

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `metrics.py` | PASS | The tool request and answer each reported 18 synthetic tokens. The run reported 36. |

## 2026-12-24 · Recording tools

**Offline** · Ran both [recording examples](README.md#transcribe-or-translate-a-recording) twice with simulated OpenAI and Groq responses and placeholder bytes. Each used a single OpenAI tool request. HTTP 400s, skipped tools, provider errors and empty text each stopped the script. No live downloads, uploads, transcription or translation.

| Script | Status | Observed offline |
| --- | --- | --- |
| `transcription_agent.py` | PASS | The Groq transcription request included the sample URL. The script printed the simulated text. |
| `translation_agent.py` | PASS | Only the chosen file reached the translation request. A missing path stopped before either provider was contacted. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The demo interpreter loaded the provider adapter. The development interpreter used a stand-in for the missing SDK. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent.py](image_agent.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The demo environment loaded the provider adapter. Development used a stand-in for the missing SDK.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The demo environment loaded the provider adapter. Development used a stand-in for the missing SDK.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/groq/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/groq/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Provider requests and tools

**Status:** PASS offline. Imported without credentials and ran each example twice in development and demo. Provider SDK requests used a local test transport with simulated responses. Network access was blocked. Live provider access, tool availability and answer quality remain unverified. Development used the Groq SDK installed in the demo environment. External data used fixtures.

- `python cookbook/90_models/groq/agent_team.py` — Seven simulated Groq requests covered delegation to both members, a news lookup, an NVDA quote and both replies reaching the leader.
- `python cookbook/90_models/groq/browser_search.py` — The Groq request contained the hosted browser search tool. No web search was made.
- `python cookbook/90_models/groq/metrics.py` — A real seat lookup fed the second request. Simulated token counts showed 13 for each message and 26 for the run. Also checked the no-tool case.
- `python cookbook/90_models/groq/reasoning_agent.py` — The second GPT-OSS request included the first stage’s response text.
- `python cookbook/90_models/groq/research_agent_exa.py` — Verified two searches with auto mode and a 90-day filter. Each run saved a separate temporary report. Missing search credentials stopped before directory creation.
- `python cookbook/90_models/groq/research_agent_seltz.py` — Verified two searches with a substitute Seltz SDK and five results requested per query. Each run saved a separate temporary report. Missing search credentials stopped before directory creation.

## 2026-12-24 · Provider guides

Development and demo environments both passed the imports and commands below with local responses, a temporary working directory and network access blocked. The command format is `python cookbook/90_models/groq/FILE.py` with one option combination per run. Direct runs can incur charges. The tests used Groq 1.7.0, local search and article fixtures, temporary SQLite and LanceDB databases and fixed embeddings. Storage and knowledge ran twice. The recording tests used a URL and an inert byte marker. No audio was fetched, generated or played. Credentials, live data, provider access and response quality remain unverified.

| Script | Modes checked | Status | Observed offline |
| --- | --- | --- | --- |
| [basic.py](basic.py) | default, `--stream`, `--async`, `--async --stream` | PASS | All four modes sent one request per invocation. |
| [tool_use.py](tool_use.py) | default, `--async` | PASS | Both streaming modes returned a web search result and article text to the model. Importing the script created no Newspaper cache. |
| [db.py](db.py) | default | PASS | Two fresh databases each recorded two turns. The second request included the first meeting location. |
| [knowledge.py](knowledge.py) | default | PASS | Both fresh LanceDB indexes retrieved the recipe and included the cooking time in the Groq request. |
| [metrics.py](metrics.py) | default | PASS | The tool request and answer each had 13 fixture tokens. The run reported 26. |
| [browser_search.py](browser_search.py) | default | PASS | The GPT-OSS request included the hosted browser tool. |
| [structured_output.py](structured_output.py) | default | PASS | JSON mode was selected and the result parsed as a MovieScript. |
| [translation_agent.py](translation_agent.py) | `path/to/recording.mp3` | PASS | Inert bytes reached the translation endpoint after one OpenAI tool call. No audio was generated or played. |
| [transcription_agent.py](transcription_agent.py) | default | PASS | The transcription endpoint received only the URL and request options. No recording was fetched or played. |
| [image_agent.py](image_agent.py) | default | PASS | The request contained the bundled JPEG and the answer appeared in the terminal. |
