# Research with Parallel

## Find a product launch

Run [one search](quickstart.py) from the repository root in an activated environment. Install the clients and set `PARALLEL_API_KEY` and `OPENAI_API_KEY`. Both services can incur charges. Use public data you can share with both providers.

```bash
uv pip install agno openai 'parallel-web>=1.3.2'
python cookbook/92_integrations/parallel/quickstart.py
```

Open the cited page and check that the launch date matches the announcement. Change the question to research another product.

## Choose a research method

Substitute a filename in the command above. The Task API starts a research job that can continue after the script stops. Check your account for existing jobs before repeating a request.

| Example | What to try |
| --- | --- |
| [Extract two pages](extract_content.py) | Compare the homepage with the developer guide. Check which URL supports each API description. |
| [Request a report](deep_research.py) | Follow a Task API run from creation to the cited result. Check the run ID if the report is still pending. |
| [Continue a conversation](research_assistant.py) | Check how the assistant resolves “of those” in the second question. SQLite keeps sessions and memories in `tmp/parallel_assistant.db`. |
| [Combine company policy and web search](web_plus_knowledge.py) | Install `chromadb`. The first answer should mention two independent sources and a review date. The second should cite a recent announcement. The sample policy uses OpenAI embeddings and an in-memory Chroma collection. |
| [Delegate a briefing](research_team.py) | Compare the web researcher's sources with the report from the deep researcher. The team can start a paid research task. |
| [Run two ordered steps](research_workflow.py) | Check that URLs from Gather Sources survive in the final brief. SQLite stores the run in `tmp/parallel_workflow.db`. |

Install `sqlalchemy` for the SQLite examples. Use a fresh working directory or a new session ID to start a separate conversation. See the [Parallel toolkit examples](../../91_tools/parallel/) for individual operations.

## Track changes over time

Preview the [daily monitor](competitive_intel_monitor.py) locally. With no flags the script needs no credentials and makes no requests.

```bash
python cookbook/92_integrations/parallel/competitive_intel_monitor.py
```

Set `PARALLEL_API_KEY` for the following options. The script calls the Monitor API directly, without a model.

- Use `--list` to check active monitors.
- Add `--create` only to start a **recurring paid job**. Save its ID. Each invocation can create another monitor. Check the dashboard if a request times out.
- Run with `--events ID` to read changes for that monitor. A new monitor may have no events.

Cancel the monitor in Parallel when you finish. Stopping Python leaves it running.

## Serve the research agent

Install `"agno[os]"` and use both keys from the search example. Start [the local app](agent_os_app.py) with the following command.

```bash
python cookbook/92_integrations/parallel/agent_os_app.py
```

Find `Parallel Research Agent` in [the configuration](http://127.0.0.1:7777/config) and submit a question through [the API docs](http://127.0.0.1:7777/docs). This local server has no authentication. Stop it with Ctrl+C. The session history stays in `tmp/parallel_os.db`.
