# LiteLLM Cookbooks

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Export your API key

For OpenAI models, set `OPENAI_API_KEY` and leave `LITELLM_API_KEY` unset. Agno passes `LITELLM_API_KEY` to every provider when set. Calls can incur charges.

```shell
export OPENAI_API_KEY="your-api-key"
```

### 3. Install libraries

```shell
uv pip install -U litellm openai agno
```

### 4. Run an agent

Stream a short story. The `openai/` prefix tells LiteLLM which provider to use.

```shell
python cookbook/90_models/litellm/basic_gpt.py
```

For `basic.py`, set `HUGGINGFACE_API_KEY` to a token with inference access to GPT-OSS and leave `LITELLM_API_KEY` unset. Compare the same book prompt across four requests with and without streaming, first synchronously and then asynchronously.

```shell
python cookbook/90_models/litellm/basic.py
```

### 5. Compare tool calls

Ask the same question in sync, streaming and async modes. The model calls a local function to look up a ticket price. Change the price and check the total for three tickets.

```shell
python cookbook/90_models/litellm/tool_use.py
```

### 6. Compare structured output modes

Both requests use the same movie script schema. The first requests a JSON object. The second sends the Pydantic schema to LiteLLM. Choose a model that supports both modes.

```shell
python cookbook/90_models/litellm/structured_output.py
```

### 7. Inspect messages in memory

The story continues in a second turn. Compare the two printed conversation histories. Closing the script discards the session.

```shell
python cookbook/90_models/litellm/memory.py
```

### 8. Run Agent that uses storage

Use a temporary SQLite database to keep a workshop conversation together. Change the room in the first prompt and check the answer to the second.

```shell
uv pip install sqlalchemy
python cookbook/90_models/litellm/db.py
```

### 9. Run Agent that uses knowledge

Set `OPENAI_API_KEY` for the OpenAI embedder. Embedding and model requests can incur charges. The script indexes a short curry recipe in a temporary LanceDB folder. Change the cooking time and check the answer.

```shell
uv pip install lancedb openai
python cookbook/90_models/litellm/knowledge.py
```

### 10. Run Agent that analyzes images

- Read the sample receipt by file path.

```shell
python cookbook/90_models/litellm/image_agent.py
```

- Compare the total with the same image sent as raw bytes.

```shell
python cookbook/90_models/litellm/image_agent_bytes.py
```

### 11. Run Agent that analyzes audio

```shell
python cookbook/90_models/litellm/audio_input_agent.py
```

### 12. Run Agent that processes PDF files

- Local PDF file

```shell
python cookbook/90_models/litellm/pdf_input_local.py
```

- The URL example downloads a public recipe PDF once and sends it to the model. The second request can send the PDF again in the history. Check the ingredients against the shopping list.

```shell
python cookbook/90_models/litellm/pdf_input_url.py
```

- PDF from bytes

```shell
python cookbook/90_models/litellm/pdf_input_bytes.py
```

### 13. Compare history and metrics

Use `OPENAI_API_KEY` for both examples. Each can make multiple paid requests. The first script prints the messages saved in memory across two turns. Change the missing object in the story and check the continuation.

```shell
python cookbook/90_models/litellm/memory.py
```

The second script uses a local tool to check available seats. Compare the tokens for the tool request and the answer with the run total.

```shell
python cookbook/90_models/litellm/metrics.py
```

### 14. Compare decimals with DeepSeek

Set `DEEPSEEK_API_KEY` and leave `LITELLM_API_KEY` unset. The SDK routes this request directly to DeepSeek V4 Flash. Look for an explanation of why 9.90 is greater than 9.11. Reasoning events appear if the provider returns them.

```shell
python cookbook/90_models/litellm/reasoning_agent.py
```
