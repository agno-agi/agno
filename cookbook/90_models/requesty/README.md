# Requesty

Set `REQUESTY_API_KEY` for access to the `openai/gpt-5.6-luna` route in [Requesty](https://www.requesty.ai). The gateway forwards requests to the selected provider. Confirm access and pricing before running. Start in the Agno repository root with an active virtual environment.

## Ask for a short story

```sh
uv pip install -U agno openai
python cookbook/90_models/requesty/basic.py --stream
```

[Basic](basic.py) asks for a two-sentence mystery. Change the setting and try again. Remove `--stream` to wait for a full answer. Add `--async` to either mode for the asynchronous client.

## Search the web

[Tool use](tool_use.py) streams news from France. The external search service receives a query. The model can receive results in another paid request. Check the date against the article. Add `--async` for asynchronous streaming.

```sh
uv pip install ddgs
python cookbook/90_models/requesty/tool_use.py
```

## Check an answer

[Structured output](structured_output.py) needs a route with JSON Schema support. Inspect the characters and setting in the validated movie script.

```sh
python cookbook/90_models/requesty/structured_output.py
```

[Retry](retry.py) takes a provider-qualified ID. A retryable error can trigger up to three additional attempts. Use `--no-retries` to disable Agno retries.

```sh
python cookbook/90_models/requesty/retry.py openai/gpt-5.6-luna
```
