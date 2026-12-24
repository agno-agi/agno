# RAG Integrations

Examples for third-party RAG and retrieval-stack integrations.

## Files

- [`agentic_rag_infinity_reranker.py`](./agentic_rag_infinity_reranker.py): Agentic RAG with Infinity reranker.
- [`agentic_rag_with_lightrag.py`](./agentic_rag_with_lightrag.py): Agentic RAG with LightRAG.
- [`local_rag_langchain_qdrant.py`](./local_rag_langchain_qdrant.py): Local RAG with LangChain + Qdrant.
- [`local_rag_langchain_pixeltable.py`](./local_rag_langchain_pixeltable.py): Local RAG with LangChain + Pixeltable.

## Setup

- **Infinity** requires `infinity-client`, `lancedb`, `pyarrow`, `openai` and
  `OPENAI_API_KEY`. Serve `BAAI/bge-reranker-base` at `localhost:7997`.
  Look for reranking scores before the agent answers. The script uses a
  temporary LanceDB directory. OpenAI embeddings and generation can incur charges.
- **LightRAG** requires a development server on `localhost:9621` and
  `OPENAI_API_KEY` for the answering agent. Set `LIGHTRAG_API_KEY` if required.
  Run with `--upload` once. Check the server for `coffee.md`, then run without
  the flag to query. The server retains the document and graph. Both the
  server's configured models and the agent may incur charges.
- **LangChain with Qdrant** uses `langchain-community`, `langchain-qdrant`,
  `langchain-text-splitters`, `fastembed`, `qdrant-client`, `ollama` and `openai`.
  Start Ollama and pull `qwen2.5:latest`. The first run downloads an embedding
  model. The collection lives in memory and the model stays cached on disk.
- **LangChain with Pixeltable** needs `langchain-pixeltable`, `langchain-huggingface`,
  `langchain-text-splitters`, `sentence-transformers`, `ollama` and `openai`.
  Embeddings run locally. Both LangChain examples use Agno's Ollama integration,
  which imports the OpenAI package even without an OpenAI key.

The Pixeltable example creates a fresh `agno_rag/docs_<id>` table for each run
and attempts to remove it afterward. The `agno_rag` directory and downloaded
embedding model stay on disk. With no Ollama server running, the script prints retrieved
passages and skips generating the answer. To see an answer, start Ollama
and pull `qwen2.5:latest` before running the script. The first run downloads
`sentence-transformers/all-MiniLM-L6-v2` for local embeddings.

## Run

```bash
.venv/bin/python cookbook/11_knowledge/05_integrations/rag/local_rag_langchain_qdrant.py
.venv/bin/python cookbook/11_knowledge/05_integrations/rag/local_rag_langchain_pixeltable.py
```
