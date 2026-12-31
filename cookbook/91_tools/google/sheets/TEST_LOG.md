# Test Log

## 28 December 2026 · Catalog paths

**PASS** Imported the following scripts with network access blocked and API keys unset in development and demo Python. Checked the guide links and command paths. No live services were tested.

[class_sample.py](class_sample.py).

## Sheets examples

Ran each command in development and demo with isolated data and network access blocked. Scripted OpenAI responses and synthetic Google SDK results exercised the real Agno code. The development environment used the optional Google packages from demo. All imports were quiet and required no credentials. Checked the default, declined and confirmed cases for each write mode. Only confirmed runs issued simulated write requests. No real authorization, external calls or account changes.

### action_tracker.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/sheets/action_tracker.py` with fixtures. Extract commitments from meeting notes and preview a new action tracker.

**Result:** Validated the source range, new spreadsheet ID and RAW cell updates. Declining or omitting confirmation performed no writes.

---

### sales_pipeline.py

**Status:** PASS (offline, 25 December 2026)

**Description:** Ran `python cookbook/91_tools/google/sheets/sales_pipeline.py` with fixtures. Estimate weighted pipeline from deal names, stages, amounts and probabilities.

**Result:** Checked the explicit range and the typed forecast, including stage counts. No accuracy assessment of model arithmetic.

---
