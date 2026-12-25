# TEST_LOG

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [basic.py](basic.py) | PASS | `mimo-v2.5-pro` | One story prompt per mode. Checked sync and async with and without streaming. |
| [reasoning_agent.py](reasoning_agent.py) | PASS | `mimo-v2.5-pro` | Enabled thinking and streamed a puzzle reply. |
| [string_model.py](string_model.py) | PASS | `mimo-v2.5-pro` | Resolved the Xiaomi shorthand and streamed a text reply. |
| [thinking_mode.py](thinking_mode.py) | PASS | `mimo-v2.5-pro` | The default option omitted the thinking field. On and off sent distinct settings. An invalid flag stopped before any request. |
| [tool_use.py](tool_use.py) | PASS | `mimo-v2.5-pro` | Verified thinking with the web search function declared and a streamed text response. No external tool call. |

---

All examples run against the live MiMo API (`mimo-v2.5-pro`) on 2026-05-29.

### basic.py

**Status:** PASS

**Description:** Minimal MiMo agent run sync, sync + streaming, async, and async + streaming.

**Result:** All four variants returned responses as expected.

---

### string_model.py

**Status:** PASS

**Description:** Agent created via the `model="xiaomi:mimo-v2.5-pro"` string shorthand.

**Result:** String syntax resolved to a `MiMo` instance and streamed a response.

---

### thinking_mode.py

**Status:** PASS

**Description:** `use_thinking=True` vs `use_thinking=False` on the same prompt.

**Result:** Thinking-on run returned `reasoning_content`; thinking-off run returned a direct answer.

---

### reasoning_agent.py

**Status:** PASS

**Description:** Logic puzzle solved with `use_thinking=True` and `show_full_reasoning=True`.

**Result:** Reasoning streamed alongside a correct step-by-step solution.

---

### structured_output.py (previous version)

**Status:** PASS

**Description:** `output_schema` with `use_json_mode=True` to return a typed `MovieScript`.

**Result:** Returned a valid Pydantic object matching the schema.

---

### tool_use.py

**Status:** PASS

**Description:** Web search tool called with thinking mode on (exercises the `reasoning_content` history round-trip across a tool call).

**Result:** Tool invoked, result folded into the answer, no API errors on the multi-turn history.

---

### structured_output.py

**Status:** PASS (offline, 2026-12-25)

**Description:** Checked `cookbook/90_models/xiaomi/structured_output.py` in development and demo with intercepted SDK requests. Ran the default and `--adapter-default` paths with a movie pitch, a missing field and a simulated provider error.

**Result:** Each run sent one JSON Object request with the expected schema in the prompt. Both modes printed the validated `MovieScript`. Invalid responses and provider failures stopped the script. Imports were quiet without credentials. No live requests.

---
