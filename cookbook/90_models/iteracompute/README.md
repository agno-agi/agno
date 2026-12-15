# IteraCompute

[IteraCompute](https://iteracompute.com/) provides an OpenAI-compatible AI gateway
serving frontier models under a single API key at `https://api.iteracompute.com/v1`.
The Agno `IteraCompute` class defaults to `deepseek/deepseek-v4.1-flash`.

See [iteracompute.com/docs.html](https://iteracompute.com/docs.html) and
[iteracompute.com/models/](https://iteracompute.com/models/) for documentation and
the live model catalog.

## Get an API key

Sign in at [iteracompute.com](https://iteracompute.com/), create an API key, and
export it:

```shell
export ITERACOMPUTE_API_KEY=***
```

## Examples

```shell
# Basic agent (sync, async, streaming)
python cookbook/90_models/iteracompute/basic.py

# Tool use
python cookbook/90_models/iteracompute/tool_use.py

# Structured output
python cookbook/90_models/iteracompute/structured_output.py

# String model shorthand
python cookbook/90_models/iteracompute/string_model.py
```
