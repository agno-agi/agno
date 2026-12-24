# Manage tasks from chat

Both examples run a local AgentOS with Super Agent and a durable queue.
Use the [demo environment](../../../../scripts/demo_setup.sh) and
[a dedicated PostgreSQL instance](../../../scripts/run_pgvector.sh).
Set `OPENAI_API_KEY`. Messages and agent runs go to OpenAI and may incur
charges. The sample billing tools do not contact AWS.

| Try this | What to look for |
| --- | --- |
| [Write release notes](release_notes.md) | Compare starting a task now, adding it for later and reviewing a proposal |
| [Investigate an export](investigate_export.md) | Keep chatting while work runs, then send a decision back to the worker |

Start one server at a time from the repository root. Connect the AgentOS UI
to `http://127.0.0.1:7777` and open Super Agent. Keep these unauthenticated
examples on loopback. Stop the server with Ctrl+C.

By default each server uses its own schema in `postgresql+psycopg://ai:ai@localhost:5532/ai`.
Set `COMPANY_DB_URL` to use another development database. Tasks and chat
history persist. Use the latest task ID when repeating the examples.
