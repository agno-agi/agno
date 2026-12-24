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
