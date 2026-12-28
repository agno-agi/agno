# Anthropic Claude Vertex AI

[Models overview](https://cloud.google.com/vertex-ai/generative-ai/docs/partner-models/claude)

Run from the repository root with access to Claude on Vertex AI. Choose a project and a supported region. Requests, including cache writes and reads, can incur charges.

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your environment variables

```shell
export ANTHROPIC_VERTEX_PROJECT_ID=your-project-id
export CLOUD_ML_REGION=your-region
```

### 3. Authenticate your CLI

```shell
gcloud auth application-default login
```

### 4. Install libraries

```shell
uv pip install -U "anthropic[vertex]" ddgs filetype agno
```

### 5. Write a two-sentence mystery

Add `--stream` to see the answer arrive or `--async` to use the async client. You can combine these flags. The search example accepts the same options.

```shell
python cookbook/90_models/vertexai/claude/basic.py
```

### Compare timeouts and prompt caching

These examples use Claude Sonnet 4.6. The timeout script sets a five-second SDK timeout. Retries can increase total elapsed time. Try a larger value and compare. The cache script sends the cookbook README and style guide as a shared system prompt in two calls. Review both files for local edits before sharing. Compare the reported cache write and read tokens. A cache hit depends on the exact prefix, its length and the lifetime of the entry.

```shell
python cookbook/90_models/vertexai/claude/basic_with_timeout.py
python cookbook/90_models/vertexai/claude/prompt_caching.py
```

### 6. Run Agent with Tools

Ask Claude to search for rail news. Queries go to external providers. Check each source and try another country.

```shell
python cookbook/90_models/vertexai/claude/tool_use.py
```

### 7. Validate a movie script

The default run prints JSON for a New York mystery. Add `--stream` to watch agent events for a London mystery. Agno validates one complete response in either mode.

```shell
python cookbook/90_models/vertexai/claude/structured_output.py
```

### 8. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/vertexai/claude/db.py
```

### 9. Run Agent that uses knowledge

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/vertexai/claude/knowledge.py
```

### 10. Run Agent that uses memory

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy
python cookbook/90_models/vertexai/claude/memory.py
```

### 11. Identify a bridge

The script downloads a public Wikimedia Commons photo and sends the image to Claude Sonnet 4.6. Check the two visual clues. To compare landmarks, use another public image you can share.

```shell
python cookbook/90_models/vertexai/claude/image_input_url.py
```

To look up news about the bridge, install `httpx` and run [image_search.py](image_search.py). Claude can send queries to external search providers. Check the date and source of the report. Add `--bytes` to fetch the image explicitly before handing it to Agno.

```shell
python cookbook/90_models/vertexai/claude/image_search.py --bytes
```

[image_input_bytes.py](image_input_bytes.py) uses no search tool. Review the [sample receipt](../../../11_knowledge/assets/restaurant_invoice.jpeg) before sending it to Claude. Check the total against the image.

### 12. Send a PDF to Claude

Install `httpx` to fetch a public recipe PDF. Vertex receives the document bytes. Compare the ingredient quantities with the recipe.

```shell
python cookbook/90_models/vertexai/claude/pdf_input_url.py
```

Review the [sample CV](../../../11_knowledge/assets/cv_1.pdf) before running [pdf_input_local.py](pdf_input_local.py) or [pdf_input_bytes.py](pdf_input_bytes.py). Both send the CV to Vertex AI. Compare passing a path with reading the bytes first.

### 13. Set a thinking budget

Use Sonnet 4.5 for a fixed budget of 1,024 tokens. This script and the next one send one prompt. Add `--stream` to either command to see text as it arrives. Confirm support for each model in your chosen project and region.

```shell
python cookbook/90_models/vertexai/claude/thinking.py
```

### 14. Adaptive Thinking with `output_config`

For Claude 4.6 VertexAI models that support adaptive thinking, use `output_config` to control thinking depth via the `effort` parameter:

```shell
python cookbook/90_models/vertexai/claude/adaptive_thinking.py
```

```python
from agno.models.vertexai.claude import Claude

model = Claude(
    id="claude-sonnet-4-6",
    max_tokens=4096,
    thinking={"type": "adaptive"},
    output_config={"effort": "high"},
)
```

**Valid effort values:**
- `"low"` - Most efficient, significant token savings
- `"medium"` - Balanced approach with moderate savings
- `"high"` - Default, high capability for complex reasoning
- `"max"` - Absolute maximum capability (Opus 4.6 only)

## Request a Claude beta on Vertex AI

Check that your Vertex project and region support Claude Sonnet 4.6 and the beta you want to try. Each command makes a separate request.

```bash
python cookbook/90_models/vertexai/claude/betas.py
python cookbook/90_models/vertexai/claude/betas.py --without-beta
```

Check the list of requested betas above the hike recommendation. [betas.py](betas.py) asks for the context management beta by default. The list shows what the client requested. A short prompt alone does not demonstrate a context edit. To see how edits are configured, see the [Anthropic example](../../anthropic/betas.py).
