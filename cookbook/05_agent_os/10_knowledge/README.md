# Search an uploaded note

The [server](basic.py) gives an agent and the knowledge API access to the same SQLite and Chroma stores. The [client](rest_api_knowledge.py) uploads one workshop note and asks where the class meets. It uses the search API directly.

Run from the repository root. Use a disposable directory for the local stores if you already have data in `tmp/knowledge.db` or `tmp/knowledge_chroma`. Set `OPENAI_API_KEY` in the server terminal. Indexing and search send the sample text to OpenAI for paid embeddings. Startup creates the stores and leaves them available between runs.

```bash
uv pip install -e 'libs/agno[os,sqlite,chromadb]' openai httpx
python cookbook/05_agent_os/10_knowledge/basic.py
```

In another terminal with the same environment, run the client. Leave `AGENT_OS_BASE_URL` unset to use the local server on port 7777.

```bash
python cookbook/05_agent_os/10_knowledge/rest_api_knowledge.py
```

Look for the uploaded ID and a passage with **10 am in the Cedar room**. Try changing the class time. The client polls until the note is searchable and reports partial indexing. It requests deletion of its own upload when it finishes, including after a failed search. If interrupted, check the printed ID. Stop the server with Ctrl+C.

For [multiple knowledge bases](https://docs.agno.com/agent-os/knowledge/manage-knowledge), select the destination by `knowledge_id`.
