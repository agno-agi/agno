# TEST_LOG

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `fallback.py` | PASS | Captured one prompt with the configured model. |
| `stream.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/openrouter/responses/fallback.py` — Verified a stateless Responses request with a primary model and two distinct ordered alternatives. Actual failover was not exercised.
- `python cookbook/90_models/openrouter/responses/stream.py` — Verified the enabled reasoning option and the streamed answer from the test transport.
- `python cookbook/90_models/openrouter/responses/tool_use.py` — Verified high effort and a weekly DuckDuckGo news request. The fixture headline appeared in the second model request.
