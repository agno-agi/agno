# TEST_LOG

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `fallback.py` | PASS | Captured one prompt with the configured model. |
| `stream.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |
