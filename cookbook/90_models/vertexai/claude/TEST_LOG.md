# TEST_LOG

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `basic_with_timeout.py` | PASS | Captured one prompt with the configured model. |
| `structured_output.py` | PASS | Exercised sync and streaming calls with typed sample output. |
