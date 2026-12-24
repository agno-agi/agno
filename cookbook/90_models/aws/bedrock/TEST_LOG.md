# TEST_LOG

## 2026-12-24 · Offline script checks

[Import and execution checks](../../TEST_LOG.md) intercepted the calls before any external request. The optional SDK was unavailable, so a substitute model class captured the options. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `structured_output.py` | PASS | Validated a sample movie script against the output schema. |

## 2026-12-24 · Media and files

[Offline checks](../../TEST_LOG.md) imported each script and ran its main block with network access blocked. A stand-in replaced the unavailable provider SDK. Live service behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `image_agent_bytes.py` | PASS | Checked image bytes in the agent input. |
| `pdf_agent_bytes.py` | PASS | Checked PDF bytes in the agent input. |
