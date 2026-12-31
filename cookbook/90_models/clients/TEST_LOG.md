# TEST_LOG

## 2026-12-28 · Provider guide

**PASS** — [http_client_caching.py](http_client_caching.py) sent two requests with the same service header and distinct UUIDs. Each ID appeared in the request and response traces. The trace omitted the credential. Used installed or locally cached SDKs with simulated requests in development and demo. No live services.

## 2026-12-24 · Custom HTTP client

**Offline** · Ran the [client example](README.md) with simulated HTTP responses through the OpenAI SDK. Import made no request. No live calls.

| Script | Status | Observed offline |
| --- | --- | --- |
| `http_client_caching.py` | PASS | Two requests used one transport and service header with distinct IDs. Both response hooks printed the matching ID. The client closed and no key appeared in the trace. An HTTP 400 stopped the run before the second prompt. |
