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
