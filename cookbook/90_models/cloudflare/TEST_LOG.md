# TEST_LOG

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported each script without credentials. Imports wrote no files and printed nothing. Intercepted SDK requests before transmission and returned simulated responses.

**Result:** Checked the Cloudflare compatibility endpoint, model IDs and response handling. Live access, pricing, model availability and answer quality remain unverified.

- [basic.py](basic.py) sent one request per invocation with all four combinations of sync, async and streaming.
- [tool_use.py](tool_use.py) handled a tool call in all four modes and returned simulated search results to the model.
- [switch_model.py](switch_model.py) sent one request for each route on the default and a custom gateway. All three Gemma forms selected the same model.
- [structured_output.py](structured_output.py) parsed valid movie data and surfaced invalid responses.

## Earlier live runs

Tests were run against the Cloudflare AI Gateway OpenAI-compatible `/compat`
endpoint with `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`. Several Workers AI
models were tried per example; the cookbooks ship with the best
price-to-performance choice for each task.

### basic.py

**Status:** PASS

**Description:** Runs the default Workers AI chat model (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`) through sync, sync+streaming, async, and async+streaming.

**Result:** All four invocation modes return a 2-sentence horror story. No errors.

---

### switch_model.py

**Status:** PASS

**Description:** Demonstrates the `@cf/...` catalog-binding normalization, the `Cloudflare(id=...)` constructor form, the `"cloudflare:..."` model-string shorthand, and a second Workers AI model.

**Result:** Both the default model and the alternate (`@cf/google/gemma-4-26b-a4b-it`) respond. The string-shorthand path normalizes correctly to `workers-ai/@cf/...`.

---

### tool_use.py

**Status:** PASS

**Description:** Web search via `WebSearchTools`. Tested several function-calling-capable Workers AI models.

**Result:** Settled on `@cf/zai-org/glm-4.7-flash` — clean tool-call cycle and a usable answer. Some other function-calling models (notably the larger MoE variants) either looped on the tool call or returned an empty assistant turn after the tool result; GLM 4.7 Flash hit the right cost/reliability balance.

---

### structured_output.py

**Status:** PASS

**Description:** Pydantic-shaped output (`MovieScript`, six fields including a list) via `use_json_mode=True` and via native structured outputs (no json mode).

**Result:** Settled on `@cf/google/gemma-4-26b-a4b-it` — reliable in **both** modes (json mode and native structured outputs). Workers AI does not enforce strict `response_format`/`json_schema` server-side, so model capability matters more than the flag. Other function-calling-capable models behaved unevenly: `granite-4.0-h-micro` worked in json mode but not native; `gpt-oss-20b` worked native but not json; `gpt-oss-120b`, `llama-4-scout-17b-16e-instruct`, and `llama-3.3-70b-instruct-fp8-fast` failed both. Gemma 4 was the price-to-performance winner that handled both code paths cleanly.

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script for both output modes. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed JSON object and JSON Schema formats. A simulated HTTP 404 propagated.

**Result:** Validated JSON mode and structured output. Incomplete fields and simulated failures on either request raised errors. Live model access and provider behavior remain unverified.
