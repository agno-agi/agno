# Ollama Responses

Run Ollama 0.13.3 or later with its OpenAI-compatible Responses endpoint. Leave `OLLAMA_API_KEY` unset for local use. Setting it can route requests to Ollama Cloud and incur charges.

```sh
uv pip install agno ollama openai
ollama pull gpt-oss:20b
python cookbook/90_models/ollama/responses/structured_output.py
```

The agent prints a typed movie script as JSON. Change the setting and compare the result with the [native Chat example](../chat/structured_output.py).
