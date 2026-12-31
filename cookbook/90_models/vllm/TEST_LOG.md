# TEST_LOG

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

## 2026-12-24 · Local model examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported every listed script in an empty directory without credentials. No requests, output or working-directory files on import. Ran the main blocks with test credentials and intercepted HTTP requests. No local model server, hosted service or external tool was contacted.

**Result:**

- `basic.py` and `tool_use.py` selected one mode per invocation. Each exercised sync, async and both streaming options. A fixture search result appeared in the follow-up request. Verified `top_k=20` and `enable_thinking=False`.
- `hacker_news.py` read a fixture list and two stories. The follow-up included the story data.
- `code_generation.py` selected DeepSeek Coder. No generated code ran.
- `structured_output.py` parsed a typed movie script and rejected malformed output and a simulated request failure.
- `db.py` ran twice with fresh temporary SQLite databases. Each second request included the room and the first reply. Both turns were saved.
- `memory.py` created a lunch summary and saved a food preference through a tool call. Dinner received the preference without the lunch transcript. Temporary SQLite state disappeared on exit.
- `retry.py` passed the chosen model ID and configured three retries or none. These checks covered a successful first call.

OpenAI SDK 3.76.1 in development and 3.6.0 in demo. Requests used the configured vLLM endpoint and fixture key.

### tool_use.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/90_models/vllm/tool_use.py` after the [provider setup](README.md). Exercise sync and async search with and without streaming.

**Result:** Two rounds of each mode in development and demo sent `Qwen/Qwen2.5-7B-Instruct` through the provider SDK. Each run offered only web search, limited the search to three results and sent the fixture result back to the model. The request used the local URL, top_k of 20 and disabled thinking. Model replies and search results were simulated. Live access, tool selection and answer quality remain unverified.

---

## 2026-12-24 · Offline checks

`python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/90_models/vllm --recursive` passed. Ruff and mypy passed for the examples below.

A Python 3.12 check used `runpy.run_path` to import each file and execute its main block. Imports made no requests. The check constructed real agents and models, blocked network access, and substituted responses, storage and downloads. Live model output and external services remain unverified.

| Example | Status | Offline result |
| --- | --- | --- |
| `code_generation.py` | PASS | DeepSeek Coder received a request to write a Fibonacci function. |
| `db.py` | PASS | Two prompts used one agent with in-memory storage standing in for PostgreSQL. |
| `memory.py` | PASS | Four turns reused the same agent, with memory and summary reads replaced by fixtures. |
| `retry.py` | PASS | Verified the invalid model ID, three retries and exponential backoff configuration. |
| `structured_output.py` | PASS | A typed sample movie script printed as JSON. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed a JSON Schema format. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/vllm/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/vllm/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript.

Session examples ran in both environments.

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/vllm/code_generation.py` — The DeepSeek Coder request used the configured loopback endpoint and included the space constraint. No generated code ran.
