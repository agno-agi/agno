# Llmman test log

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported the scripts from empty directories without credentials or local writes. Ran the examples with the OpenAI SDK and intercepted requests before transmission.

**Result:** Verified the endpoint, model and response handling with simulated replies. No server was started or model downloaded. Live model access and answer quality remain unverified.

- [basic.py](basic.py) sent the same prompt twice to the local URL, first buffered and then streamed.
- [structured_output.py](structured_output.py) requested JSON Schema and checked the type. Invalid JSON and HTTP 400 surfaced errors.
- [tool_use.py](tool_use.py) limited news search to three results. Returned a simulated article to the model. The script raised an error when the model skipped search.

## 24 December 2026

Ran the [three commands](README.md#run-the-examples) twice in the demo environment with network sockets blocked. The SDK sent requests to an intercepted transport. The model server and external search service were not used.

### basic.py

**PASS offline** Verified the model ID and local endpoint, a complete answer and a second streaming request with simulated events.

### tool_use.py

**PASS offline** The model fixture selected the news tool. The stubbed search received a three-result limit and the next model request included its article. A reply that skipped the tool raised the expected error.

### structured_output.py

**PASS offline** The SDK requested JSON Schema. The printed JSON matched the movie fixture. An invalid response failed validation.

## Earlier checks

**Environment:** Windows 11, Python 3.12, `llmman serve qwen3:0.6b-q4_K_M` on `127.0.0.1:17434`.

### basic.py

**Status:** PASS

**Description:** Sync and streaming responses to "Share a 2 sentence horror story". Confirms the bare
model reference passed to `Llmman(id=...)` resolves against the running server.

**Result:** Both runs returned a completed response. The model emits a thinking block before the
answer, which renders as a separate panel. Sync 3.6s, streaming 1.5s.

---

### tool_use.py

**Status:** PASS

**Description:** Agent with `WebSearchTools()` answering "Whats happening in France?". Exercises tool
calling through llmman's OpenAI-compatible endpoint.

**Result:** The model selected `search_news(query=whats happening in France)` and summarised the
results into a numbered list. Tool calling works on a 0.6B model. Response 11.8s.

---

### structured_output.py

**Status:** PASS

**Description:** Agent with `output_schema=MovieScript` prompted with "New York". Exercises the
`supports_json_schema_outputs = True` path.

**Result:** Returned a fully populated `MovieScript` — every field set, `characters` a list of two
names, `storyline` three sentences. The json_schema flag is correct for this provider.

---

### Notes

On a cp1252 console, examples whose output contains non-cp1252 characters die with
`UnicodeEncodeError` in rich's legacy Windows renderer. Not a provider issue — set
`PYTHONIOENCODING=utf-8` when running the cookbook on Windows.

A `retry.py` example was dropped from this cookbook: it used a deliberately wrong model id to trigger
retries, but llmman treats an unknown id as a request to pull it and returns a normal 200 completion
whose content is the pull error, so no exception is raised and the retry path is never entered.

---

### Unit tests

`libs/agno/tests/unit/models/llmman_model/` — 2 passed.

## 2026-12-24 · Offline checks

`python cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/90_models/llmman --recursive` passed. Ruff and mypy passed for the examples below.

A Python 3.12 check used `runpy.run_path` to import each file and execute its main block. Imports made no requests. The check constructed real agents and models, blocked network access, and substituted responses, storage and downloads. Live model output and external services remain unverified.

| Example | Status | Offline result |
| --- | --- | --- |
| `structured_output.py` | PASS | A typed sample movie script printed as JSON. |
