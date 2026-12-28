# Build and serve AgentOS applications

To start without a separate database server, try [a support conversation](#support-release-notes-and-approvals) with SQLite. Use dedicated development databases for PostgreSQL examples. Search, embedding and model requests can incur charges.

Run from the repository root in an activated environment. See [server setup](../#run-a-server) for the local address and shutdown instructions.

## Filter a release search

[Release notes](release_notes.py) serves a small knowledge base. Set `AGENTOS_DEMO_DB_URL` to a dedicated PostgreSQL database with pgvector enabled. Set `OPENAI_API_KEY`. Seeding sends sample text for embedding and saves the three notes in `demo_release_contents` and `demo_release_vectors`. Model and embedding calls can incur charges. Restart without `--seed` to reuse the data.

```bash
uv pip install -e "libs/agno[os,openai]" "psycopg[binary]" pgvector
python cookbook/99_docs/agent_os/applications/release_notes.py --seed
```

Use another terminal to ask for published notes from 2024 onward.

```bash
curl -fsS http://127.0.0.1:7777/agents/release-notes/runs \
  -F 'message=Search for API changes. Cite the sources.' -F 'stream=false' \
  --form-string 'knowledge_filters={"op":"AND","conditions":[{"op":"EQ","key":"status","value":"published"},{"op":"GT","key":"year","value":2023}]}'
```

Check the search result for pagination. Leave out the filter and compare the sources. The unfiltered result can also include API keys and draft batching. Client-supplied filters control search relevance. Enforce access to private content separately.

## Support, release notes and approvals

Install the server dependencies and set `OPENAI_API_KEY` in the server terminal. All three servers save conversations in SQLite. Model requests can incur charges.

```bash
uv pip install -e "libs/agno[os]" openai
python cookbook/99_docs/agent_os/applications/support_server.py
```

- [Support](support_server.py) serves `support`. Open [the API](http://127.0.0.1:7777/docs) and send two messages to `POST /agents/support/runs` with the same session ID. Try “Our plan has 53 seats” followed by “How many seats do we have?” Find the runs and traces in `tmp/support.db`.
- [Release editor](release_editor.py) serves `release-editor` and saves revisions in `tmp/releases.db`. Start it instead of the support server with `python cookbook/99_docs/agent_os/applications/release_editor.py`. Run the [Python client](release_revision.py) in another terminal. Use the printed session ID in the second command to revise the first response.
- [Approvals](approvals_app.py) serves `data-manager`. Run `python cookbook/99_docs/agent_os/applications/approvals_app.py` and request a simulated deletion for `demo-user`. Inspect the pending request in `GET /approvals`. Use the [approval guide](https://docs.agno.com/agent-os/approvals/overview) to reject it or approve and continue it. The tool only returns text. The decision persists in `tmp/approvals.db`.

```bash
python cookbook/99_docs/agent_os/applications/release_revision.py
python cookbook/99_docs/agent_os/applications/release_revision.py --session SESSION_ID
```

## Docs assistant and research team

[research_demo.py](research_demo.py) requires a dedicated PostgreSQL database with pgvector, write permission, `OPENAI_API_KEY` and access to `https://docs.agno.com/mcp` and web search. Set `AGENTOS_DEMO_DB_URL` to its `postgresql+psycopg://` connection URL. Set a private `OS_SECURITY_KEY` in both terminals. Leave other AgentOS authentication settings unset.

Startup can create tables. The optional `--seed` flag indexes one sample note and checks retrieval using paid embeddings. On later runs omit the flag to skip this preparation. The database retains notes, vectors and sessions.

```bash
uv pip install -e "libs/agno[os,postgres,pgvector,mcp]" openai ddgs
python cookbook/99_docs/agent_os/applications/research_demo.py --seed
```

In the second terminal, check the registered components and ask about the sample note.

```bash
curl -fsS http://127.0.0.1:7777/config -H "Authorization: Bearer $OS_SECURITY_KEY"
curl -fsS http://127.0.0.1:7777/agents/workshop-assistant/runs \
  -H "Authorization: Bearer $OS_SECURITY_KEY" \
  -F 'message=Where is the workshop and when does it start?' -F stream=false
```

Look for the Cedar room at 10 am. Try an Agno question to use the documentation tools. For web research, change the run path to `/teams/research-team/runs` and ask for a three-point comparison with source links.

## Manage two stores, a registry or a schedule

Use one server at a time. Each requires a dedicated PostgreSQL database. Set `AGENTOS_DEMO_DB_URL` to its `postgresql+psycopg://` connection URL. Enable pgvector for the knowledge and registry examples. Startup can create tables. Set `OPENAI_API_KEY` for embeddings, model calls and scheduled runs. Changes persist between launches.

```bash
uv pip install -e 'libs/agno[os,postgres,pgvector,scheduler]' openai ddgs
```

### Separate knowledge stores

[Manage Knowledge](https://docs.agno.com/agent-os/knowledge/manage-knowledge) uses [agentos_knowledge.py](agentos_knowledge.py). The optional `--seed` writes two notes using paid embeddings. Omit it to start without adding the samples.

```bash
python cookbook/99_docs/agent_os/applications/agentos_knowledge.py --seed
```

In another terminal, run `curl -fsS http://127.0.0.1:7777/config`. Look for `documents_knowledge` and `faq_knowledge` in `knowledge.knowledge_instances`. List each store with its ID. Compare the review policy with the release FAQ.

```bash
KNOWLEDGE_ID="paste-one-store-id"
curl -fsS "http://127.0.0.1:7777/knowledge/content?knowledge_id=$KNOWLEDGE_ID"
```

### Support catalog

[The Registry guide](https://docs.agno.com/agent-os/studio/registry) uses [registry_app.py](registry_app.py). Inspect the resources Studio authors can select. The support article store starts empty.

```bash
python cookbook/99_docs/agent_os/applications/registry_app.py
```

In a second terminal, look for `calculator` and `websearch`. Change `tool` to `workflow` to find the triage workflow.

```bash
curl -fsS 'http://127.0.0.1:7777/registry?resource_type=tool'
```

### Weekly ticket review

[The Scheduler guide](https://docs.agno.com/agent-os/scheduler/overview) uses [scheduler_app.py](scheduler_app.py). Use an empty database. The poller can run previously saved schedules and incur charges. The script registers an agent and a sample ticket tool. It creates no schedule by itself.

```bash
python cookbook/99_docs/agent_os/applications/scheduler_app.py
```

In a second terminal, try a single paid request before creating a weekly schedule. Expect ticket 42. Change the threshold to one day and look for both tickets. Disable any recurring schedule you create in the guide.

```bash
curl -fsS http://127.0.0.1:7777/agents/ticket-review/runs \
  -F 'message=List only tickets open for more than seven days.' -F stream=false
```
