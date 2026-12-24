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
uv pip install -U "anthropic[vertex]" ddgs duckdb agno
```

### 5. Run basic Agent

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

- DuckDuckGo Search

```shell
python cookbook/90_models/vertexai/claude/tool_use.py
```

### 7. Run Agent that returns structured output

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

### 12. Run Agent with Thinking enabled

```shell
python cookbook/90_models/vertexai/claude/thinking.py
```

### 13. Adaptive Thinking with `output_config`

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
