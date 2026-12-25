# TokenLab Tests

## Offline checks on 25 December 2026

Both development and demo imported the scripts in empty directories without credentials and ran them against simulated responses. The requests used synthetic credentials and intercepted SDK traffic. Network access was blocked. Each example also surfaced a simulated HTTP error. No live service, billing or model behavior was verified.

| Example | Status | Observation |
| --- | --- | --- |
| [basic.py](basic.py) | PASS | All four invocation modes sent one science fiction prompt to the configured Chat Completions endpoint. |

---

### basic.py

**Status:** SKIP

**Description:** Basic TokenLab model cookbook covering sync, streaming, async, and async streaming agent responses.

**Result:** Not run locally because `TOKENLAB_API_KEY` is not available in this checkout.

---
