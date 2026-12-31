# TEST_LOG

## 2026-12-24 · Hugging Face examples

**Status:** PASS for offline checks in development and demo.

**Description:** Imported every script below in an empty directory without credentials, output or working-directory files. Exercised the [README](README.md) entry points with real adapters, test credentials and intercepted requests. No gateway, external service or search engine was contacted.

**Result:** The two installed huggingface_hub versions, 2.8.0 in development and 1.29.0 in demo, prepared requests for GPT-OSS with the fixture bearer token and parsed simulated replies. Neither made a network request.

- [basic.py](basic.py) Sync and async calls, each with and without streaming, made one request per invocation.
- [tool_use.py](tool_use.py) Both sync modes offered only web search. The tool requested up to three results and sent the fixture result back to the model. In a separate test, both tool calls in a single response or streamed delta reached the follow-up request.
- [llama_essay_writer.py](llama_essay_writer.py) Verified the 300-word instruction and 4,096-token budget in a streaming request.
- [retry.py](retry.py) Verified the supplied model ID and three configured retries or none. The first success used one request.

## 2026-12-24 · Offline provider examples

Imported each script without credentials and ran it twice with fixtures in both Python environments. No live requests. The installed Hugging Face SDK parsed simulated replies, including streamed chunks.

| Script | Status | Observed offline |
| --- | --- | --- |
| [basic.py](basic.py) | PASS | The Hugging Face client handled sync and async replies with and without streaming. |
| [llama_essay_writer.py](llama_essay_writer.py) | PASS | The Hugging Face client streamed the essay fixture with the configured token budget. |

### 2026-12-24 · `retry.py`

**PASS** for [offline retry checks](../TEST_LOG.md). Import made no request. HTTP 400 and 404 stopped immediately, transient failures recovered, and repeated 503s exhausted three retries. The check used the provider model class with simulated responses. No live calls.

## 2026-12-24 · Offline script checks

[Import and execution checks](../TEST_LOG.md) intercepted the calls before any external request. The provider model class was available. Live behavior remains unverified.

| Script | Status | Observed offline |
| --- | --- | --- |
| `llama_essay_writer.py` | PASS | Captured one prompt with the configured model. |

### 2026-12-24 · [retry.py](retry.py) with a model ID

**Status:** PASS (offline)

**Description:** Imported the script and checked the command line in isolated development and demo interpreters. Both environments loaded the provider adapter.

**Result:** A first-attempt success and terminal 400 and 404 errors each made one invocation. A 429 and 503 recovered on the third attempt. Four 503s exhausted the retry budget with simulated waits of one, two and four seconds. With `--no-retries`, the first 503 propagated. No provider or server was contacted.
