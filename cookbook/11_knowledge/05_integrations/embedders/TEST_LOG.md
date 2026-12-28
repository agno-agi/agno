# Embedding model checks

## 28 December 2026 · Provider entry points

### All 17 embedding examples

**Status:** PASS (offline)

**Description:** Run each script with synthetic vectors. Check both the local client and server branches of `vllm_embedder.py`. Send empty responses to the 16 examples using provider stand-ins.

**Result:** Each example displayed the expected dimensions. Empty results stopped the corresponding examples. The OpenAI example used fixed embeddings and real in-memory Qdrant search to retrieve the fox sentence. These checks did not exercise provider authentication, SDK compatibility, model downloads or hardware.

25 December 2026 · Development and demo environments · Offline

Ran each linked script with `python cookbook/11_knowledge/05_integrations/embedders/<filename>` from the repository root. Provider requests used HTTP or SDK fixtures. FastEmbed, Sentence Transformers, Voyage AI and vLLM used substitute packages. No live credentials, model downloads, model quality or hosted model availability were tested.

### [aws_bedrock_embedder.py](aws_bedrock_embedder.py)

**Status:** PASS · offline

**Result:** The stubbed Bedrock invocation received separate search document and query modes.

### [azure_openai_embedder.py](azure_openai_embedder.py)

**Status:** PASS · offline

**Result:** The Azure SDK sent the request to the configured deployment and decoded 1,536 values.

### [cohere_embedder.py](cohere_embedder.py)

**Status:** PASS · offline

**Result:** The two client calls selected search_document and search_query.

### [fireworks_embedder.py](fireworks_embedder.py)

**Status:** PASS · offline

**Result:** The OpenAI-compatible request returned 768 values.

### [gemini_embedder.py](gemini_embedder.py)

**Status:** PASS · offline

**Result:** The two retrieval tasks produced normalized vectors with cosine similarity 1.0. Empty output stopped before comparison.

### [huggingface_embedder.py](huggingface_embedder.py)

**Status:** PASS · offline

**Result:** The inference client received the passage and query prefixes.

### [jina_embedder.py](jina_embedder.py)

**Status:** PASS · offline

**Result:** The POST requests specified retrieval.passage and retrieval.query.

### [langdb_embedder.py](langdb_embedder.py)

**Status:** PASS · offline

**Result:** The SDK returned a 1,536-value vector for the sample project.

### [mistral_embedder.py](mistral_embedder.py)

**Status:** PASS · offline

**Result:** The Mistral SDK decoded a 1,024-value embedding.

### [nebius_embedder.py](nebius_embedder.py)

**Status:** PASS · offline

**Result:** The configured width matched the first vector. An eight-value response triggered a mismatch error.

### [ollama_embedder.py](ollama_embedder.py)

**Status:** PASS · offline

**Result:** The local client read the sample vector and rejected an empty result.

### [openai_embedder.py](openai_embedder.py)

**Status:** PASS · offline

**Result:** Two launches each indexed two documents in a fresh in-memory Qdrant collection. The fox ranked ahead of the resting cat.

### [fastembed_embedder.py](fastembed_embedder.py)

**Status:** PASS · offline

**Result:** A substitute for TextEmbedding returned a 384-value vector.

### [sentence_transformer_embedder.py](sentence_transformer_embedder.py)

**Status:** PASS · offline

**Result:** The substitute encoder received the MiniLM model ID and returned 384 values.

### [together_embedder.py](together_embedder.py)

**Status:** PASS · offline

**Result:** The OpenAI-compatible response contained 1,024 values.

### [vllm_embedder.py](vllm_embedder.py)

**Status:** PASS · offline

**Result:** A substitute local pooling client and an intercepted server request each returned 384 values.

### [voyageai_embedder.py](voyageai_embedder.py)

**Status:** PASS · offline

**Result:** A substitute Voyage client received distinct document and query modes.
