# Model guide checks

## 2026-12-24

Both development and demo environments ran these commands from isolated working directories. Imports used no credentials and left each directory empty. The installed clients serialized requests to an in-process HTTP fixture. No live provider requests or model availability checks.

### [claude_response_cache.py](claude_response_cache.py)

**PASS offline** · `python cookbook/99_docs/models/claude_response_cache.py`

Two identical agent runs produced the same text and one Anthropic request. A temporary cache entry appeared before the second call. Repeating the script started with an empty cache. HTTP 400 stopped the script before a second call. The directory was removed after success and failure.

### [mercury_output_modes.py](mercury_output_modes.py)

**PASS offline** · `python cookbook/99_docs/models/mercury_output_modes.py` with and without `--schema`

The OpenAI client addressed the Inception endpoint. The default request sent `json_object`. The flag sent `json_schema` with all four fields. Both modes printed the validated fixture on two runs and stopped on missing fields and HTTP 400. Native schema support depends on the endpoint.
