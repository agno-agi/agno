# Frameworks Quickstart: Agno, Claude Code, Codex, LangGraph, DSPy

For the current Claude/Codex starting point, follow
[the coding agents walkthrough](../../06_coding_agents/README.md). This folder retains
the mixed-framework launch examples; they have separate validation from the
Claude/Codex starting examples.

AgentOS supports agents built with **Agno**, the **Claude Agent SDK** (Claude Code), **OpenAI Codex**, **LangGraph**, and **DSPy** — served through one runtime, one API, and one UI.

Run each framework on its own or serve Agno and Claude Code together. Use a disposable working directory for agents with edit or shell tools. These examples use paid models and expose a local API.

## What's Here

| File | What It Shows |
|:-----|:--------------|
| `agno_agent.py` | Native Agno agent with the `Workspace` tool (read/edit/search/shell, with confirmation gates) |
| `claude_agent.py` | Claude Code agent via the Claude Agent SDK, with `Read`, `Edit`, `Bash` tools |
| `codex_agent.py` | OpenAI Codex agent via the Codex Python SDK, in a `workspace-write` sandbox |
| `langgraph_agent.py` | A LangGraph chatbot wrapped for AgentOS |
| `dspy_agent.py` | A DSPy `ChainOfThought` program wrapped for AgentOS |
| `multi_framework_agentos.py` | Agno + Claude Code in one AgentOS — the example from the launch blog post |

Each example uses SQLite for session storage so you can run it with no infra setup.

## The Multi-Framework Example

```python
from agno.agent import Agent
from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.tools.workspace import Workspace

# Claude Code agent
claude_agent = ClaudeAgent(
    name="Claude Code Agent",
    model="claude-sonnet-4-6",
    allowed_tools=["Read", "Edit", "Bash"],
    permission_mode="acceptEdits",
    max_turns=10,
)

# Agno agent
agno_agent = Agent(
    name="Agno Agent",
    model="openai:gpt-6.1-terra",
    tools=[
        Workspace(
            root=".",
            allowed=["read", "list", "search"],
            confirm=["write", "edit", "delete", "shell"],
        )
    ],
)

agent_os = AgentOS(
    agents=[agno_agent, claude_agent],
    tracing=True,
    db=SqliteDb(db_file="tmp/agentos.db"),
)
app = agent_os.get_app()
```

Both agents share session storage, the API surface and the AgentOS UI.

## Run It

Install the dependencies for the framework(s) you want:

```bash
pip install -e 'libs/agno[os,sqlite]'

# Claude Agent SDK
pip install claude-agent-sdk

# Codex (bundles the Codex CLI; then `codex login` or set CODEX_API_KEY)
pip install openai-codex

# LangGraph
pip install langgraph langchain-openai

# DSPy
pip install dspy
```

Set your API keys:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
export OPENAI_API_KEY=sk-...
```

Run any of the examples:

```bash
python cookbook/93_frameworks/00_quickstart/multi_framework_agentos.py
```

The AgentOS UI is at <http://localhost:7777>. To list agents over HTTP:

```bash
curl http://localhost:7777/agents
```

To run an agent:

```bash
curl -X POST http://localhost:7777/agents/agno-agent/runs \
    -F "message=List the Python files in this directory" \
    -F "stream=true" --no-buffer
```

## Where to Go Next

- [claude-agent-sdk](../../06_coding_agents/claude-agent-sdk/) — sessions, custom MCP tools, and more Claude SDK patterns
- [codex](../../06_coding_agents/codex/) — sessions, MCP servers, structured output, sandboxes
- `../langgraph/` — tool calls, sessions, time travel
- `../dspy/` — sessions, ReAct with tools
- [AgentOS docs](https://docs.agno.com/agent-os/introduction)

## Status

Claude Agent SDK, Codex, LangGraph, and DSPy support is in early alpha. Not every feature is wired up yet — please file issues for rough edges.

## Serve a DSPy or LangGraph agent

Set `OPENAI_API_KEY` and choose one server. Both use a local unauthenticated API and can make paid requests. Use sample prompts. Traces and sessions can include request data in `tmp/dspy_agent.db` or `tmp/langgraph_agent.db`.

For [DSPy](dspy_agent.py), run the following from the Agno repository root.

```bash
uv pip install -e 'libs/agno[os,sqlite]' dspy
python cookbook/93_frameworks/00_quickstart/dspy_agent.py
```

For [LangGraph](langgraph_agent.py), stop DSPy with Ctrl+C first.

```bash
uv pip install -e 'libs/agno[os,sqlite]' langgraph langchain-openai
python cookbook/93_frameworks/00_quickstart/langgraph_agent.py
```

In another terminal, use `dspy-assistant` for DSPy or `langgraph-chatbot` for LangGraph. Look for the registered agent, then read the answer in the run's `content` field. Try changing the material in the question.

```bash
curl -fsS http://127.0.0.1:7777/agents
agent_id=dspy-assistant
curl -fsS "http://127.0.0.1:7777/agents/$agent_id/runs" \
  -F 'message=Why does a metal spoon feel cold?' -F 'stream=false'
```

Stop the server with Ctrl+C before starting another example.
