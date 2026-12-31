# Framework integrations

Replay a train lookup, compare two coding agents on the same files or serve a DSPy program through AgentOS.

## Try a graph without a model

Run the [station board](langgraph/langgraph_time_travel.py) from the repository root in an activated environment. Its sample timetable and checkpoints stay in memory. No credentials or database server are required.

```bash
uv pip install -e libs/agno langgraph
python cookbook/93_frameworks/langgraph/langgraph_time_travel.py
```

You should see Kyoto on platform 3 and Osaka on platform 5. Replaying the first lookup gives Kyoto again. Forking from the same checkpoint changes the answer to Tokyo on platform 8.

## Choose a framework

| Guide | First example | What to try |
| --- | --- | --- |
| [AgentOS](agent_os/) | [Compare two agents](agent_os/multi_framework_agentos.py) | Send the same shipping question to Agno and Claude Code by changing the agent ID. |
| [DSPy](dspy/) | [Travel guide](dspy/dspy_basic.py) | Compare a complete answer and a streamed answer, then call a local tool with ReAct. |
| [LangGraph](langgraph/) | [Station board](langgraph/langgraph_time_travel.py) | Change a checkpoint, then try a graph that remembers a destination across tool calls. |

For standalone Claude Code, Codex and Antigravity examples, see [Coding agents](../06_coding_agents/).

## Persistence and servers

The standalone session examples save conversations in SQLite. The two search servers below use PostgreSQL and send search queries to external services. Model calls can incur charges. Use public questions, set `OPENAI_API_KEY` and check the sample database URL in the script before starting. It expects a dedicated development database named `ai` on localhost port 5532. The [database script](../scripts/run_pgvector.sh) starts a Docker container and keeps data in a volume.

Choose one server. Install its packages in the activated environment, then run the linked file. Some DSPy versions write a local cache. Set `DSPY_CACHEDIR` before startup to use a private directory.

| Script | Install from the repository root | Agent ID |
| --- | --- | --- |
| [DSPy search](dspy/dspy_session_agentos.py) | `uv pip install -e 'libs/agno[os,postgres]' dspy ddgs` | `dspy-search-agent` |
| [LangGraph search](langgraph/langgraph_session_agentos.py) | `uv pip install -e 'libs/agno[os,postgres]' langgraph langchain-openai ddgs` | `langgraph-search-agent` |

```bash
python cookbook/93_frameworks/langgraph/langgraph_session_agentos.py
```

For DSPy, run `python cookbook/93_frameworks/dspy/dspy_session_agentos.py` and use `dspy-search-agent` in the URL. From a second terminal, confirm the agent ID and ask for a source.

```bash
curl -sS http://127.0.0.1:7777/agents
curl -sS http://127.0.0.1:7777/agents/langgraph-search-agent/runs \
  -F 'message=Find the official Kyoto Station guide and cite its URL.' \
  -F 'stream=false'
```

Open the cited page to confirm the source. To watch events as they arrive, change `stream=false` to `stream=true` and add `--no-buffer` to curl. This makes another request. Stop the server with Ctrl+C. Saved conversations remain in PostgreSQL.
