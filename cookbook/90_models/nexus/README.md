# Nexus

Route an Agno request through a local Nexus gateway to Claude Sonnet 4.6. The gateway sends prompts and tool results to Anthropic, which can incur charges.

## Start the gateway

[Install Nexus](https://nexusrouter.com/docs/installation). In a dedicated terminal set `ANTHROPIC_API_KEY` for an account with access to Claude Sonnet 4.6. Save this file as `nexus.toml` in a new directory.

```toml
[server]
listen_address = "127.0.0.1:8000"

[llm]
enabled = true

[llm.protocols.openai]
enabled = true
path = "/llm"

[llm.providers.anthropic]
type = "anthropic"
api_key = "{{ env.ANTHROPIC_API_KEY }}"

[llm.providers.anthropic.models."claude-sonnet-4-6"]
```

Run `nexus` in that directory. Keep this gateway on loopback because it has no client authentication. The scripts pass a placeholder token to `http://localhost:8000/llm/v1/`. Keep the upstream provider key in the gateway terminal.

## Ask for a short story

In a second terminal, activate a Python environment at the Agno repository root. [Basic](basic.py) asks for a two-sentence mystery. Change the setting and try again.

```sh
uv pip install -U agno openai
python cookbook/90_models/nexus/basic.py --stream
```

Remove `--stream` to wait for the complete answer. Add `--async` to either mode for the asynchronous client.

## Search the web

[Search](tool_use.py) sends queries to public search services. The model can receive search results in a follow-up request. Look for a Python version, release date and announcement URL. Check the date against the link.

```sh
uv pip install ddgs
python cookbook/90_models/nexus/tool_use.py
```

The default streams one answer. Use `--async` for the async client or `--no-stream` to wait for a complete response. Both flags work together.

## Try retries

[Retry](retry.py) takes the route declared in `nexus.toml`. Retryable failures can trigger up to three additional attempts. The script disables SDK retries. Add `--no-retries` to disable Agno retries.

```sh
python cookbook/90_models/nexus/retry.py anthropic/claude-sonnet-4-6
```

Stop the gateway with Ctrl+C in the first terminal when finished.
