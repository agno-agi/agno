# RAG integrations

## Compare two ways to retrieve a recipe

Ask when to add lime juice to galangal soup. Both modes in [recipe_search.py](recipe_search.py) use the same two sample recipes and the same model. Compare the printed search queries.

Run from the repository root in an activated environment with `OPENAI_API_KEY` set. OpenAI receives recipe text and questions for embeddings and generation. Charges can apply.

```bash
uv pip install -e libs/agno openai lancedb pyarrow
python cookbook/11_knowledge/05_integrations/rag/recipe_search.py
python cookbook/11_knowledge/05_integrations/rag/recipe_search.py --traditional
```

The first run gives the agent a search tool. Its query may differ from the question. The second run retrieves with the original question before calling the model and disables the tool. Look for the instruction to take the soup off the heat first. The script withholds the answer if it has no retrieved passages.

LanceDB uses vector search in a temporary directory. To compare hybrid search on PgVector, use a dedicated development PostgreSQL instance on port 5532. If you need one, run `./cookbook/scripts/run_pgvector.sh` once with Docker. The script creates a container and a persistent volume.

```bash
uv pip install -e libs/agno openai sqlalchemy pgvector 'psycopg[binary]'
python cookbook/11_knowledge/05_integrations/rag/recipe_search.py --pgvector
python cookbook/11_knowledge/05_integrations/rag/recipe_search.py --pgvector --traditional
```

PgVector can create the `ai` schema and enable the `vector` extension. Each run prints a fresh table name and attempts to drop only that table on exit. A forced stop can leave the table behind.

To use a local cookbook instead of the sample recipes, install `pypdf` and add `--pdf recipes.pdf` with a file you can share. Use a text PDF that covers the question. The answer depends on the supplied recipes.

## Other integrations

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

## Rerank hybrid results for Claude

[agentic_rag_cohere.py](agentic_rag_cohere.py) uses three short definitions. Set `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `COHERE_API_KEY`. The script sends the text to paid services for reasoning, embeddings and reranking. It keeps LanceDB in a temporary directory.

```bash
uv pip install anthropic cohere lancedb openai pyarrow
python cookbook/11_knowledge/05_integrations/rag/agentic_rag_cohere.py
```

Look for the source name and answer. Change the question to ask how teams differ from workflows. With one result the answer may lack part of the comparison. Try `max_results=2`.
