# Choose an OpenAI-compatible protocol

Both examples ask for a two-sentence mystery set in a lighthouse. The server and API format differ. Check which endpoint your provider supports before choosing a model class.

Run from the Agno repository root in an active Python environment.

```bash
uv pip install -U agno openai
```

## Chat Completions through Together

[chat_completions.py](chat_completions.py) uses `OpenAILike`. It sends a list of messages to `https://api.together.xyz/v1/chat/completions`. Together receives your prompt and can charge for the request.

Set `TOGETHER_API_KEY` and choose an enabled text model from the [Together catalog](https://docs.together.ai/docs/serverless-models).

```bash
export TOGETHER_API_KEY="your-together-key"
export TOGETHER_MODEL_ID="your-enabled-model"
python cookbook/90_models/openai_like/chat_completions.py
```

## Open Responses through local Ollama

[open_responses.py](open_responses.py) uses `OpenResponses`. It sends the prompt as `input` to `http://127.0.0.1:11434/v1/responses`. The client sends a placeholder key. Ollama runs locally and requires no provider credentials.

Use [Ollama](https://ollama.com/) 0.13.3 or later. If the local server is already running, use it. Otherwise start it in a separate terminal.

```bash
ollama serve
```

In your Python terminal, download the model if you need it. Check available memory and disk space before downloading the weights.

```bash
ollama pull gpt-oss:20b
python cookbook/90_models/openai_like/open_responses.py
```

The adapter requests `store=False` and omits `previous_response_id` by default. Each run starts fresh. If you started the server, stop it with Ctrl+C. The downloaded model stays on disk.

Check the length and setting of each story. Change the setting in the prompt and try again. For Ollama-specific configuration, see the [Ollama Responses examples](../ollama/responses/README.md).

## Map a developer instruction to a system message

Set `MISTRAL_API_KEY` for the [Mistral example](custom_role_map.py). This request goes to Mistral and can incur charges.

```bash
python cookbook/90_models/openai_like/custom_role_map.py
```

The role map sends the developer instruction as a system message. Look for a one-sentence answer that includes Friday and the Oak room.
