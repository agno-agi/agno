# TEST_LOG

## 2026-12-24 · Retry checks

**PASS** for offline checks on 38 `retry.py` scripts and `openai/chat/with_retries.py`. No live provider requests.

- `python -m pytest -q -p no:cacheprovider libs/agno/tests/unit/models/test_retry_error_classification.py` passed all 50 tests.
- Ruff, mypy and the cookbook pattern checker passed for the 39 scripts.
- A network-blocked Python check imported each script with `runpy.run_path` and then ran its main block with `Agent.print_response` intercepted. Only the main block submitted a prompt. The check used a substitute model class for 10 providers with unavailable SDKs, identified in the per-folder logs.
- The actual Agno retry loop ran against simulated responses with sleep intercepted. Each script passed five cases. Immediate success, HTTP 400 and HTTP 404 each took one attempt. HTTP 429 followed by HTTP 503 recovered on the third attempt after delays of one and two seconds. Four consecutive HTTP 503 errors exhausted the retries after delays of one, two and four seconds.

These checks cover Agno's retry policy. Provider error mapping, authentication, SDK retries and live responses remain unverified.

## 2026-12-24 · Structured output and direct responses

**PASS** for 37 structured-output scripts and 48 direct-response scripts. The per-folder results identify the scripts and dependencies checked.

- Ruff lint and formatting, mypy and the cookbook pattern checker passed on the 85 changed Python files.
- A Python 3.12 check used `runpy.run_path` for both an import and a main-block run with outbound network access blocked. Import issued zero prompts. The main blocks issued 96 agent or team calls, matching the original scripts. The check intercepted responses before model or tool execution.
- In 48 calls with a schema, a sample object passed Pydantic validation and a JSON round trip. The OpenAI Responses example produced three distinct request formats. The Gemini search examples built provider requests with a web search or sample data store.
- The provider model class was available for 58 scripts. For 27 scripts with unavailable SDKs, a substitute model captured the settings. The service account loader used a fixture. Live provider responses, external tools, credentials and billing were outside these checks.

## 2026-12-24 · Temporary storage and retrieval

**PASS** for 49 scripts, each run twice with outbound network access blocked. The folder logs identify the scripts. Live chat, embeddings, image interpretation, PDF downloads and external search remain unverified.

- All 49 passed Python 3.9 compilation, the cookbook pattern checker, Ruff lint and format checks and mypy. Each example's README command points to an existing file.
- A Python 3.12 check used `runpy.run_path` to import each example and run its main block twice. The Agno agent processed 156 turns in 98 runs. Each run used a distinct temporary directory that was removed on exit.
- Thirty scripts used real SQLite storage. Twenty used real LanceDB insertion and retrieval. The Gemini storage and memory example used both and exercised the recipe search tool.
- The check substituted model responses, memory extraction, summary generation and embeddings. It used the installed model classes for construction in 24 examples and substitutes for 25 with unavailable provider SDKs. All original model IDs were retained.
