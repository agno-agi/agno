# Read a saved preference

The [learning server](learnings_with_agentos.py) and the [REST client](rest_api_learnings.py) share one learning store. Start from the repository root with a dedicated development database. SQLite persists in `tmp/learnings.db`. Use only sample data.

Set `OPENAI_API_KEY` in the server terminal for the agent example. Answering the message and extracting preferences can incur separate charges. The manual example does not invoke a model.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai httpx
python cookbook/05_agent_os/11_learnings/learnings_with_agentos.py
```

In a second terminal, use the same environment. Leave `AGENT_OS_BASE_URL` unset to use the local server on port 7777.

```bash
python cookbook/05_agent_os/11_learnings/rest_api_learnings.py
```

Compare the reply with the saved profile and memory. The extractor decides what to retain. Try asking for a different response format.

To set a preference directly, run the client again with `--manual`.

```bash
python cookbook/05_agent_os/11_learnings/rest_api_learnings.py --manual
```

Look for the original name followed by the saved preference for numbered steps. PATCH replaces the content, so include the original identity and any other fields to keep.

Each invocation creates a fresh user ID and removes that user's learning records on exit. The agent session can remain in SQLite. Stop the server with Ctrl+C.

## REST surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/learnings` | List and filter records in a `{data, meta}` envelope. |
| `POST` | `/learnings` | Create one record; identity-keyed duplicates return `409`. |
| `GET` | `/learnings/users` | List owning user IDs and their latest update timestamps. |
| `DELETE` | `/learnings/users/{user_id}` | Delete every learning owned by one user. |
| `GET` | `/learnings/{learning_id}` | Fetch one record. |
| `PATCH` | `/learnings/{learning_id}` | Replace `content` and/or `metadata`. |
| `DELETE` | `/learnings/{learning_id}` | Delete one record. |

`user_profile`, `user_memory`, `session_context`, and `entity_memory` use
deterministic IDs derived from identity fields. Include those fields when
creating a record; for a user profile, retain `user_id` inside replacement
`content` so the learning store can deserialize it. PATCH does not change
identity fields. Other types such as `decision_log` use generated IDs and can
have multiple records per user.
