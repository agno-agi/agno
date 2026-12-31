# Run a DSPy program with Agno

From the repository root in an activated environment, set `OPENAI_API_KEY` and run [the travel guide](dspy_basic.py). Each example uses paid model calls. Use sample questions. Some DSPy versions create a cache on import. Set `DSPY_CACHEDIR` before running Python to choose a private directory.

```bash
uv pip install -e libs/agno dspy sqlalchemy
python cookbook/93_frameworks/dspy/dspy_basic.py
```

Compare the complete definition of a rail pass with the streamed reasons to buy one. DSPy uses a slash between the provider and model name.

## Give the program a tool

[Pick a cycling destination](dspy_tools.py) with a ReAct program. Its forecasts are fixed samples. Expect Tokyo for a dry ride. Swap the forecasts and try again.

```bash
python cookbook/93_frameworks/dspy/dspy_tools.py
```

## Recall a trip

[Ask a follow-up](dspy_session.py) without repeating the destination. Look for Kyoto, three days and `Saved runs: 2`. Each invocation creates a fresh session. The conversations remain in `tmp/dspy_trips.db`.

```bash
python cookbook/93_frameworks/dspy/dspy_session.py
```

## Serve the program

See [server setup](../README.md#persistence-and-servers) before running [the question answering app](../agent_os/dspy_agent.py) or [the search app](dspy_session_agentos.py). Search sends queries to an external service and stores conversations in PostgreSQL.
