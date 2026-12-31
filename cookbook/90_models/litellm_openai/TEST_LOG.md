# TEST_LOG

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported each script without credentials. Imports wrote no files and printed nothing. Intercepted SDK requests before transmission and returned simulated responses. Development checks used the demo LiteLLM package. No proxy was started.

**Result:** Checked the loopback proxy endpoint, model IDs and response handling. Live access, pricing, model availability and answer quality remain unverified.

- [basic.py](basic.py) sent one request per invocation with streaming on and off.
- [tool_use.py](tool_use.py) streamed a tool call and returned simulated search results to the model.
- [audio_input_agent.py](audio_input_agent.py) serialized placeholder bytes for the audio route. No recording was read or played.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The OpenAI client serialized requests and received simulated HTTP responses. Development checks supplied stand-ins for the missing LiteLLM SDK imports. No proxy was started.

| Script | Status | Observed offline |
| --- | --- | --- |
| [tool_use.py](tool_use.py) | PASS | The OpenAI client sent the search request and tool output to the loopback proxy address. |

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `tool_use.py` | PASS | Captured one prompt with the configured model. |

## 2026-12-24 · Media and files

[Offline checks](../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `audio_input_agent.py` | PASS | Checked audio bytes in the agent input. |

## 2026-12-24 · Local sample and upload checks

Each script imported without side effects and ran twice in isolated development and demo environments. Network calls and media reads were blocked. Only placeholder bytes and simulated model replies were used. The demo interpreter loaded the provider adapter. The development interpreter used a stand-in for the missing SDK. No live provider or model availability checks were made.

| File | Status | Observation |
| --- | --- | --- |
| [audio_input_agent.py](audio_input_agent.py) | PASS (offline) | Placeholder bytes matched the sample path. |
