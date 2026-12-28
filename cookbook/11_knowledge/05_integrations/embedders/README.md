# Embedding models

Choose one provider. Each script embeds the same sentence so you can compare vector dimensions. Some providers distinguish the text you index from the query used to find it. Those examples print both lengths.

Hosted models send the sample text to a provider and can incur charges. Use a development key with access to the selected model. Local models may download weights on first use. No example needs a persistent vector database.

## Run one example

From the repository root with the demo environment activated, try FastEmbed locally.

```bash
uv pip install fastembed
python cookbook/11_knowledge/05_integrations/embedders/fastembed_embedder.py
```

Look for five sample values and a vector length of 384. Change the sentence and compare the values. To try another provider, install the packages in its row alongside Agno, configure the listed settings and substitute the filename in the command.

| Example | Packages | Setup |
| --- | --- | --- |
| [aws_bedrock_embedder.py](aws_bedrock_embedder.py) | `boto3` | AWS credentials, Bedrock access and `AWS_REGION` |
| [azure_openai_embedder.py](azure_openai_embedder.py) | `openai` | `AZURE_EMBEDDER_OPENAI_API_KEY`, `AZURE_EMBEDDER_OPENAI_ENDPOINT`, `AZURE_EMBEDDER_DEPLOYMENT` |
| [cohere_embedder.py](cohere_embedder.py) | `cohere` | `CO_API_KEY` |
| [fireworks_embedder.py](fireworks_embedder.py) | `openai` | `FIREWORKS_API_KEY` |
| [gemini_embedder.py](gemini_embedder.py) | `google-genai` | `GOOGLE_API_KEY` |
| [huggingface_embedder.py](huggingface_embedder.py) | `huggingface-hub` | `HUGGINGFACE_API_KEY` |
| [jina_embedder.py](jina_embedder.py) | `aiohttp requests` | `JINA_API_KEY` |
| [langdb_embedder.py](langdb_embedder.py) | `openai` | `LANGDB_API_KEY`, `LANGDB_PROJECT_ID` |
| [mistral_embedder.py](mistral_embedder.py) | `mistralai` | `MISTRAL_API_KEY` |
| [nebius_embedder.py](nebius_embedder.py) | `openai` | `NEBIUS_API_KEY`, `NEBIUS_EMBEDDING_MODEL`, `NEBIUS_EMBEDDING_DIMENSIONS` |
| [ollama_embedder.py](ollama_embedder.py) | `ollama` | Run `ollama pull mxbai-embed-large` and start Ollama. |
| [openai_embedder.py](openai_embedder.py) | `openai qdrant-client` | `OPENAI_API_KEY` |
| [fastembed_embedder.py](fastembed_embedder.py) | `fastembed` | Local model download |
| [sentence_transformer_embedder.py](sentence_transformer_embedder.py) | `sentence-transformers` | Local model download |
| [together_embedder.py](together_embedder.py) | `openai` | `TOGETHER_API_KEY` |
| [vllm_embedder.py](vllm_embedder.py) | `vllm openai` | Supported hardware for local mode, or a running server and optional `VLLM_API_KEY` |
| [voyageai_embedder.py](voyageai_embedder.py) | `voyageai` | `VOYAGE_API_KEY` |

## What to compare

- With Gemini, change the question and watch the cosine similarity after normalization.
- With OpenAI, the script also embeds two documents and a question. It uses four embedding requests in total. Look for the jumping fox ahead of the sleeping cat. The in-memory Qdrant collection closes when the example finishes.
- With Azure, point the deployment at the same model as the script. With Nebius, set the model ID and vector width together.
- With vLLM, use `--server` to connect to an existing server at `http://localhost:8000/v1` serving `sentence-transformers/all-MiniLM-L6-v2`. The adapter imports vLLM in both modes.

## Compare the two vLLM modes

Run [vllm_embedder.py](vllm_embedder.py) on a machine with vLLM installed and compatible hardware, or pass `--server` to use a running OpenAI-compatible embeddings server. Both paths use `sentence-transformers/all-MiniLM-L6-v2`. For server mode, serve that model at `http://localhost:8000/v1`.

```bash
python cookbook/11_knowledge/05_integrations/embedders/vllm_embedder.py --server
```

Look for the first five values and a vector length of 384. Check the model name and endpoint if the server returns a different length.
