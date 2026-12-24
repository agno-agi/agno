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
