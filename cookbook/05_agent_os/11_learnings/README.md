# Read a saved preference

## Edit a profile without a model key

Start the [learning server](learnings_with_agentos.py) from the repository root in an activated environment. Use only fictional data. This local server saves data in `tmp/learnings.db`.

```bash
uv pip install -e "libs/agno[os,sqlite]" openai httpx
python cookbook/05_agent_os/11_learnings/learnings_with_agentos.py
```

In a second terminal with the same environment, run the [REST client](rest_api_learnings.py). Leave `AGENT_OS_BASE_URL` unset to use the local server on port 7777.

```bash
python cookbook/05_agent_os/11_learnings/rest_api_learnings.py --manual
```

Look for Mira Chen’s name before the update and her preference for numbered steps afterward. The client keeps the name and user ID in the PATCH request because it replaces the whole `content` object. Try changing the preference to a table.

## Compare what an agent remembers

Stop the server with Ctrl+C. Set `OPENAI_API_KEY` privately in the server terminal and restart it. Answering the message and extracting preferences can incur separate charges. Run the client without the flag.

```bash
python cookbook/05_agent_os/11_learnings/rest_api_learnings.py
```

Compare the reply with the saved profile and memory. The extractor decides what to retain. The client reports when it finds no records.

Each invocation creates a fresh user ID and requests deletion of that user’s learnings when it finishes. The agent session can remain in SQLite. Stop the server with Ctrl+C.

## REST surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/learnings` | List and filter records in a `{data, meta}` envelope. |
| `POST` | `/learnings` | Create one record. Identity-keyed duplicates return `409`. |
| `GET` | `/learnings/users` | List owning user IDs and their latest update timestamps. |
| `DELETE` | `/learnings/users/{user_id}` | Delete every learning owned by one user. |
| `GET` | `/learnings/{learning_id}` | Fetch one record. |
| `PATCH` | `/learnings/{learning_id}` | Replace `content` and/or `metadata`. |
| `DELETE` | `/learnings/{learning_id}` | Delete one record. |

`user_profile`, `user_memory`, `session_context`, and `entity_memory` use
deterministic IDs derived from identity fields. Include those fields when
creating a record. For a user profile, retain `user_id` inside replacement
`content` so the learning store can deserialize it. PATCH does not change
identity fields. Other types such as `decision_log` use generated IDs and can
have multiple records per user.
