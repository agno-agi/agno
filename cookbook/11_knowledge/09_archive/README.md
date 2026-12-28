# Archive

These examples record earlier APIs and provider configurations. Some execute code on import, send data to external services or change database contents. Review a file and its configuration before running it.

Start with the [current examples](../README.md) for a runnable lesson. For local or server-based vLLM embeddings, try [the current vLLM example](../05_integrations/embedders/vllm_embedder.py). The older vLLM examples below also demonstrate batching and insertion into PgVector.

## Quick Reference

| Folder | What's Inside | Files |
|--------|---------------|-------|
| [readers](./readers/) | Per-format readers, loading from path/URL/topic/YouTube, batching | 33 |
| [chunking](./chunking/) | Every chunking strategy: fixed, recursive, semantic, document, code, CSV, markdown | 14 |
| [embedders](./embedders/) | Per-provider embedders: OpenAI, Cohere, Gemini, Mistral, Ollama, HuggingFace, etc. | 19 |
| [vector_dbs](./vector_dbs/) | Per-database examples: PgVector, Qdrant, Chroma, Lance, Milvus, Pinecone, Redis, etc. | 49 |
| [filters](./filters/) | Filtering, agentic filtering, per-DB filters, include/exclude, knowledge instructions | 23 |
| [search_type](./search_type/) | Vector, keyword, and hybrid search | 3 |
| [cloud](./cloud/) | S3, GCS, Azure Blob, SharePoint, GitHub, AgentOS cloud | 6 |
| [custom_retriever](./custom_retriever/) | Custom retrieval functions, async, team retriever, KnowledgeTools | 5 |
| [lifecycle](./lifecycle/) | Remove content, remove vectors, skip-if-exists, contents DB tracking | 4 |
| [protocol](./protocol/) | KnowledgeProtocol: file system implementation | 1 |
| [os](./os/) | AgentOS with multiple knowledge instances | 1 |
