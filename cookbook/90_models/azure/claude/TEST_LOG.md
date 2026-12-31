# TEST_LOG

## 2026-12-24 · Cloud provider guides

**Status:** PASS for offline checks in development and demo.

**Description:** Imported the scripts listed below in empty working directories with credentials removed. No script wrote to its directory or started a request on import. Ran the main blocks with temporary state, fixture credentials and intercepted provider calls. No live service was tested.

**Result:**

- `basic.py` and `tool_use.py` each selected one mode per invocation across sync, async and both streaming options. The search fixture returned a source that reached the follow-up provider call.
- `thinking.py` sent the adaptive thinking option and a 2,048-token limit in both regular and streaming requests.

Intercepted Anthropic HTTP requests to the configured Foundry resource. Checked the Sonnet 4.6 deployment name. The Anthropic SDK was 2.25.0 in development and 1.2.0 in demo.
