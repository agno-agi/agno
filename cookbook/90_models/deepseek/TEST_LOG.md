# TEST_LOG

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [thinking_mode.py](thinking_mode.py) | PASS | `deepseek-v4-flash` | The adapter enabled thinking for default and on, disabled it for off and rejected an invalid flag. |
| [tool_use.py](tool_use.py) | PASS | `deepseek-v4-flash` | Checked the web search declaration with a full reply and an asynchronous stream. No external tool call. |

---

### 2026-12-24 · [Retry limits](retry.py)

**Status:** PASS (offline, development and demo)

**Description:** Counted serialized SDK requests at the HTTP transport. Import and `--help` made no requests. Delays were simulated.

**Result:** Persistent HTTP 503s previously made 12 requests, or three with `--no-retries`. With SDK retries disabled the counts were four and one. Success and HTTP 400 each took one attempt. A 503 followed by success took two. No live request was sent.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses.

| Script | Status | Observed offline |
| --- | --- | --- |
| [reasoning_agent.py](reasoning_agent.py) | PASS | The HTTP fixture received the river puzzle and streamed a reply. |
| [thinking_tool_calls.py](thinking_tool_calls.py) | PASS | The second call received Birch and returned 24. The next request retained reasoning from the earlier steps. |

Tested against the DeepSeek V4 API (`DEEPSEEK_API_KEY` set) on 2026-05-29.

### basic.py

**Status:** PASS

**Description:** Sync, sync+streaming, async, async+streaming runs with `deepseek-v4-flash`. Thinking mode is enabled by default; the model returns content plus `reasoning_content`.

**Result:** Responses returned correctly in all four modes.

---

### thinking_mode.py

**Status:** PASS

**Description:** Compares thinking-enabled (default) vs thinking-disabled (`extra_body={"thinking": {"type": "disabled"}}`) on `deepseek-v4-flash`. Confirms `reasoning_content` is present with thinking on and absent with it off.

**Result:** Both paths returned valid answers; reasoning_content behaved as expected.

---

### reasoning_effort.py

**Status:** PASS

**Description:** `deepseek-v4-pro` with `reasoning_effort="max"` on a river-crossing puzzle, streamed with full reasoning.

**Result:** Produced a correct step-by-step solution with streamed reasoning.

---

### structured_output.py (previous version)

**Status:** PASS

**Description:** `deepseek-v4-flash` with a `MovieScript` schema, run two ways: `json_mode_agent` (`use_json_mode=True`) and `structured_output_agent` (`output_schema` only, no JSON mode).

**Result:** Both modes returned valid structured JSON. DeepSeek has no native/json_schema structured output, but the `output_schema`-only agent still works via agno's prompt-based JSON fallback, so both paths produce a valid MovieScript.

---

### Related test suites

- `libs/agno/tests/unit/reasoning/test_reasoning_checkers.py` and
  `libs/agno/tests/unit/models/deepseek/test_deepseek.py`: **79 passed** (no network).
- `libs/agno/tests/integration/models/deepseek/test_basic.py`: **9 passed**
  (streaming tests updated to be thinking-aware: in thinking mode the stream first
  delivers reasoning_content deltas before content deltas).

---

### Notes

- `tool_use.py`, `structured_output.py`, `reasoning_agent.py`, `thinking_tool_calls.py`
  require optional cookbook dependencies (ddgs/yfinance) and were id-refreshed to V4;
  run them via the demo venv with those installed.

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `reasoning_agent.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Import and provider checks

[Offline checks](../TEST_LOG.md) used simulated responses and blocked network access. Both normal execution and a request failure were exercised. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `thinking_tool_calls.py` | PASS | Thinking was enabled. The room lookup returned Birch and the capacity tool used that result. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter. Two additional checks in the demo environment intercepted SDK requests for a success and a 404.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.

## 2026-12-24 · Provider guide checks

**PASS offline** in development and demo environments. Each file imported in a fresh process without credentials or optional model packages. Available `--help` commands also ran. Real Agno adapters and OpenAI clients used simulated HTTP responses with network access blocked. No live provider, model availability or answer quality checks.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | Checked the selected model, endpoint and one request in each sync, async and streaming combination. |
| `reasoning_effort.py` | PASS | Checked both reasoning_effort values and thinking enabled. An unsupported effort stopped before sending. |

### structured_output.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Checked `cookbook/90_models/deepseek/structured_output.py` in development and demo with intercepted SDK requests. Ran the default and `--adapter-default` paths with a movie pitch, a missing field and a simulated provider error.

**Result:** Each run sent one JSON Object request with the expected schema in the prompt. Both modes printed the validated `MovieScript`. Invalid responses and provider failures stopped the script. Imports were quiet without credentials. No live requests.

---
