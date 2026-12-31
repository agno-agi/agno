# AgentOS showcase

Serve a documentation assistant, a market researcher and a finance team on
one AgentOS. Use the same PostgreSQL database for sessions, traces, knowledge
and evaluations. Protected routes require the bearer token in `OS_SECURITY_KEY`.

## Files

| File | What it teaches |
|---|---|
| `_agents.py` | Creates Agno Assist, Sage and the pgvector knowledge base with the database supplied by the demo. |
| `_teams.py` | A finance Team combining Sage with a focused market-data specialist. |
| `demo.py` | One secured and traced AgentOS plus knowledge preparation and a stored accuracy evaluation. |

## Prerequisites

- Install the demo environment with `./scripts/demo_setup.sh`.
- Start PostgreSQL with pgvector on port 5532:

  ```bash
  ./cookbook/scripts/run_pgvector.sh
  ```

- Export `OPENAI_API_KEY` for Agno Assist, embeddings, the finance specialist,
  and the Team leader.
- Export `ANTHROPIC_API_KEY` for Sage and the accuracy judge.
- Export a private `OS_SECURITY_KEY`; protected REST requests must send it as
  a Bearer token.
- Keep internet access available for the Agno documentation page, web search,
  and Yahoo Finance.

Use a dedicated development database. Set `SHOWCASE_DB_URL` to override
the local database on port 5532. Starting the server opens the database and vector index.
Model and tool requests can incur charges.

## Run

From the repository root in your active environment, start the server and
[check access](#authenticate-and-discover-the-app). This command also works
when you already have an index and want to reuse it.

```bash
python cookbook/05_agent_os/24_showcase/demo.py
```

Set `SHOWCASE_PORT` to change the default port of 7777. Stop with Ctrl+C.

## Prepare the documentation and run an evaluation

On a fresh database, prepare the index before asking Agno Assist a question.
Stop the previous server and run the command below. Every use of `--prepare`
can incur embedding and model charges, even when the page is already indexed.

```bash
python cookbook/05_agent_os/24_showcase/demo.py --prepare
```

Before serving requests, the script performs three steps.

1. Insert `https://docs.agno.com/agent-os/introduction.md` into the PostgreSQL
   content table and pgvector table, using `skip_if_exists=True` to avoid a
   duplicate row when the URL-derived content ID is already stored.
2. Query pgvector and require at least one documentation match.
3. Run `AgentOS Documentation Accuracy` with Agno Assist and a Claude judge,
   then store the result before serving port 7777 by default.

## Authenticate and discover the app

An anonymous request is rejected:

```bash
curl -i http://127.0.0.1:7777/config
```

The root page, `GET /health`, and `GET /info` remain public for discovery and
health checks.

Supply the security key to discover the two Agents and one Team:

```bash
curl \
  -H "Authorization: Bearer ${OS_SECURITY_KEY}" \
  http://127.0.0.1:7777/config
```

The same header is required for runs, sessions, knowledge, traces, and
evaluation endpoints.

## Prompts to try

| Component | Prompt |
|---|---|
| Agno Assist | `Which three component types can AgentOS serve? Link the relevant documentation.` |
| Sage | `Give me current context and market data for NVDA, separating facts from interpretation.` |
| Finance Team | `Compare MSFT and GOOGL fundamentals and recent news in a concise table.` |

Agno Assist is the RAG path: it searches the indexed documentation before
answering. Sage uses `WebSearchTools` for current context and `YFinanceTools`
for market data. The Finance Team delegates to Sage and its market specialist,
then reconciles both member responses.

## Inspect the result

After connecting `http://127.0.0.1:7777` to
[the AgentOS control plane](https://os.agno.com/) with the security key,
inspect:

- **Agents and Teams** for `agno-assist`, `sage`, and `finance-team`.
- **Knowledge** for the `Agno Documentation` instance and indexed introduction.
- **Sessions** after trying the three prompts.
- **Traces** for the Agent, model, tool, and Team spans created by those runs.
- **Evals** for the stored `AgentOS Documentation Accuracy` result.

The equivalent authenticated REST surfaces are `GET /config`,
`GET /knowledge/content`, `GET /sessions`, `GET /traces`, and
`GET /eval-runs`.

## Shutdown

Stop the server with `Ctrl-C`. The PostgreSQL data remains available for the
next run; stop the shared pgvector container only if you started it solely for
this lesson.
