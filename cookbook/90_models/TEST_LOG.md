# TEST_LOG

## 2026-12-24 · Retry checks

**PASS** for offline checks on 38 `retry.py` scripts and `openai/chat/with_retries.py`. No live provider requests.

- `python -m pytest -q -p no:cacheprovider libs/agno/tests/unit/models/test_retry_error_classification.py` passed all 50 tests.
- Ruff, mypy and the cookbook pattern checker passed for the 39 scripts.
- A network-blocked Python check imported each script with `runpy.run_path` and then ran its main block with `Agent.print_response` intercepted. Only the main block submitted a prompt. The check used a substitute model class for 10 providers with unavailable SDKs, identified in the per-folder logs.
- The actual Agno retry loop ran against simulated responses with sleep intercepted. Each script passed five cases. Immediate success, HTTP 400 and HTTP 404 each took one attempt. HTTP 429 followed by HTTP 503 recovered on the third attempt after delays of one and two seconds. Four consecutive HTTP 503 errors exhausted the retries after delays of one, two and four seconds.

These checks cover Agno's retry policy. Provider error mapping, authentication, SDK retries and live responses remain unverified.
