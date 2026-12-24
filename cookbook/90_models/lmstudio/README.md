# LM Studio

Start [LM Studio](https://lmstudio.ai/), download a model that fits your machine and load it. Start its local server at `http://127.0.0.1:1234/v1`. These examples assume the server accepts requests without authentication. Keep local examples on loopback.

Run from the Agno repository root with your Python environment activated. The text examples use `qwen2.5-7b-instruct-1m`. Check the loaded model identifier in LM Studio. If it differs, pass `--model` to `basic.py`, `tool_use.py` or `image_agent.py`, or update `id` in the other scripts.

```sh
uv pip install agno openai
python cookbook/90_models/lmstudio/basic.py --stream
```

Look for a two-sentence mystery. Remove `--stream` to wait for the full answer.

## Search for rail news

Choose a tool-capable model. The [search example](tool_use.py) sends queries to external search providers. Check each source and try another country.

```sh
uv pip install ddgs
python cookbook/90_models/lmstudio/tool_use.py --stream
```

## Inspect a result or save context

| Script | What to look for |
| --- | --- |
| [structured_output.py](structured_output.py) | Use a model with JSON Schema support. Inspect the setting and characters in the validated movie script. |
| [db.py](db.py) | Install `sqlalchemy`. The second turn should recall the room and time stored in temporary SQLite history. |
| [memory.py](memory.py) | Install `sqlalchemy` and use a model with tool calling. The agent saves lunch preferences for a dinner conversation. Memory and summaries can add model requests. |
| [retry.py](retry.py) | Supply the loaded model ID, for example `python cookbook/90_models/lmstudio/retry.py qwen2.5-7b-instruct-1m`. The script disables SDK retries. Add `--no-retries` to turn off Agno retries. |

## Retrieve a recipe

[Knowledge](knowledge.py) needs a tool-capable model and `OPENAI_API_KEY`. **OpenAI receives the recipe and question for embeddings and can charge for both.** The index uses temporary LanceDB storage. Change the simmer time and check the answer.

```sh
uv pip install lancedb
python cookbook/90_models/lmstudio/knowledge.py
```

## Identify a landmark

Load a vision model. The script downloads a photograph from Wikimedia and sends it to your local server. Compare the bridge with the description in the answer.

```sh
uv pip install httpx
python cookbook/90_models/lmstudio/image_agent.py --model llama3.2-vision
```
