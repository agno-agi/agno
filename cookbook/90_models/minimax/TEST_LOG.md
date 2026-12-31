# TEST_LOG

Tests run against the MiniMax OpenAI-compatible endpoint
(`https://api.minimax.io/v1`) with `MINIMAX_API_KEY` set. Default model id
is `MiniMax-M3`.

### basic.py

**Status:** PASS

**Description:** Sync and sync+streaming invocations of `MiniMax-M3`. Tests
that thinking is rendered in the Thinking panel and the final answer alone
in the Response panel.

**Result:** Both modes return a 2-sentence horror story. Thinking panel
contains the reasoning trace; Response panel contains only the answer (no
raw `<think>` tags). MiniMax-M3 streams reasoning over **two channels**
simultaneously — a structured `reasoning_content` field plus inline
`<think>...</think>` tags in the content stream. The `MiniMax` model class
overrides `invoke_stream`/`ainvoke_stream` to strip the inline tags
(stateful filter, handles tags split across chunks); the structured field
drives the Thinking panel.

---

### structured_output.py

**Status:** PASS

**Description:** Pydantic-shaped output (`MovieScript`, six fields including
a list) via `use_json_mode=True`.

**Result:** `MiniMax-M3` returned a valid `MovieScript` instance with all
six fields populated (setting / ending / genre / name / characters /
storyline). MiniMax does not implement OpenAI-style native
`response_format`/`json_schema` (`supports_native_structured_outputs =
False`), so structured output is driven through JSON mode rather than the
strict-schema path.

---

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. Both environments loaded the provider adapter. Intercepted SDK requests in the demo environment confirmed plain text with thinking disabled. A simulated HTTP 404 propagated.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.

## 2026-12-24 · Provider guide checks

**PASS offline** in development and demo environments. Each file imported in a fresh process without credentials or optional model packages. Available `--help` commands also ran. Real Agno adapters and OpenAI clients used simulated HTTP responses with network access blocked. No live provider, model availability or answer quality checks.

| Script | Status | Observation |
| --- | --- | --- |
| `basic.py` | PASS | Checked the selected model, endpoint and one request in each sync, async and streaming combination. |
| `tool_use.py` | PASS | Checked thinking disabled on both requests, one web search and a follow-up containing the fixture result. |
| `structured_output.py` | PASS | Checked plain text and JSON object mode with thinking disabled. Both accepted a complete pitch and rejected missing fields. Live JSON mode support remains unverified. |
