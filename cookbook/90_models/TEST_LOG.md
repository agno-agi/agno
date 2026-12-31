# Model provider test log

## 2026-12-28 · OpenAI catalog

**PASS** — After merging the duplicate first request and service tier scripts, checked all 579 Python files for import behavior, formatting and cookbook patterns. All 29 former Chat paths have explicit destinations. See the [OpenAI test log](openai/TEST_LOG.md) for the offline runs.

## 2026-12-28 · Provider catalog

**PASS** — Checked the links in all 60 [catalog entries](README.md#providers), including the first script in each of the 59 runnable folders. The Vercel entry points to an archive. Checked local README links and script paths throughout the chapter.

Before merging the two duplicate OpenAI scripts, all 581 Python files passed the cookbook pattern checker and imported without a model request in both development and demo. Imports used temporary working directories and blocked network access. This checks setup only. It does not execute each example.

For offline runs with simulated provider replies, see [OpenAI](openai/TEST_LOG.md), [HTTP clients](clients/TEST_LOG.md), [Google](google/TEST_LOG.md), [Groq](groq/TEST_LOG.md), [Mistral](mistral/TEST_LOG.md), [Azure](azure/TEST_LOG.md), [IBM](ibm/TEST_LOG.md), [Vertex AI](vertexai/TEST_LOG.md), [OpenRouter](openrouter/TEST_LOG.md), [FlexAI](flexai/TEST_LOG.md) and [Y-API](yapi/TEST_LOG.md). Live model access and response quality remain unverified.

## 2026-12-24 · Retry checks

**PASS** for offline checks on 38 `retry.py` scripts and `openai/responses/with_retries.py`. No live provider requests.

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

## 2026-12-24 · Media and files

**PASS** for 81 scripts in 22 folders. The per-folder logs list the scripts and dependencies. No provider requests, downloads, media generation or playback took place.

- Ruff lint, import sorting, formatting, mypy, Python 3.9 syntax parsing and the cookbook pattern checker passed. All 81 model IDs matched their original scripts.
- A network-blocked Python 3.12 check ran `runpy.run_path` from temporary working directories. Imports triggered no requests. Main blocks submitted 94 prompts to intercepted agent methods. Real provider model classes were available for 53 scripts. The remaining 28 used stand-ins.
- Request formatting checks covered 17 Gemini examples, 13 Claude examples, four OpenAI Responses examples and 11 OpenAI-compatible examples. Shared formatters also checked two MP3 and two PDF inputs for LiteLLM. URL examples used sample data or inspected the URL.
- Nine examples carried prior answers into follow-up prompts with a local model. Two research scripts saved simulated reports in temporary directories. Search tools and S3 signing used stand-ins.
- Simulated cleanup removed six explicit uploads and four search stores. Another 24 checks covered nine request errors, four processing failures, four timeouts, three indexing failures, a partial store setup and three empty media responses. Output file tests used fake bytes and intercepted writes.
- All 41 selected model unit tests passed with network access blocked.

```bash
python -m pytest -q -p no:cacheprovider \
  libs/agno/tests/unit/models/openai/test_openai_responses_input_file.py \
  libs/agno/tests/unit/models/google/test_gemini.py::TestFormatFileForMessage \
  libs/agno/tests/unit/models/google/test_gemini.py::TestFileSearchStoreCreate \
  libs/agno/tests/unit/models/google/test_gemini.py::TestFileSearchStoreUpload \
  libs/agno/tests/unit/models/google/test_gemini.py::TestFileSearchToolWiring
```

Live model availability, URL reachability, response quality, caching, actual uploads and remote cleanup remain unverified.

## 2026-12-24 · Import safety and reruns

**PASS** for `anthropic/markdown_input.py`, `dashscope/knowledge_tools.py`, `meta/llama/async_knowledge.py`, `google/gemini/file_upload_with_cache.py` and `google/gemini_interactions/deep_research_file_search.py`.

- Each script passed Ruff lint, import sorting, formatting, mypy, Python 3.9 syntax parsing and the cookbook pattern checker. The expanded checker flagged 11 import-time calls in the prior versions of these five files and zero in the updated scripts.
- A Python 3.12 check blocked outbound network access and ran `runpy.run_path` from temporary working directories. Imports made no requests. Direct runs covered two successes per script and 15 failure cases across the five scripts.
- The checks used real local LanceDB indexes with synthetic embeddings and a Llama stand-in. Six temporary indexes were removed. Claude formatted the Markdown input. Both Gemini examples built requests with simulated service responses. The tests verified polling limits, cleanup order and handling of error results.
- All 24 selected Deep Research tests passed with the network blocked.

```bash
python -m pytest -q -p no:cacheprovider \
  libs/agno/tests/unit/models/google/test_gemini_interactions.py::TestDeepResearchAgentPath \
  libs/agno/tests/unit/models/google/test_gemini_interactions.py::TestAgentBackgroundPolling
```

No uploads, downloads, paid requests or external writes took place. Live model quality, indexing, cache availability, background behavior and remote deletion remain unverified.

## 2026-12-24 · Import and provider checks

**PASS** for offline checks on 23 scripts in 15 provider folders. The per-folder logs identify each example. No live model responses, network access, web searches, downloads, media generation or playback were involved.

- Python 3.9 syntax, Ruff lint, import sorting, formatting, mypy and the cookbook pattern checker passed.
- A Python 3.12 check used `runpy.run_path` from temporary working directories. Imports made no requests and wrote no files. A successful run of each script exercised 40 simulated model invocations, including calls after local tool results. Real provider classes were available for 21 scripts. Both Meta examples used a substitute.
- The checks injected 23 request failures, three missing media results and an invalid JSON object. Five other checks covered two alias overrides, the one-hour cache configuration, absent context edits and absent search metrics.
- Real local tools covered seat lookups, room capacity, multiplication and SQL on an in-memory DuckDB connection. Media checks used sentinel bytes and intercepted conversion and writes. Both LiteLLM model IDs resolved to OpenAI with the installed SDK's local routing data.
- All 110 selected unit tests passed with the network blocked.

```shell
python -m pytest -q -p no:cacheprovider \
  libs/agno/tests/unit/models/azure/test_openai_responses.py \
  libs/agno/tests/unit/models/openai/test_openai_responses_chaining.py::test_storage_and_chaining_on_wire \
  libs/agno/tests/unit/models/openrouter_model/test_openrouter_image_generation.py \
  libs/agno/tests/unit/models/tuning_engines/test_tuning_engines.py \
  libs/agno/tests/unit/models/google/test_gemini.py \
  -k "not test_gemini or test_parallel_search"
```

Model access, output modalities, provider caching and context edits, real token usage and external tool results remain unverified.
