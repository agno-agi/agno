# Portkey

Run these commands from the Agno repository root with a virtual environment active. Set `PORTKEY_API_KEY` for your [Portkey workspace](https://app.portkey.ai/). The scripts pass that key explicitly to the adapter.

Create an integration in the [model catalog](https://portkey.ai/docs/product/model-catalog). Copy an enabled model's full ID, including the integration prefix, into `PORTKEY_MODEL_ID`. Replace the placeholder below. Leave `PORTKEY_VIRTUAL_KEY` unset for catalog routing. Requests can incur charges.

```sh
uv pip install -U agno openai portkey-ai
unset PORTKEY_VIRTUAL_KEY
export PORTKEY_MODEL_ID="@your-integration/your-enabled-model"
python cookbook/90_models/portkey/basic.py --stream
```

[Basic](basic.py) asks why you might use an AI gateway. Change the question to see how the same integration handles a different task. Omit `--stream` to wait for the complete response. Use `--async` alone or with `--stream` for the async client.

## Configure a fallback

[Fallback](fallback.py) sends one request to Portkey. Portkey can try a second provider with the same prompt if the primary route fails. Choose two different catalog IDs, confirm you can share the prompt with both providers and check their pricing. Replace the backup ID below.

```sh
export PORTKEY_FALLBACK_MODEL_ID="@backup-integration/another-enabled-model"
python cookbook/90_models/portkey/fallback.py
```

Look for three book club names. Inspect the request in your Portkey workspace to see which route handled it. A successful primary request can leave the second route unused.

## Add web search

Select a model with tool calling. [Search](tool_use.py) can send queries to public search services and return results to the model in another paid request. Check the publication date and open the cited source. The script accepts the same flags as the basic example.

```sh
uv pip install ddgs
python cookbook/90_models/portkey/tool_use.py --async --stream
```

## Check the result

- [Structured output](structured_output.py) needs a model with JSON Schema support. Compare the characters and plot in the validated movie script. Change the setting and try again.
- [Retry](retry.py) takes a model ID on the command line. Agno can retry a failed request three times, independently of any gateway policy. The script disables SDK retries. Add `--no-retries` to disable Agno retries.

```sh
python cookbook/90_models/portkey/structured_output.py
python cookbook/90_models/portkey/retry.py "$PORTKEY_MODEL_ID"
```
