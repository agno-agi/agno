# N1N

Set `N1N_API_KEY` for an [N1N](https://n1n.ai/) account with the models below enabled. The gateway receives your prompt and can charge for requests. Run from the Agno repository root with an active Python environment.

## Write a mystery

[Basic](basic.py) uses `gpt-5.6-luna`. Look for two sentences set on a deserted island. Change the setting or add `--buffered` to wait for the complete answer.

```bash
uv pip install -U agno openai
python cookbook/90_models/n1n/basic.py
```

## Search the web

[Tool use](tool_use.py) streams two recent headlines from France. It needs `gpt-5-mini` with tool calling enabled. The search service receives a query and the model can receive results in another paid request. Check both dates against the linked articles.

```bash
uv pip install ddgs
python cookbook/90_models/n1n/tool_use.py
```
