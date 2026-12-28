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

The [DSPy trip planner](dspy/dspy_session.py) uses SQLite. See the [DSPy guide](dspy/) for setup.
The [LangGraph session](langgraph/langgraph_session.py) uses PostgreSQL. Install `psycopg[binary]` and `sqlalchemy`
and check the database URL in the script before running it. The
[quickstart](00_quickstart/README.md) uses local SQLite instead.

To serve a search agent, choose either [DSPy](dspy/dspy_session_agentos.py)
or [LangGraph](langgraph/langgraph_session_agentos.py). Check the PostgreSQL URL
in the script and use a dedicated development database. Runs can send prompts
to OpenAI and search queries to external services. Use sample data and set
`OPENAI_API_KEY` before running a query.

| Example | Install from the repository root | Agent ID |
| --- | --- | --- |
| DSPy | `uv pip install -e 'libs/agno[os,postgres]' dspy ddgs` | `dspy-search-agent` |
| LangGraph | `uv pip install -e 'libs/agno[os,postgres]' langgraph langchain-openai langchain-community ddgs` | `langgraph-search-agent` |

Start one server at a time. In another terminal, check the registered ID
with `curl http://localhost:7777/agents` before using the sample run requests
in the script. Stop the server with Ctrl+C.

```bash
python cookbook/93_frameworks/langgraph/langgraph_session_agentos.py
```

For DSPy, use `python cookbook/93_frameworks/dspy/dspy_session_agentos.py`
instead. Some DSPy versions initialize a local cache on import. Set
`DSPY_CACHEDIR` before starting Python to choose a private cache directory.

See [test results](TEST_LOG.md) for offline checks and historical adapter tests.
