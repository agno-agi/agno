# Model guides

These two guides have their own runnable examples. For the rest of the provider examples, see [Model Providers](../../90_models/README.md).

Run the commands from the Agno repository root in an activated environment. Both providers can charge for requests.

## Reuse a Claude response

Set `ANTHROPIC_API_KEY` for Claude Sonnet 4.6. The first request sends the story prompt to Claude. Agno stores the response in a temporary directory and can reuse it for the second identical prompt. The directory disappears when the script exits.

```bash
python -m pip install -e libs/agno anthropic
python cookbook/99_docs/models/claude_response_cache.py
```

Compare the stories and elapsed times. Timing alone cannot prove a cache hit. Set `cache_response=False` to try two independent model calls.

## Compare JSON mode and JSON Schema with Mercury 2

Set `INCEPTION_API_KEY` for a Mercury 2 endpoint. Start in JSON mode. The response must validate as a movie pitch before the script prints it.

```bash
python -m pip install -e libs/agno openai
python cookbook/99_docs/models/mercury_output_modes.py
```

If your endpoint supports native JSON Schema, send the same prompt with the schema attached. This makes a separate request. Check that both replies contain a title, a setting, a character list and a plot.

```bash
python cookbook/99_docs/models/mercury_output_modes.py --schema
```
