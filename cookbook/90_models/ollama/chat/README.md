# Ollama Chat

Start [Ollama](https://ollama.com/) on `http://localhost:11434`. Run examples from the Agno repository root with your Python environment activated. The local scripts stop if `OLLAMA_API_KEY` is set because the Ollama client can send it with requests. Pulling models downloads weights. Choose a model that fits your machine.

```sh
uv pip install agno ollama
unset OLLAMA_API_KEY
export OLLAMA_HOST="http://localhost:11434"
ollama pull llama3.1:8b
python cookbook/90_models/ollama/chat/basic.py --stream
```

Look for a two-sentence mystery. Remove `--stream` to print the completed answer. Add `--async` to use the async client. Use either flag or both with [tool_use.py](tool_use.py) too.

## Find sources or validate a movie script

Search sends queries to external providers. Check the dates and links in the rail news summary. Skip the tool example to work entirely with local data.

```sh
uv pip install ddgs
ollama pull llama3.2
python cookbook/90_models/ollama/chat/tool_use.py --async --stream
python cookbook/90_models/ollama/chat/structured_output.py
```

The structured output example prints a movie script as JSON. Replace New York with another setting and compare the characters. Try [set_temperature.py](set_temperature.py) to vary how the model writes a short story.

## Try one local model

Choose one demo below. The Qwen example requests market data from Yahoo Finance. The initial pull downloads model weights. Each script connects to `http://localhost:11434` and stops if a cloud key is set.

```sh
ollama pull deepseek-r1:14b
python cookbook/90_models/ollama/chat/demo_deepseek_r1.py

ollama pull phi4
python cookbook/90_models/ollama/chat/demo_phi4.py

ollama pull qwen3:8b
uv pip install yfinance
python cookbook/90_models/ollama/chat/demo_qwen.py
```

- DeepSeek R1 writes a quadratic solver. Check for roots 2 and 3. The script only prints the generated code.
- Phi-4 gets a ten-word limit. Count the words and check for “lighthouse.”
- Qwen uses Yahoo Finance to request a quote and market cap. Quotes can be delayed. Try a different ticker.

## Compare client settings

```sh
ollama pull llama3.1:8b
python cookbook/90_models/ollama/chat/set_client.py
python cookbook/90_models/ollama/chat/set_temperature.py
```

[Pass a client](set_client.py) with a 60-second network timeout, or [compare temperatures](set_temperature.py) with the same Llama 3.2 prompt. The second script makes two calls. Try closer temperatures and compare the stories.

- Review the [sample receipt](../../../11_knowledge/testing_resources/restaurant_invoice.png) before sending it to a vision model. Pull the chosen model first. [Image input](image_agent.py) uses `llama3.2-vision` with a local receipt. [Gemma](demo_gemma.py) tries the same prompt with `gemma3:12b`.
- [Retry](retry.py) takes an installed model ID. Run `python cookbook/90_models/ollama/chat/retry.py llama3.2`. Add `--no-retries` to disable Agno’s retries.

## Storage and search

[Chat history](db.py) uses `llama3.1:8b` for two turns in one session. [Memory](memory.py) uses `qwen2.5:latest` to save a lunch preference for a new dinner session. Both scripts use temporary SQLite databases. [Knowledge](knowledge.py) uses `llama3.2` for chat and embeddings in a temporary LanceDB index. Change the simmer time in the recipe and check the answer.

```sh
uv pip install sqlalchemy lancedb
ollama pull llama3.1:8b
ollama pull qwen2.5:latest
python cookbook/90_models/ollama/chat/db.py
python cookbook/90_models/ollama/chat/memory.py
python cookbook/90_models/ollama/chat/knowledge.py
```

## Use Ollama Cloud

Set `OLLAMA_API_KEY` in a separate shell with the Python environment active. The prompt goes directly to Ollama Cloud and can incur charges. The direct API uses `gpt-oss:120b`. Check for three stops, then change the city. Add `--no-stream` to wait for the full response. To try retries on the hosted endpoint, use `retry.py gpt-oss:120b --cloud`. Extra attempts can incur charges.

```sh
python cookbook/90_models/ollama/chat/ollama_cloud.py
```
