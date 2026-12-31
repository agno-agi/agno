# OpenRouter Responses

Set `OPENROUTER_API_KEY` and choose models available to your account. Hosted requests can incur charges. Run from the repository root.

```sh
uv pip install agno openai
python cookbook/90_models/openrouter/responses/stream.py
```

[Stream an answer](stream.py) with reasoning enabled. Check the train arrival time against 11:40, then change the journey length.

## Try one request

Compare [Chat Completions](../chat/basic.py) with `OpenRouterResponses`. The Responses examples use `store=False`. Send the conversation history with any follow-up.

[Basic reasoning](basic.py) asks for the meeting start time. Check the result against 13:35. Choose either command for a single request.

```sh
python cookbook/90_models/openrouter/responses/basic.py
python cookbook/90_models/openrouter/responses/basic.py --async
```

## Configure fallback models

```sh
python cookbook/90_models/openrouter/responses/fallback.py
```

The script supplies a primary model and an ordered list of alternatives. Check the provider’s request log to see what served the request. Compare the configuration with [Chat routing](../chat/dynamic_model_router.py).

## Combine search and reasoning

[Tool use](tool_use.py) sets high reasoning effort and offers a DuckDuckGo news lookup. DDGS sends the search query to a search provider. Model follow-ups can cost extra. Verify the article dates and links, then change the topic.

```sh
uv pip install ddgs
python cookbook/90_models/openrouter/responses/tool_use.py
```

## Validate a movie script

[Structured output](structured_output.py) asks for a film set in New York. Choose a model that supports reasoning and JSON Schema together. The script checks the run status and requires a `MovieScript` before printing its fields as JSON.

```sh
python cookbook/90_models/openrouter/responses/structured_output.py
```

Try a different setting. Check whether the plot fits it and whether the characters appear in the story. A valid schema alone cannot check those details.
