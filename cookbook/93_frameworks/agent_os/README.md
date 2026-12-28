# Compare agents through one API

Start [Agno and Claude Code together](multi_framework_agentos.py) and ask each to review the [same three shipping orders](../../06_coding_agents/data/sample_project/). Both use the same API. Change the agent ID in the URL to switch reviewers.

## Start one server

Run from the repository root in an activated Python 3.12 environment. Agent discovery works without making a model request. Use `OPENAI_API_KEY` for Agno and [authenticate Claude Code](../../06_coding_agents/01_claude/) before running the reviewers.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai 'claude-agent-sdk==0.2.165'
python cookbook/93_frameworks/agent_os/multi_framework_agentos.py
```

In a second terminal, list the agents. Look for `agno-agent` and `claude-code-agent`.

```bash
curl -sS http://127.0.0.1:7777/agents
```

## Compare the evidence

The next commands can incur charges and send file contents to model providers. Use sample data and trusted requests only. The [reviewer setup](_reviewers.py) limits Agno to reading, listing and searching the sample project. Claude has only its Read tool. A working directory alone does not isolate the filesystem.

```bash
question='Read shipping.py and orders.json. List each shipping fee and explain the threshold.'
curl -sS http://127.0.0.1:7777/agents/agno-agent/runs -F "message=$question" -F stream=false
curl -sS http://127.0.0.1:7777/agents/claude-code-agent/runs -F "message=$question" -F stream=false
```

The small order costs $8 to ship. Both the $100 order and the larger order ship free. Compare the explanation of the boundary case with the condition in [shipping.py](../../06_coding_agents/data/sample_project/shipping.py).

Stop the server with Ctrl+C. Each example binds to loopback on port 7777. SQLite files under `tmp/` can contain prompts, results and traces. Keep them private.

## Serve one agent

Install `libs/agno[os,sqlite]` as above and just the packages for your row. Replace the filename in the launch command and check the ID with `/agents`. For DSPy and LangGraph, include the policy and order amounts in your question because those programs have no file tools.

| Script | Agent ID | Extra packages and access |
| --- | --- | --- |
| [Agno](agno_agent.py) | `agno-agent` | `openai` and `OPENAI_API_KEY` |
| [Claude Code](claude_agent.py) | `claude-code-agent` | [Claude SDK and login](../../06_coding_agents/01_claude/) |
| [Codex](codex_agent.py) | `codex-agent` | [Codex SDK and login](../../06_coding_agents/02_codex/). Uses the read-only sandbox. |
| [DSPy](dspy_agent.py) | `dspy-assistant` | `dspy` and `OPENAI_API_KEY` |
| [LangGraph](langgraph_agent.py) | `langgraph-chatbot` | `langgraph langchain-openai` and `OPENAI_API_KEY` before startup |
