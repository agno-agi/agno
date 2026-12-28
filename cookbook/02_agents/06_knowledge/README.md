# Agent knowledge

## Try the retriever without a model

Run from the repository root in an activated environment. [Search the reading list](custom_retriever.py) directly before giving the same function to an agent. This step needs no model key, embedding service or vector database.

```bash
uv pip install -e libs/agno
python cookbook/02_agents/06_knowledge/custom_retriever.py --search Python
```

Look for **Python Basics** and a tip about list comprehensions. Try `--search Rust` to find a different article or `--search Ruby` to see an empty result.

## Let the agent choose a search query

Set `OPENAI_API_KEY` for the remaining examples. OpenAI receives the question and retrieved text. Model and embedding calls can incur charges.

```bash
uv pip install openai
python cookbook/02_agents/06_knowledge/custom_retriever.py
```

The agent can now call `find_articles` through its knowledge search tool. Compare the printed matches with the article it cites.

## Compare two ways to retrieve the same recipe

The examples below build a temporary LanceDB index from sample text and remove it on exit. [Agentic RAG](agentic_rag.py) gives the agent a search tool. [Traditional RAG](traditional_rag.py) attaches the recipe to the first request and disables the tool.

```bash
uv pip install lancedb pyarrow pyyaml
python cookbook/02_agents/06_knowledge/agentic_rag.py
python cookbook/02_agents/06_knowledge/traditional_rag.py
```

Look for **Coconut soup** and the instruction to add lime juice off the heat. Try a greeting and see whether the first agent still calls the tool.

## Filter results and inspect references

[Knowledge filters](knowledge_filters.py) tags both soups with a cuisine and records the available keys in an in-memory content catalog. The fixed filter should return tom kha gai. The second agent can set a filter with key `cuisine` and value `italian` to find minestrone. Change the second prompt to Thai and compare.

[References format](references_format.py) prints the YAML the search tool returns to the model. Change `references_format` to `"json"` to compare the two formats.

```bash
python cookbook/02_agents/06_knowledge/knowledge_filters.py
python cookbook/02_agents/06_knowledge/references_format.py
```

## Rerank candidates with Cohere

Set `CO_API_KEY` for these two examples. Cohere requests can incur charges. Check the log for reranking errors because the adapter can return the original candidates if a request fails.

```bash
uv pip install cohere
python cookbook/02_agents/06_knowledge/agentic_rag_with_reranking.py
python cookbook/02_agents/06_knowledge/agentic_rag_with_reasoning.py
```

- [Reranking](agentic_rag_with_reranking.py) uses OpenAI embeddings. Cohere selects one of three support articles. Look for a 20-minute password reset window. Ask about an export instead.
- [Reasoning](agentic_rag_with_reasoning.py) uses Cohere for embeddings and reranking. The agent checks two launch requirements with `ReasoningTools`. Look for the missing second approval, then add it to the prompt and rerun.

## Try multilingual retrieval

Sentence Transformers downloads the multilingual MiniLM embedder and BAAI reranker on first use. The models remain in your local cache and can require several gigabytes of storage and memory.

```bash
uv pip install lancedb pyarrow sentence-transformers numpy
python cookbook/02_agents/06_knowledge/rag_custom_embeddings.py
```

[Custom embeddings](rag_custom_embeddings.py) searches ten notes across five languages. Look for quotes mentioning aloe vera and chamomile. Change the question to ask which makeup trends recur across languages. Give each new note a distinct name so indexing it keeps the other notes.
