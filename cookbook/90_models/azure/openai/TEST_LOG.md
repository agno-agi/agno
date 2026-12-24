# TEST_LOG

### responses.py

**Status:** PASS

**Description:** Runs an agent through AzureOpenAIResponses against a live Azure AI Foundry resource with a gpt-5.6-luna deployment. Verified sync run, async run, sync streaming, and tool calling, with and without OPENAI_API_VERSION set (default api_version fallback).

**Result:** All modes produce correct responses. Endpoint must be the resource root (no path); the Foundry project-scoped URL rejects api-key auth.

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Temporary storage checks

[Offline check details](../../TEST_LOG.md). Each script ran twice with real local storage and simulated provider responses. Both temporary directories were removed. Provider model construction was checked before substituting a local response fixture. Live requests remain unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `db.py` | PASS | SQLite held two turns. The follow-up included the first answer. |
| `knowledge.py` | PASS | One recipe was indexed. The retrieved 11-minute simmer time reached the model prompt. |

## 2026-12-24 · Import and provider checks

[Offline checks](../../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `responses.py` | PASS | Checked Azure endpoint selection with the default name and a deployment override. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed a JSON Schema format. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Offline sessions and retrieval

**Status:** PASS offline. Imported without credentials in both development and demo environments. Ran the scripts twice with network access blocked and deterministic model responses. Missing provider SDKs used substitutes. No live model, credentials, endpoint or billing checks.

- `python cookbook/90_models/azure/openai/db.py` — The follow-up included the Cedar room and time from the first turn. The temporary SQLite session contained two turns.
- `python cookbook/90_models/azure/openai/knowledge.py` — Fixed embeddings and async insertion and automatic context retrieval brought the 11-minute recipe and rice pairing from a temporary LanceDB index into the prompt.

Retrieval ran in the development environment. The demo environment lacks LanceDB, so it only imported the retrieval examples.
Session examples ran in both environments.

## 2026-12-24 · Provider requests and tools

**Status:** PASS offline. Imported without credentials and ran each example twice in development and demo. Provider SDK requests used a local test transport with simulated responses. Network access was blocked. Live provider access, tool availability and answer quality remain unverified. External data used fixtures.

- `python cookbook/90_models/azure/openai/tool_use.py` — The Azure request used the configured chat deployment. The DDGS fixture received the weekly filter and the headline reached the second request. Missing deployment stopped before sending.
