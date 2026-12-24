# TEST_LOG

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses.

| Script | Status | Observed offline |
| --- | --- | --- |
| [tool_use.py](tool_use.py) | PASS | Verified low effort, tool results and retained reasoning on the next request. |

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |
