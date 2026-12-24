# Agno Cookbooks

Hundreds of examples. Copy, paste, run.

## Where to Start

**New to Agno?** Start with [00_quickstart](./00_quickstart) — it walks you through the fundamentals, with each cookbook building on the last.

**Want to build a complete app?** Browse [01_examples](./01_examples).
Try the [metrics desk](./01_examples/metrics_desk), give an agent
[project notes](./01_examples/second_brain), share a
[decision log](./01_examples/team_brain) or build a [wiki](./01_examples/wiki).

**Following a guide?** Find the [runnable documentation examples](./99_docs) or look up a page in the [example index](./99_docs/INDEX.md).

---

## Build by Use Case

### I want to build a single agent
[02_agents](./02_agents) — The atomic unit of Agno. Start here for tools, RAG, structured outputs, multimodal, guardrails, and more.

### I want agents working together
[03_teams](./03_teams) — Coordinate multiple agents. Async flows, shared memory, distributed RAG, reasoning patterns.

### I want to orchestrate complex processes
[04_workflows](./04_workflows) — Chain agents, teams, and functions into automated pipelines.

### I want to deploy and manage agents
[05_agent_os](./05_agent_os) — Deploy to web APIs, Slack, WhatsApp, and more. The control plane for your agent systems.

### I want to run work through Super Agent
[07_super_agent](./07_super_agent) — Discover agents, delegate a slow investigation and get notified when it finishes.

### I want to manage ongoing work
[08_company_os](./08_company_os) — Give AgentOS a Goal, manage a Project and review release notes on demand.

---

## Deep Dives

### Storage
[06_storage](./06_storage) — Give your agents persistent storage. Postgres and SQLite recommended. Also supports DynamoDB, Firestore, MongoDB, Redis, SingleStore, SurrealDB, Valkey, and more.

### Knowledge & RAG
[07_knowledge](./07_knowledge) — Give your agents information to search at runtime. Covers chunking strategies (semantic, recursive, agentic), embedders, vector databases, hybrid search, and loading from URLs, S3, GCS, YouTube, PDFs, and more.

### Learning
[15_learning](./15_learning) — Unified learning system for agents. Decision logging, preference tracking, and continuous improvement.

### Evals
[09_evals](./09_evals) — Measure what matters: accuracy (LLM-as-judge), performance (latency, memory), reliability (expected tool calls), and agent-as-judge patterns.

### Reasoning
[10_reasoning](./10_reasoning) — Make agents think before they act. Three approaches:
- **Reasoning models** — Use models pre-trained for reasoning (o1, o3, etc.)
- **Reasoning tools** — Give the agent tools that enable reasoning (think, analyze)
- **Reasoning harness** — Set `reasoning_model` for chain-of-thought with a separate thinking model

### Memory
[14_memory](./14_memory) — Agents that remember. Store insights and facts about users across conversations for personalized responses.

### Context
[12_context](./12_context) — Plug an external source into an agent as a natural-language tool. Local directories, project workspaces, the web via Exa, databases, Slack, Google Drive, and MCP servers, all behind one `ContextProvider` API.

### FileSystem
[13_filesystem](./13_filesystem) — Give your agent a durable, private filesystem for its own working state: records of what it has processed, decisions, progress checkpoints. Database-backed by default, local disk optional.

### Skills
[17_skills](./17_skills) — Load a code review skill into an agent or a team, then try its reference files and scripts.

### Code Mode
[18_code_mode](./18_code_mode) — Run fixed Python cells, call tools from a kernel and save session variables. Start with the example that needs no model.

### Models
[90_models](./90_models) — 40+ model providers. Gemini, Claude, GPT, Llama, Mistral, DeepSeek, Groq, Ollama, vLLM — if it exists, we probably support it.

### Tools
[91_tools](./91_tools) — Extend what agents can do. Web search, SQL, email, APIs, MCP, Discord, Slack, Docker, and custom tools with the `@tool` decorator.

### Components as Config
[34_components](./05_agent_os/34_components) — Save agents, teams and workflows to a database and load them back, so a running system can be versioned, shared and restored.

### Environments
[22_environments](./22_environments) — Verification and dataset generation. Run an agent K times against hard tasks, score every attempt, read the pass-rate grid, and export the passing trajectories as a fine-tuning dataset.

### Data Labeling
[data_labeling](./data_labeling) — Agents for labeling, classification, and synthetic data generation, from single-label prompts to juries and DPO pair generation.

### Harnesses and Other Frameworks
[frameworks](./frameworks) — Run Claude, Codex, LangGraph, DSPy and Antigravity through Agno and AgentOS. Each integration keeps its starting examples, advanced patterns and test results together.

### Integrations
[92_integrations](./92_integrations) — Partner integrations. [Parallel](https://parallel.ai) for web-scale search, extraction, and deep research; SurrealDB for agent memory.

### Gemini 3
[gemini_3](./gemini_3) — The same progressive build as the quickstart, on Google Gemini end to end.

### Observability
[24_observability](./24_observability) — Trace and monitor agents, teams, and workflows: Langfuse, Arize Phoenix, AgentOps, LangSmith, MLflow, Weave, Logfire, and more (via OpenInference, OpenLIT, and autolog).

### Performance
[performance](./performance) — The canonical framework-overhead benchmark suite: instantiation, run loop, cold imports and memory footprint, measured with in-process mock models (no network, no keys), plus cross-framework comparisons (LangGraph, PydanticAI, CrewAI) and an HTML report generator. For `PerformanceEval` API examples see [09_evals](./09_evals).

## Quality Standard

Start with the [five reference examples](./STYLE_GUIDE.md#start-with-a-working-example).
Open each script with a short docstring explaining what the reader will do. Include
prerequisites, a command to run, the expected result and one variation in the folder's
`README.md`. Record what you ran and what you observed in `TEST_LOG.md`.

Check cookbook Python structure pattern:

```bash
python3 cookbook/scripts/check_cookbook_pattern.py --base-dir cookbook/00_quickstart
```

Preview the reviewed examples in a folder before you run them. The runner skips
unlisted scripts and excludes paid model calls from the default batch.

```bash
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os -r --dry-run
python cookbook/scripts/cookbook_runner.py cookbook/08_company_os -r --batch --json-report .context/cookbook-run.json
```

Add `--include-models` to both commands to include reviewed model examples.
Running a specific Python file bypasses the batch list. Check the folder README
for prerequisites and side effects. See the [runner guide](./scripts/README.md)
for selection rules and test reports.

---

## Contributing

We're always adding new cookbooks. Want to contribute? See [CONTRIBUTING.md](../CONTRIBUTING.md).
