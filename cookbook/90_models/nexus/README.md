# Nexus Cookbook

> Note: Fork and clone this repository if needed

### 1. Create and activate a virtual environment

```shell
python3 -m venv ~/.venvs/aienv
source ~/.venvs/aienv/bin/activate
```

### 2. Download and set Nexus up:

[Nexus documentation](https://nexusrouter.com/docs).

### 3. Configure the keys for the basic example

```shell
export OPENAI_API_KEY=***
export ANTHROPIC_API_KEY=***
```

### 4. Install libraries

```shell
uv pip install -U openai agno
```

### 5. Run basic Agent

```shell
python cookbook/90_models/nexus/basic.py
```

## Search the web with Claude through a local Nexus gateway

Use the [Nexus installation instructions](https://nexusrouter.com/docs/installation). For this example only the gateway needs `ANTHROPIC_API_KEY`. Model calls can incur charges. In a separate directory, save this loopback configuration as `nexus.toml`.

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

Start `nexus` in that directory. In a second terminal install `agno openai ddgs`. The client sends a placeholder token to `http://localhost:8000/llm/v1/`. This configuration has no client authentication. Stop the gateway with Ctrl+C when finished.

Run the [tool example](tool_use.py) from the repository root. It can send queries to public search services. Look for a Python version, release date and announcement URL. Check the date against the link.

```shell
python cookbook/90_models/nexus/tool_use.py
```

The default streams one answer. Append `--async` for the asynchronous client or `--no-stream` for a complete response. Combine both flags to wait for the async answer.
