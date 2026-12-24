# vLLM Cookbook

Run a local vLLM server and connect to its OpenAI-compatible endpoint from an Agno agent. Check the [server requirements](https://docs.vllm.ai/en/stable/getting_started/installation/) for your hardware. Use a separate client terminal and run the Python examples from the Agno repository root.

## Setup

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Install vLLM package

```shell
uv pip install agno openai vllm ddgs
```

### 3. Serve a model (this downloads the model to your local machine the first time you run it)

```shell
vllm serve Qwen/Qwen2.5-7B-Instruct --host 127.0.0.1 --port 8000 \
    --enable-auto-tool-choice \
    --tool-call-parser hermes \
    --dtype float16 \
    --max-model-len 8192 \
    --gpu-memory-utilization 0.9
```

## Ask Qwen for a story or use a tool

Use the Qwen server above with automatic tool choice and the Hermes parser. In a second terminal, point the client at that local server. The placeholder key is for the local server without authentication.

```shell
uv pip install -U agno openai ddgs
export VLLM_BASE_URL="http://127.0.0.1:8000/v1"
export VLLM_API_KEY="vllm-local"
```

Run the [basic example](basic.py) to see a two-sentence mystery. Remove `--stream` to wait for the full reply or add `--async` to use the async client.

```sh
python cookbook/90_models/vllm/basic.py --stream
```

Run the [tool example](tool_use.py) from the repository root. It can send queries to public search services. Look for a Python version, release date and announcement URL. Check the date against the link.

```shell
python cookbook/90_models/vllm/tool_use.py
```

The default streams one answer. Append `--async` for the asynchronous client or `--no-stream` for a complete response. Combine both flags to wait for the async answer.

To try a specific source, [Hacker News](hacker_news.py) reads public headlines through the Hacker News API. Check which stories mention AI and follow the links. There may be no matches.

```sh
python cookbook/90_models/vllm/hacker_news.py
```

## Using vLLM for Embeddings (Local Mode)

vLLM embedders can load and run embedding models locally without requiring a server.

### Setup for Local Embeddings

1. **Install vLLM** (if not already installed):
   ```bash
   uv pip install vllm
   ```

2. **Choose an embedding model**:

   Recommended models:
   - `intfloat/e5-mistral-7b-instruct` (4096 dimensions, 7B parameters)
   - `BAAI/bge-large-en-v1.5` (1024 dimensions, 335M parameters)
   - `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, 22M parameters)

3. **GPU Requirements**:
   - e5-mistral-7b-instruct: ~14GB VRAM
   - bge-large: ~2GB VRAM
   - all-MiniLM-L6-v2: ~500MB VRAM

4. **Usage**:
   ```python
   from agno.knowledge.embedder.vllm import VLLMEmbedder

   # Local mode (no server needed)
   embedder = VLLMEmbedder(
       id="intfloat/e5-mistral-7b-instruct",
       dimensions=4096
   )

   # Get embeddings
   embedding = embedder.get_embedding("Hello world")
   print(f"Embedding dimension: {len(embedding)}")
   ```

5. **Examples**:
   - Basic usage: `cookbook/11_knowledge/09_archive/embedders/vllm_embedder_local.py`
   - With batching: `cookbook/11_knowledge/09_archive/embedders/vllm_embedder_remote.py`

### Local vs Remote Mode

**Local Mode** (no server):
- Use `VLLMEmbedder(id="model-name")`
- Model loads directly into GPU/CPU
- No `base_url` needed
- Best for: Development, single-machine deployment

**Remote Mode** (requires server):
- Use `VLLMEmbedder(base_url="http://localhost:8000/v1")`
- Connects to running vLLM server
- Best for: Production, shared infrastructure

### Performance Tips

- Enable batching for multiple embeddings:
  ```python
  embedder = VLLMEmbedder(
      id="intfloat/e5-mistral-7b-instruct",
      enable_batch=True,
      batch_size=32  # Adjust based on GPU memory
  )
  ```

- Use smaller models for faster inference if precision isn't critical
- For CPU-only: Use smaller models (bge-small, MiniLM)

## Examples

Set `VLLM_API_KEY` in the shell where you run the examples. For a local server without authentication, a placeholder such as `local` works. The default endpoint is `http://localhost:8000/v1/`. Set `VLLM_BASE_URL` to use another endpoint.

```shell
python cookbook/90_models/vllm/basic.py
python cookbook/90_models/vllm/structured_output.py
```

The second example prints a movie script as JSON. Change the story idea to try a different plot.

[Code generation](code_generation.py) uses a separate DeepSeek Coder server. See [Generate a Python function](#generate-a-python-function) below.

[Chat history](db.py) recalls a workshop room in the same session. [Memory](memory.py) saves a lunch preference for a second session. Both use the Qwen model served above and remove their temporary SQLite databases on exit. Enable tool calling for memory.

```shell
uv pip install sqlalchemy
python cookbook/90_models/vllm/db.py
python cookbook/90_models/vllm/memory.py
```

[Retry](retry.py) takes the served model ID. Run `python cookbook/90_models/vllm/retry.py Qwen/Qwen2.5-7B-Instruct`. The script disables SDK retries. Add `--no-retries` to disable Agno’s retries.

### Generate a Python function

Run this server on a host supported by vLLM. The first launch may download the weights. This example uses a separate local port to avoid conflicts with the Qwen server.

```sh
vllm serve deepseek-ai/deepseek-coder-6.7b-instruct --host 127.0.0.1 --port 8001
```

In a second terminal, keep the Python environment active. Use the placeholder key only for a local server without authentication.

```sh
VLLM_API_KEY=local VLLM_BASE_URL=http://127.0.0.1:8001/v1 python cookbook/90_models/vllm/code_generation.py
```

The script only prints the proposed function. Check the first two values and look for 55 at index ten. Try requesting a recursive implementation and compare the memory requirements.

### Embeddings

- [vllm_embedder_local.py](../../11_knowledge/09_archive/embedders/vllm_embedder_local.py) - Local embeddings
- [vllm_embedder_remote.py](../../11_knowledge/09_archive/embedders/vllm_embedder_remote.py) - Remote embeddings
