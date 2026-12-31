# TEST_LOG

## 2026-12-28 · [structured_output.py](structured_output.py)

**PASS** — Sent low reasoning effort in both modes. Verified one request each for the default JSON schema and the optional JSON object. Both validated a movie and rejected malformed data. A simulated HTTP 400 stopped each mode. Used intercepted SDK requests in development and demo. No live requests.

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. The upload and file extraction responses were simulated. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [structured_output.py](structured_output.py) | PASS | `kimi-k3` | Low reasoning effort in both requests. The first used `json_schema`, the second used `json_object`. Both displayed the sample movie name. |
| [basic.py](basic.py) | PASS | `kimi-k3` | Full and streamed answers used low reasoning effort. |
| [file_input.py](file_input.py) | PASS | `kimi-k3` | Uploaded the in-memory text fixture once. Retrieved extracted text on both turns and checked the displayed file ID. Refused uploads and chat requests surfaced. |
| [reasoning_effort.py](reasoning_effort.py) | PASS | `kimi-k3` | The selected low, high or maximum effort reached K3. An invalid level stopped before any request. |
| [thinking_mode.py](thinking_mode.py) | PASS | `kimi-k2.6` | The default request omitted thinking. On and off sent distinct settings. An invalid value stopped before any request. |

---

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses.

| Script | Status | Observed offline |
| --- | --- | --- |
| [tool_use.py](tool_use.py) | PASS | Verified low effort, tool results and retained reasoning on the next request. |

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |
