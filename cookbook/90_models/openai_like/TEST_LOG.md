# TEST_LOG

## 2026-12-28 · Custom role mapping

**PASS** — [custom_role_map.py](custom_role_map.py) stopped without a key. With a fixture key, it mapped the developer message to a system message on the Mistral endpoint and surfaced a simulated provider error. Used intercepted requests in development and demo. No live service calls.

## 2026-12-24 · Offline request checks

**Status:** PASS in development and demo environments.

**Description:** Imported the scripts from empty directories without credentials or local writes. Ran the examples with the OpenAI SDK and intercepted requests before transmission.

**Result:** Verified the endpoint, model and response handling with simulated replies. No server was started or model downloaded. Live model access and answer quality remain unverified.

- [chat_completions.py](chat_completions.py) sent the supplied model ID and messages to Together’s Chat Completions endpoint. Missing and empty values for the key or model ID stopped before any request.
- [open_responses.py](open_responses.py) sent input to the local Ollama Responses endpoint with `store=False` and no `previous_response_id`. The client sent only the local placeholder key. Both examples printed the simulated text.
