# llama.cpp

## Start the local model

Use an [installed llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md). The command below downloads a GGUF model if needed. Allow enough disk space and memory to load it. Leave this terminal running.

```bash
llama-server -hf ggml-org/gpt-oss-20b-GGUF --ctx-size 0 --jinja -ub 2048 -b 2048
```

## Send a request

In a second terminal, activate a Python environment at the repository root. The client uses the OpenAI SDK to connect to `http://127.0.0.1:8080/v1`. The local example needs no hosted API key.

```bash
uv pip install -e libs/agno openai
python cookbook/90_models/llama_cpp/basic.py
```

Ask for a two-sentence ghost story. Change the setting and compare the result. Use `--no-stream` to wait for the complete reply. If your server uses a different model or port, pass its model ID with `--model` and port with `--port`.

## Validate a movie pitch

Generate a mystery set in New York. Check the printed JSON for its setting, characters and ending. This example uses the default model and port.

```bash
python cookbook/90_models/llama_cpp/structured_output.py
```

## Use web search

Use a model with tool support. Add `--stream` to see the answer arrive. Set `--model` and `--port` to match your local server if needed. Web search can send queries to third parties and lead to additional model requests. Verify the dates and links for the stories from France.

```bash
uv pip install ddgs
python cookbook/90_models/llama_cpp/tool_use.py
```

Stop the server with Ctrl+C in the first terminal. Downloaded model files remain on disk.

## Limit retries

Use a model on port 8080. The [retry example](retry.py) asks for a workshop title. It disables SDK retries and lets Agno retry temporary errors after one, two and four seconds. Add `--no-retries` to allow a single attempt.

```bash
python cookbook/90_models/llama_cpp/retry.py ggml-org/gpt-oss-20b-GGUF
```
