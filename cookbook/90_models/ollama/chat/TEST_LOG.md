# TEST_LOG

## 2026-12-24 · Local model examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported every listed script in an empty directory without credentials. No requests, output or working-directory files on import. Ran the main blocks with test credentials and intercepted HTTP requests. No local model server, hosted service or external tool was contacted.

**Result:**

- `basic.py` and `tool_use.py` selected one mode per invocation. Each exercised sync, async and both streaming options. A fixture search result appeared in the follow-up request.
- `set_client.py` used the supplied client’s 60-second timeout. `set_temperature.py` made two requests with temperatures 0.1 and 0.9.
- `demo_phi4.py` and `demo_deepseek_r1.py` reached the native Chat endpoint. No generated code was executed. `demo_qwen.py` included fixture price and fundamentals results after two Yahoo Finance tool calls.
- `demo_gemma.py` and `image_agent.py` sent fixture PNG bytes.
- `db.py` ran twice with fresh temporary SQLite databases. Each second request included the room and the first reply. Both turns were saved.
- `memory.py` created a lunch summary and saved a food preference through a tool call. Dinner received the preference without the lunch transcript. Temporary SQLite state disappeared on exit.
- `knowledge.py` used `/api/embed` for fixture vectors, stored a recipe in temporary LanceDB and passed the retrieved cooking time and rice pairing to the model. Demo used development’s LanceDB.
- `structured_output.py` parsed a typed movie script and rejected malformed output and a simulated request failure.
- `retry.py` passed the chosen model ID and configured three retries or none. These checks covered a successful first call. The cloud flag required a key.
- `ollama_cloud.py` selected the direct cloud endpoint with a fixture key for both streaming and non-streaming requests. All 14 local paths rejected a cloud key. A different `OLLAMA_HOST` did not redirect local requests.

The Ollama SDK came from the local wheel cache (0.6.5).

## 2026-12-24 · Offline checks

`python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/90_models/ollama --recursive` passed. Ruff and mypy passed for the examples below.

A Python 3.12 check used `runpy.run_path` to import each file and execute its main block. Imports made no requests. The check constructed real agents and models, blocked network access, and substituted responses, storage and downloads. Live model output and external services remain unverified.

| Example | Status | Offline result |
| --- | --- | --- |
| `db.py` | PASS | Two prompts used one agent with in-memory storage standing in for PostgreSQL. |
| `demo_deepseek_r1.py` | PASS | DeepSeek R1 received the quadratic equation prompt. |
| `demo_gemma.py` | PASS | Gemma received a prompt with an existing local receipt image. |
| `demo_phi4.py` | PASS | Phi-4 received a ten-word storytelling request. |
| `demo_qwen.py` | PASS | Qwen initialized with finance tools and received a stock report prompt. |
| `image_agent.py` | PASS | The model received a prompt with an existing local receipt image. |
| `knowledge.py` | PASS | The script attempted a recipe PDF insert and then asked one question. Both calls used fixtures. |
| `memory.py` | PASS | Four turns reused the same agent, with memory and summary reads replaced by fixtures. |
| `ollama_cloud.py` | PASS | The cloud model initialized and received one prompt. |
| `retry.py` | PASS | Verified the invalid model ID, three retries and exponential backoff configuration. |
| `set_client.py` | PASS | A local client was constructed and the agent received one prompt. |
| `set_temperature.py` | PASS | The configured Llama agent received a short story prompt. |
| `structured_output.py` | PASS | A typed sample movie script printed as JSON. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The optional SDK was unavailable. An adapter stand-in exercised the script and Agno run logic. The actual provider adapter remains unverified. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [demo_gemma.py](demo_gemma.py) | PASS (offline) | The request referenced the correct bundled file. |
| [image_agent.py](image_agent.py) | PASS (offline) | The request referenced the correct bundled file. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno retry policy.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/ollama/chat/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/ollama/chat/knowledge.py` — Fixed embeddings and a simulated search tool call brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/ollama/chat/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Used the cached Ollama 0.6.2 client. All five local examples stopped before sending when a cloud key was set. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/ollama/chat/demo_deepseek_r1.py` — Captured the local DeepSeek R1 request for real roots. No generated code ran.
- `python cookbook/90_models/ollama/chat/demo_phi4.py` — Verified the local Phi-4 model and the ten-word instruction.
- `python cookbook/90_models/ollama/chat/demo_qwen.py` — The local model received a price and market cap from two simulated Yahoo Finance lookups.
- `python cookbook/90_models/ollama/chat/ollama_cloud.py` — Checked the direct cloud endpoint, authentication header and model name. A missing key stopped before the request.
- `python cookbook/90_models/ollama/chat/set_client.py` — The model reused the supplied Ollama client and contacted the simulated local endpoint.
- `python cookbook/90_models/ollama/chat/set_temperature.py` — The same prompt went to one local model with temperatures 0.1 and 0.9.
