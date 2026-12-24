# Anthropic Claude

[Models overview](https://docs.anthropic.com/claude/docs/models-overview)

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Set your `ANTHROPIC_API_KEY`

```shell
export ANTHROPIC_API_KEY=xxx
```

### 3. Install libraries

```shell
uv pip install -U anthropic ddgs duckdb yfinance agno
```

### 4. Run basic Agent

```shell
python cookbook/90_models/anthropic/basic.py
```

### 5. Run Agent with Tools

- DuckDuckGo Search

```shell
python cookbook/90_models/anthropic/tool_use.py
```

### 6. Run Agent that returns structured output

```shell
python cookbook/90_models/anthropic/structured_output.py
```

### 7. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/anthropic/db.py
```

### 8. Run Agent that uses knowledge

Set `AZURE_EMBEDDER_OPENAI_API_KEY`, `AZURE_EMBEDDER_OPENAI_ENDPOINT` and `AZURE_EMBEDDER_DEPLOYMENT` for an Azure OpenAI deployment of `text-embedding-3-small`. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/anthropic/knowledge.py
```

### 9. Run Agent that uses memory

The agent uses saved preferences from one session in another. Memories and summaries can trigger extra model calls. The temporary SQLite database is removed when the script exits.

```shell
uv pip install sqlalchemy
python cookbook/90_models/anthropic/memory.py
```

### 10. Read an image

The URL example asks Claude for two clues to the identity of a bridge. Compare that with [the local receipt examples](../README.md#compare-local-files-and-uploads). Each request sends the image to Anthropic and can incur charges.

```shell
python cookbook/90_models/anthropic/image_input_url.py
```

### 11. Run Agent with Thinking enabled

```shell
python cookbook/90_models/anthropic/thinking.py
```

### 12. Run Agent with Interleaved Thinking

```shell
python cookbook/90_models/anthropic/financial_analyst_thinking.py
```

### 13. Adaptive Thinking with `output_config`

For Claude 4.6 models that support adaptive thinking, use `output_config` to control thinking depth via the `effort` parameter. Keep `thinking` and `output_config` as separate top-level parameters:

```shell
python cookbook/90_models/anthropic/adaptive_thinking.py
```

```python
from agno.models.anthropic import Claude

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

## Read a Markdown itinerary

With `ANTHROPIC_API_KEY` set, this paid request sends the [workshop itinerary](../../99_docs/sample_files/itinerary.md) as Markdown. Check that the answer gives the meeting time and the interval before the return train. Try asking which day the workshop takes place.

```shell
python cookbook/90_models/anthropic/markdown_input.py
```
