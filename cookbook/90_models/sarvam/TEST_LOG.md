# TEST_LOG

## 2026-12-28 · [structured_output.py](structured_output.py)

**PASS** — Sent a JSON schema with reasoning disabled. Validated the movie and stopped on malformed content. A simulated HTTP 400 stopped each mode. Used intercepted SDK requests in development and demo. No live requests.

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [basic.py](basic.py) | PASS | `sarvam-105b` | All four modes sent a single story prompt with reasoning effort set to none. |
| [reasoning_agent.py](reasoning_agent.py) | PASS | `sarvam-105b` | The streamed puzzle request used high reasoning effort. |
| [string_model.py](string_model.py) | PASS | `gemma4` | The shorthand resolved to the expected model and streamed the answer. |
| [tool_use.py](tool_use.py) | PASS | `sarvam-105b` | A simulated tool request called the local weather function and sent its sample result back. A skipped tool and a refused request surfaced. |

---

Verified against the live Sarvam API on 2026-11-18 with a standard Token Factory
key.

### basic.py

**Status:** PASS

**Description:** Sync, sync + streaming, async, and async + streaming runs with `sarvam-105b` and `reasoning_effort="none"`.

**Result:** All four variants returned responses (95s total).

---

### string_model.py

**Status:** PASS

**Description:** Agent created with `model="sarvam:gemma4"`.

**Result:** String syntax resolved to `Sarvam` and returned a response in 4.9s.

---

### structured_output.py

**Status:** PASS

**Description:** `output_schema=MovieScript` with `sarvam-105b` and `reasoning_effort="none"`, prompted with "Write a movie script set in New York."

**Result:** Returned a populated `MovieScript` in 3.4s.

---

### reasoning_agent.py

**Status:** PASS

**Description:** Logic puzzle with `reasoning_effort="high"` and `show_full_reasoning=True`.

**Result:** Returned a step-by-step solution with reasoning in 17.1s.

---

### tool_use.py

**Status:** PASS

**Description:** Local `get_weather` function with `sarvam-105b` at the default reasoning effort.

**Result:** Called the local tool and answered in 2.4s.

---

### test_sarvam.py

**Status:** PASS

**Description:** `pytest libs/agno/tests/unit/models/sarvam/` covers defaults, env-key loading, the missing-key error, client params, `reasoning_effort` passthrough, string resolution, dict round trips, and the `/v1` base URL override.

**Result:** 9 tests passed.
