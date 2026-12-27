# Agent knowledge

Compare when agents retrieve documents, how they filter results and what the model receives.

From the repository root, run `./scripts/demo_setup.sh` and set `OPENAI_API_KEY`. OpenAI model and embedding requests can incur charges. Each LanceDB example builds a temporary index from the text in the file and removes it on exit.

```bash
uv pip install --python .venvs/demo/bin/python openai lancedb pyarrow pyyaml
```

## Search two articles locally

[Custom Retriever](custom_retriever.py) · The retriever prints article titles as it searches. Look for Python Basics. Try Rust, then a language missing from the list. The example uses no embedding service or vector database.

```bash
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/custom_retriever.py
```

## Compare two ways to retrieve the same recipe

[Agentic RAG](agentic_rag.py) gives the agent a search tool. [Traditional RAG](traditional_rag.py) attaches the recipe to the first request and disables the tool.

```bash
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/agentic_rag.py
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/traditional_rag.py
```

Look for **Coconut soup** and the instruction to add lime juice off the heat. Try a greeting and see whether the first agent still calls the tool. To connect your own data source, see [Custom retriever](custom_retriever.py).

## Filter results and inspect references

[Knowledge filters](knowledge_filters.py) tags both soups with a cuisine and records the available keys in an in-memory content catalog. The fixed filter should return tom kha gai. The second agent can select `italian` to find minestrone. Change the second prompt to Thai and compare.

[References format](references_format.py) prints the YAML the search tool returns to the model. Change `references_format` to `"json"` to compare the two formats.

```bash
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/knowledge_filters.py
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/references_format.py
```

## Rerank candidates with Cohere

Set `CO_API_KEY` for these two examples. Cohere requests can incur charges. Check the log for reranking errors because the adapter can return the original candidates if a request fails.

```bash
uv pip install --python .venvs/demo/bin/python cohere
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/agentic_rag_with_reranking.py
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/agentic_rag_with_reasoning.py
```

- [Reranking](agentic_rag_with_reranking.py) uses OpenAI embeddings. Cohere selects one of three support articles. Look for a 20-minute password reset window. Ask about an export instead.
- [Reasoning](agentic_rag_with_reasoning.py) uses Cohere for embeddings and reranking. The agent checks two launch requirements with `ReasoningTools`. Look for the missing second approval, then add it to the prompt and rerun.

## Try multilingual retrieval

Set `OPENAI_API_KEY` for the paid answer. Sentence Transformers downloads the multilingual MiniLM embedder and BAAI reranker on first use. The models remain in your local cache and can require several gigabytes of storage and memory. Each run builds a temporary LanceDB table and removes it on exit.

```bash
uv pip install --python .venvs/demo/bin/python lancedb pyarrow sentence-transformers numpy openai
.venvs/demo/bin/python cookbook/02_agents/06_knowledge/rag_custom_embeddings.py
```

[Custom embeddings](rag_custom_embeddings.py) searches ten notes across five languages. Look for quotes mentioning aloe vera and chamomile. Change the question to ask which makeup trends recur across languages. Give each new note a distinct name so indexing it keeps the other notes.
