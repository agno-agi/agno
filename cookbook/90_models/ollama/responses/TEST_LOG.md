# TEST_LOG

## 2026-12-24 · Local model examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported every listed script in an empty directory without credentials. No requests, output or working-directory files on import. Ran the main blocks with test credentials and intercepted HTTP requests. No local model server, hosted service or external tool was contacted.

**Result:**

- `basic.py` selected one mode per invocation across sync, async and both streaming options. Cloud mode required a key. Verified local, custom and cloud URLs, the mutually exclusive flags and the absence of the cloud credential on local and custom requests.
- `tool_use.py` sent the DuckDuckGo fixture result back to the model in both regular and streaming modes.
- `structured_output.py` parsed a typed movie script and rejected malformed output and a simulated request failure.

Requests used `/v1/responses` without stored conversations or previous response IDs. OpenAI SDK 3.76.1 in development and 3.6.0 in demo. The Ollama SDK came from the local wheel cache (0.6.5).

## 2026-12-24 · Offline checks

`python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/90_models/ollama --recursive` passed. Ruff and mypy passed for the examples below.

A Python 3.12 check used `runpy.run_path` to import each file and execute its main block. Imports made no requests. The check constructed real agents and models, blocked network access, and substituted responses, storage and downloads. Live model output and external services remain unverified.

| Example | Status | Offline result |
| --- | --- | --- |
| `structured_output.py` | PASS | A typed sample movie script printed as JSON. |

### 2026-12-24 · [structured_output.py](structured_output.py) validation

**Status:** PASS (offline)

**Description:** Imported the script and used scripted replies in isolated development and demo interpreters. The optional SDK was unavailable. A stand-in model exercised the Agno and script logic.

**Result:** A valid movie script printed as JSON. Incomplete fields and simulated model failures raised errors. Live model access and provider behavior remain unverified.
