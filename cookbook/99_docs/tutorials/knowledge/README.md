# Knowledge agents

Use Python 3.12 in a virtual environment at the Agno repository root. Set `OPENAI_API_KEY`. OpenAI receives the indexed text and questions. Embeddings and responses can incur charges.

```bash
uv pip install -e 'libs/agno[openai,os,sqlite,chromadb,markdown,mcp]'
python cookbook/99_docs/tutorials/knowledge/knowledge_agent.py
```

[Search a handbook](knowledge_agent.py) stores a sample travel policy in `tmp/knowledge_tutorial/handbook`. Look for the search query and both cases requiring VP approval. Run it twice to see that the policy stays at one chunk. Try asking about a $1,999 domestic trip.

## Serve a product guide

[Product Agent](product_agent.py) loads [Linear's cycles guide](https://linear.app/docs/use-cycles.md) into a separate Chroma index. SQLite stores content metadata, history and traces. Both stores persist in `tmp/knowledge_tutorial/product`. Use public demo material only.

Set `OS_SECURITY_KEY` to a fresh private demo secret in the server and client environments. This shared key grants broad access. Keep it out of source files and use only a local client you trust. Run the loader once and repeat when the guide changes.

```bash
python cookbook/99_docs/tutorials/knowledge/product_agent.py load
python cookbook/99_docs/tutorials/knowledge/product_agent.py api
```

In another terminal, send this request. Change the message and repeat with the same session ID to ask a follow-up.

```bash
curl --fail-with-body http://127.0.0.1:7777/agents/product-agent/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=How do I enable two-week cycles in Linear?' \
  -F 'user_id=demo-user' -F 'session_id=product-questions' -F 'stream=false'
```

Stop the API with Ctrl+C. To serve the same agent over both HTTP and MCP, use the same directory and key.

```bash
python cookbook/99_docs/tutorials/knowledge/product_agent.py mcp
```

Connect a trusted local Streamable HTTP client to `http://127.0.0.1:7777/mcp` with the bearer key. List tools and invoke `ask_product_agent` with a `message` about cycles. Look for a source link. Stop with Ctrl+C. Before deploying, configure scoped credentials and user isolation.
