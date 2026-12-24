# Fireworks

Run these examples from the Agno repository root in an active virtual environment. Set `FIREWORKS_API_KEY` for an account with access to [GPT-OSS 120B](https://fireworks.ai/models/fireworks/gpt-oss-120b). Hosted requests can incur charges.

## Read a response

[Basic](basic.py) asks for a two-sentence mystery. Change the setting and see how the story changes.

```sh
uv pip install -U agno openai
python cookbook/90_models/fireworks/basic.py --stream
```

Remove `--stream` for a complete answer. Add `--async` to either mode to use the asynchronous client.

## Search for news

[Web search](tool_use.py) streams one answer about current events in France. Choose a route with tool calling enabled. The search service receives the query and the model can receive the results in another paid request. Check the publication date against the source.

```sh
uv pip install ddgs
python cookbook/90_models/fireworks/tool_use.py
```

Add `--async` to stream the answer asynchronously.

## Validate a movie pitch

[Structured output](structured_output.py) requires JSON Schema support. Check the characters and ending in the printed JSON. Change the location and repeat.

```sh
python cookbook/90_models/fireworks/structured_output.py
```

[Retry](retry.py) takes the model ID as an argument. A retryable error can trigger three additional attempts. The script disables SDK retries. Add `--no-retries` to disable Agno retries.

```sh
python cookbook/90_models/fireworks/retry.py accounts/fireworks/models/gpt-oss-120b
```
