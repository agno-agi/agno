# Custom HTTP client

Pass one `httpx.Client` to OpenAI Responses. The agent reuses it for two headings. Both requests include the same service header and get different request IDs. Match each status code to the ID printed before the request.

Install the dependencies and set `OPENAI_API_KEY`. Each run makes two paid model requests.

```shell
uv pip install agno openai httpx
python cookbook/90_models/clients/http_client_caching.py
```

Try adding another display topic. The client closes when the script leaves the `with` block. Keep authorization headers and request bodies out of the trace.
