# TEST_LOG

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported the scripts from empty directories without credentials or local writes. Ran the examples with the OpenAI SDK and intercepted requests before transmission.

**Result:** Verified the endpoint, model and response handling with simulated replies. Missing API keys did not trigger any request. Live model access and answer quality remain unverified.

- [basic.py](basic.py) sent one request with and without streaming in separate runs.
- [tool_use.py](tool_use.py) streamed a search call and included the simulated result in the next request.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses.

| Script | Status | Observed offline |
| --- | --- | --- |
| [tool_use.py](tool_use.py) | PASS | Verified N1N routing and a web search round trip with simulated results. |

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |
