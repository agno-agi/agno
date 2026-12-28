# Perplexity test log

## 2026-12-28 · Decision requests

**PASS** — Used both development and demo interpreters. Verified request construction and result handling with scripted HTTP responses. No live service calls.

- [decisions.py](decisions.py) sent one request with three questions and printed the urgency probability, team distribution and severity label.
- [decisions_agent.py](decisions_agent.py) routed a duplicate charge to billing and printed the typed ticket and decisions.

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

### decisions.py

**Status:** NOT RUN

**Description:** Ticket triage on Perplexity's Decisions API with `PerplexityDecisions`.

**Result:** Needs `PERPLEXITY_API_KEY`; the request and response handling is shared with `Jev` and covered by unit tests with a mocked transport. The existing chat cookbooks in this folder were not re-run.

---

### decisions_agent.py

**Status:** PASS (local mock)

**Description:** Triage agent on `PerplexityDecisions`, against a local mock of the System One API.

**Result:** Returned a filled `Ticket` and per-field answers. Not yet run against the live Perplexity API.

---

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |
| `web_search.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |
| `memory.py` | PASS | The lunch summary was saved. The dinner prompt included the stored preference. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed a JSON Schema format. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/perplexity/knowledge.py` — Fixed embeddings and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.
- `python cookbook/90_models/perplexity/memory.py` — Simulated memory extraction and summaries. The dinner session received the preference stored in SQLite without the lunch transcript. The memory manager resolved the OpenAI model separately from Sonar.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/perplexity/web_search.py` — Captured a streamed Sonar Pro request for two dated headlines with source links. Search results were simulated.

## 2026-12-24 · Provider guide checks

**PASS offline** in development and demo environments. Each file imported in a fresh process without credentials or optional model packages. Available `--help` commands also ran. Real Agno adapters and OpenAI clients used simulated HTTP responses with network access blocked. Demo used the development installation of LanceDB. No live provider, model availability or answer quality checks.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | Checked the selected model, endpoint and one request in each sync, async and streaming combination. |
| `web_search.py` | PASS | Checked the day and month filters, top_k of five and the absence of client-side tools. |
| `memory.py` | PASS | Repeated with separate SQLite databases. The OpenAI Responses fixture called add_memory once per run. Sonar summarized both sessions and received the saved preference at dinner. |
| `knowledge.py` | PASS | Two temporary indexes with fixed embeddings. Both prompts included the recipe. No function tools were sent. |
| `structured_output.py` | PASS | Checked JSON schema mode and the typed movie pitch. Missing fields raised an error. |
