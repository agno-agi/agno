# Research with Parallel

Start with [one search](01_quickstart.py). Use the [demo environment](../../../scripts/demo_setup.sh)
and set `PARALLEL_API_KEY` and `OPENAI_API_KEY`. Both services can incur charges.
From the repository root, install the Parallel client and run the example.

```bash
uv pip install --python .venvs/demo/bin/python 'parallel-web>=1.0'
.venvs/demo/bin/python cookbook/92_integrations/parallel/01_quickstart.py
```

Check the release date and source in the answer. Change the question to look
up a different product.

## Choose a research method

| File | Focus |
|------|-------|
| [`01_quickstart.py`](./01_quickstart.py) | Minimal research agent (Search) |
| [`02_extract_content.py`](./02_extract_content.py) | Read specific URLs with the Extract API |
| [`03_deep_research.py`](./03_deep_research.py) | Cited reports with the Task API |
| [`04_research_assistant.py`](./04_research_assistant.py) | Persistent assistant (DB, session, memory) using every agent API |
| [`05_web_plus_knowledge.py`](./05_web_plus_knowledge.py) | Hybrid: Parallel live web + Agno Knowledge (vector RAG) |
| [`06_research_team.py`](./06_research_team.py) | A Team of Parallel-backed agents |
| [`07_research_workflow.py`](./07_research_workflow.py) | A deterministic gather-then-synthesize pipeline |
| [`08_competitive_intel_monitor.py`](./08_competitive_intel_monitor.py) | Monitor API as a standing intelligence desk |
| [`09_agent_os_app.py`](./09_agent_os_app.py) | Deploy a research agent as an AgentOS app |

For individual tool calls, see the [Parallel toolkit examples](../../91_tools/parallel/).

**Storage and service effects.** The assistant, workflow and server use SQLite
under `tmp/`. The knowledge example needs `chromadb`, downloads a sample PDF
and writes embeddings to `tmp/chromadb`. The monitor example can create a
recurring daily job. Check existing monitors before running it again and cancel
the new monitor in Parallel after the test.

## Serve the research agent

[09_agent_os_app.py](09_agent_os_app.py) exposes the agent on port 7777.
Start it with the same keys and the AgentOS dependencies in the demo environment.

```bash
.venvs/demo/bin/python cookbook/92_integrations/parallel/09_agent_os_app.py
```

Open [the configuration](http://localhost:7777/config) and look for
`Parallel Research Agent`. Use [the API docs](http://localhost:7777/docs)
to submit a question. Stop the server with Ctrl+C.
