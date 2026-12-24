# Inception Labs

Use [Inception Mercury 2](https://www.inceptionlabs.ai/) through its [OpenAI-compatible API](https://docs.inceptionlabs.ai/). Set `INCEPTION_API_KEY` to a key from the [Inception dashboard](https://platform.inceptionlabs.ai/dashboard/api-keys). Requests go to `https://api.inceptionlabs.ai/v1` and can incur charges.

Run from the Agno repository root with a virtual environment active.

## Stream a story

[Basic](basic.py) asks for a two-sentence mystery set on a deserted island. Change the setting and try again.

```bash
uv pip install -U agno openai
python cookbook/90_models/inception/basic.py
```

Use `--buffered` to wait for a complete reply. Add `--async` to either mode to use the asynchronous client.

## Search for news

[Tool use](tool_use.py) asks for a story from France. The search service receives the query. The model can receive results in another paid request. Compare the date against the original article.

```bash
uv pip install ddgs
python cookbook/90_models/inception/tool_use.py
```

## Compare output formats

[Structured output](structured_output.py) uses two paid requests. The first asks for a JSON object. The second enables `supports_native_structured_outputs=True` to send a JSON Schema. Check that your endpoint supports [schema requests](https://docs.inceptionlabs.ai/capabilities/structured-outputs). Both responses must parse as `MovieScript`.

```bash
python cookbook/90_models/inception/structured_output.py
```

Compare the structure of the two movie scripts. To try one mode at a time, run [the separate movie pitch example](../../99_docs/models/mercury_output_modes.py) with or without `--schema`.

For a private deployment, pass a trusted `base_url` to `Inception`. Choose a chat model supported by that deployment. The original `mercury` model is restricted to older accounts.
