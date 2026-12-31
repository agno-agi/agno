# Use a local LiteLLM proxy

Activate a virtual environment and run these commands from the repository root. The proxy forwards requests to OpenAI, which can incur charges.

## Start the proxy

Set `OPENAI_API_KEY` in the first terminal for upstream access. Keep the proxy running on the loopback address.

```shell
uv pip install -U agno openai 'litellm[proxy]>=1.83.0' ddgs
litellm --model gpt-5.6-luna --host 127.0.0.1 --port 4000
```

## Run the client

Activate the same environment in a second terminal. The client needs a bearer token. For this local server without authentication, `local-proxy` is a placeholder. Setting the client token does not enable server authentication. If your proxy requires a key, use its accepted key instead.

```shell
export LITELLM_API_KEY="local-proxy"
python cookbook/90_models/litellm_openai/tool_use.py
```

The [search tool](tool_use.py) sends a query to a web search service and can send results back to the model in another paid request. Check the dates against the two linked sources. For plain text generation, run the [mystery example](basic.py) on the same proxy. Remove `--stream` to wait for both sentences. Stop the proxy with Ctrl+C before switching models.

```shell
python cookbook/90_models/litellm_openai/basic.py --stream
```

## Transcribe a recording

Run [audio input](audio_input_agent.py) against a local proxy serving `gpt-audio` on port 4000. The proxy forwards the sample MP3 to OpenAI and can incur charges. Start it in one terminal with `OPENAI_API_KEY` set.

```shell
litellm --model gpt-audio --host 127.0.0.1 --port 4000
```

In a second terminal, run the example from the repository root. Compare the transcript with the one-sentence summary.

```shell
python cookbook/90_models/litellm_openai/audio_input_agent.py
```
