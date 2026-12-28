# Test log

## 28 December 2026 · Six local AgentOS apps

**PASS** In both interpreters the six launchers imported without serving, then passed loopback host and port checks with Uvicorn intercepted. In-process requests returned all seven advertised agent entries across the six apps and each detail route. Checked the shipping file read, Claude tool selection and Codex sandbox. Scripted DSPy and LangGraph predictions returned the sample fees. No provider logins or live runs. FastAPI warned about a duplicate get_config operation ID while generating the schema.

## 25 December 2026 · Local service checks

### dspy_agent.py and langgraph_agent.py

**Status:** PASS (local HTTP)

**Description:** Started each AgentOS app on an isolated loopback port with temporary storage under development and demo Python.

**Result:** Both servers exposed their agent list and detail routes. A non-streaming run returned the expected text and created the corresponding SQLite database. DSPy used the configured agent-scoped model and LangGraph ran its compiled node. The DSPy predictor and LangChain model response were simulated. Development Python used the demo package directory for missing dependencies.

## 25 December 2026 · Imports and local app construction

Both development and demo Python imported each module in its own process
without credentials. Each app created an empty `tmp/` directory during
construction. An in-process request to `GET /agents` opened
`tmp/agentos.db` in the disposable working directory. The list and each
advertised agent's detail endpoint returned HTTP 200. The OpenAPI schema
included the run endpoint. No model, external tracer, CLI, shell tool,
file operation tool or agent run was invoked. No server port was opened.

### [agno_agent.py](agno_agent.py)

**Status:** PASS (offline app check)

**Description:** Inspect the native agent, workspace and tracing configuration.

**Result:** Registered `agno-agent`. The workspace used the temporary
directory. Write, edit, delete and command execution were marked for
confirmation. Enabling database tracing installed the local tracer and
printed a setup message. Import created no database file.

### [claude_agent.py](claude_agent.py)

**Status:** PASS (offline app check)

**Description:** Inspect the Claude adapter before launching a run.

**Result:** Registered `claude-code-agent` with `acceptEdits`, the configured
`Read`, `Edit` and `Bash` approvals and a ten-turn limit. The local database
tracer logged its setup without opening the database during import.
Claude Code was never launched.

### [codex_agent.py](codex_agent.py)

**Status:** PASS (offline app check)

**Description:** Inspect the Codex adapter and working directory.

**Result:** Registered `codex-agent` with `workspace-write` and the
disposable directory as its working directory. The import was quiet, with
tracing off and no database file. Codex was never launched.

### [multi_framework_agentos.py](multi_framework_agentos.py)

**Status:** PASS (offline app check)

**Description:** Check both agent registrations on one app.

**Result:** The same app exposed `agno-agent` and `claude-code-agent`.
The workspace confirmation settings and Claude tool approvals matched their
individual examples. The local tracer logged its setup once on import
without opening the database.
