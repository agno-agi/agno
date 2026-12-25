# TEST_LOG

## Offline checks on 25 December 2026

Both development and demo imported the scripts in empty directories without credentials and ran them against simulated responses. The requests used synthetic credentials and intercepted SDK traffic. Network access was blocked. Each example also surfaced a simulated HTTP error. No live service, billing or model behavior was verified.

| Example | Status | Observation |
| --- | --- | --- |
| [basic.py](basic.py) | PASS | Class and string selection both reached the same Responses endpoint and model. Checked sync, async and both streaming combinations. |
| [fallback.py](fallback.py) | PASS | Checked the ordered candidate list without a single model field, 30-second provider timeout, team metadata and response stream. Actual provider failover remains untested. |
| [tool_use.py](tool_use.py) | PASS | All four modes used the Responses endpoint. A simulated search returned its result to the model. |

---

Run against the live Router API on 2026-08-19 with `.venvs/demo/bin/python`.

### basic.py

**Status:** PASS

**Description:** Sync, sync streaming, async and async streaming runs on `gpt-5.6-luna`, half of
them through the `RampRouter(...)` constructor and half through the `"ramp:gpt-5.6-luna"` model
string.

**Result:** All four runs returned a two sentence horror story. The model string resolved to
`RampRouter` through the provider registry.

---

### tool_use.py

**Status:** PASS

**Description:** Four runs with `WebSearchTools()` on `gpt-5.6-luna`, covering sync, sync
streaming, async and async streaming.

**Result:** All four called `search_news` and answered from the results. Two of the four runs
logged `No results found.` from the search tool before retrying with a different query; no model
errors.

An earlier revision failed all four with `Item 'fc_...' of type 'function_call' was provided
without its required 'reasoning' item: 'rs_...'`. Reasoning models bind the call to the reasoning
item that preceded it by item id, and Agno does not carry that item across turns, so `RampRouter`
now replays function calls without their `id`. `call_id`, which pairs the call with its output,
is untouched.

---

### structured_output.py

**Status:** PASS

**Description:** `output_schema=MovieScript` on `gpt-5.6-luna`, through the native structured
output path.

**Result:** Returned a fully populated `MovieScript`. The same schema also round-tripped on
`claude-haiku-4-5`, so structured output is not specific to the OpenAI backing.

---

### fallback.py

**Status:** PASS

**Description:** `models=[...]` across three candidates instead of a single `id`, with
`provider_timeout` and `metadata` set.

**Result:** Streamed a haiku. Router selected a candidate and served it; `model` was omitted from
the request body, which is what `models` requires.

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.
