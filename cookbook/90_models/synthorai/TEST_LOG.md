# TEST_LOG

## Offline checks on 25 December 2026

Both development and demo imported the scripts in empty directories without credentials and ran them against simulated responses. The requests used synthetic credentials and intercepted SDK traffic. Network access was blocked. Each example also surfaced a simulated HTTP error. No live service, billing or model behavior was verified.

| Example | Status | Observation |
| --- | --- | --- |
| [basic.py](basic.py) | PASS | Both a complete and a streamed response arrived from the configured Chat Completions endpoint. |

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Offline provider checks

**Status:** PASS offline. Imported without credentials and ran every script twice in both development and demo environments. The provider SDK used simulated HTTP responses with network access blocked. Remote data and model output were simulated. No live provider or answer quality checks.

- `python cookbook/90_models/synthorai/tool_use.py` — Verified the configured model, weekly filter and news fixture in the follow-up request.
