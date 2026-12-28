# Heabsy Tests

## 2026-12-28 · [structured_output.py](structured_output.py)

**PASS** — Sent the Qwen model ID and a JSON schema. Printed the validated movie and stopped on malformed content. A simulated HTTP 400 stopped each mode. Used intercepted SDK requests in development and demo. No live requests.

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [basic.py](basic.py) | PASS | `qwen38` | Verified the endpoint and a single prompt for each sync, async and streaming combination. |
| [tool_use.py](tool_use.py) | PASS | `qwen38` | The web search function was declared in all four modes. No external search ran. |

---

### basic.py

**Status:** SKIP

**Description:** Basic Heabsy model cookbook covering sync, streaming, async, and async streaming agent responses.

**Result:** Not run locally because `HEABSY_API_KEY` is not available in this checkout.

---

### tool_use.py

**Status:** SKIP

**Description:** Agent with `WebSearchTools()` covering sync, streaming, async, and async streaming tool calls.

**Result:** Not run locally because `HEABSY_API_KEY` is not available in this checkout.

---

### structured_output.py

**Status:** SKIP

**Description:** Agent with `output_schema=MovieScript` prompted with "New York".

**Result:** Not run locally because `HEABSY_API_KEY` is not available in this checkout.

---

### Unit tests

`libs/agno/tests/unit/models/test_heabsy.py`: 7 passed, without network access.
