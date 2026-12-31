# scorers test log

## 28 December 2026

### tool_results.py

**Status:** PASS (offline)

**Description:** Compared the live tool result and its JSON replay using the scripted model.

**Result:** Invalid and failed results did not pass the schema checks. The async JSON result passed. The live provider example was only imported.

---

## 2026-12-24 · Offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [tool_results.py](tool_results.py)

**PASS** Real local tools produced the live, replay and explicit-schema verdicts. Only the JSON example passed replay with a schema. The edited result failed and asynchronous JSON passed.

### [live_scorers.py](live_scorers.py)

**PASS** The typed tool ran. A fixture judge rejected the altered claim while the citation check continued to pass.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

### cookbook/20_evals/01_scorers/tool_results.py

**Status:** PASS

**Description:** Ran five scenarios in both sync and async mode with scripted provider responses and real tool execution. Checked JSON replay, edited result text, output, citations and custom scoring.

**Result:** All ten runs matched expectations. Each invalid payload emitted the expected schema warning. Only JSON text passed replay with the explicit schema.

---

### cookbook/20_evals/01_scorers/live_scorers.py

**Status:** PASS

**Description:** Ran an OpenAIResponses agent with a typed refund tool and scored the response against a fixed reference.

**Result:** All five checks passed for 30 days. The numeric judge gave 9/10. The altered 60-day claim retained valid citation formatting and failed grounding as expected.

---

### cookbook/20_evals/01_scorers/tool_results.py

**Status:** PASS

**Description:** Repeated the offline checks after moving the validation verdict into function execution.

**Result:** Both execution paths preserved live scoring, edited-result rejection and JSON replay behavior. Plain tools still returned their original text.

---
