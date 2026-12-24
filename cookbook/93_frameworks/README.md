# Framework integrations

Serve agents from different frameworks through AgentOS, or run one directly.
The [quickstart](00_quickstart/README.md) includes five single-agent servers
and one that combines Agno and Claude Code. For standalone Claude, Codex and
Antigravity examples, see [Coding agents](../06_coding_agents/README.md).

## Run a standalone agent

Start from the repository root in a virtual environment. Set `OPENAI_API_KEY`
for the model used by both examples. Each run makes paid requests.

### LangGraph

```bash
uv pip install -e libs/agno langgraph langchain-openai
python cookbook/93_frameworks/langgraph/langgraph_basic.py
```

Follow the graph from its chatbot node to a streamed answer. Then try
[tool calls](langgraph/langgraph_tools.py) or
[replaying a checkpoint](langgraph/langgraph_time_travel.py).

### DSPy

```bash
uv pip install -e libs/agno dspy
python cookbook/93_frameworks/dspy/dspy_basic.py
```

Compare a regular response with a streamed one. Then try a
[ReAct program with local tools](dspy/dspy_tools.py).

## Persistence and servers

The [DSPy](dspy/dspy_session.py) and [LangGraph](langgraph/langgraph_session.py)
session scripts use PostgreSQL. Install `psycopg[binary]` and `sqlalchemy`
and check the database URL in the script before running it. The
[quickstart](00_quickstart/README.md) uses local SQLite instead.

See [test results](TEST_LOG.md) for offline checks and historical adapter tests.
