# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

### basic.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/90_models/dashscope/basic.py` with either client and either output mode.

**Result:** Import made no call. Each mode ran twice in both environments. The SDK sent one request per launch to the DashScope route with `qwen-plus` and temperature 0.5. The async stream consumed the simulated response. No live request was made.

---

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. The real provider model class was available. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `thinking_agent.py` | PASS | Checked image path in the agent input. |

### 2026-12-24 · `knowledge_tools.py`

**PASS** for [offline execution checks](../TEST_LOG.md#2026-12-24--import-safety-and-reruns). No requests on import. A real hybrid LanceDB search through KnowledgeTools returned both the seating capacity and projector notes using substitute embeddings. The initial run, rerun and a simulated model failure used distinct temporary indexes. All three were removed. Live requests remain unverified.

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. Both environments constructed the provider adapter. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [image_agent_bytes.py](image_agent_bytes.py) | PASS (offline) | Placeholder bytes matched the sample path. |
| [thinking_agent.py](thinking_agent.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in both environments confirmed JSON Object mode with thinking disabled. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/dashscope/knowledge_tools.py` — With fixed embeddings and a simulated tool call, hybrid LanceDB search returned both the capacity and projector notes.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.

## 2026-12-24 · Hosted model examples

**PASS offline** in the development and demo environments. Each script imported in a fresh process without credentials or optional SDKs. All available `--help` commands ran. Real Agno and OpenAI clients used local fixtures for provider responses, web searches and embeddings. Network access was blocked. SDK retries were disabled during the error simulations. No live model or availability checks. The demo interpreter used development packages for LanceDB. Temporary stores were checked across two runs.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | Checked the model, endpoint and one request in each of the four modes. Verified the thinking budget in both streaming modes. Combining it with `--no-stream` stopped before the request. |
| `tool_use.py` | PASS | Checked all four modes. The agent requested up to three web results and received the fixture result. |
| `structured_output.py` | PASS | Parsed the fixture response into a movie script and checked the printed JSON. Verified JSON object mode. |
| `image_agent.py` | PASS | Checked URL and JPEG requests, both clients and web search. Missing and invalid JPEG files stopped before sending. |
| `image_agent_bytes.py` | PASS | Checked the JPEG bytes and the vision model in the streamed request. |
| `thinking_agent.py` | PASS | Verified the receipt bytes and enabled thinking flag in the streamed request. |
| `knowledge_tools.py` | PASS | A real hybrid search with fixed embeddings returned the capacity and projector notes to the agent. |
| `retry.py` | PASS | Both settings passed. Simulated 400 and 404 stopped immediately. A 429 followed by 503 recovered on the third attempt. Four 503s exhausted retries after simulated 1, 2 and 4 second waits. With retries disabled the first 503 stopped the run. |
