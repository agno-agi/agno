# Search large tool results

Read five lines from a 2,000-line report, then find a sentence inside a single line of JSON. Both examples use temporary SQLite storage and run without an API key.

From the repository root in an activated environment, run

```bash
uv pip install -e 'libs/agno[sqlite]'
python cookbook/02_agents/20_result_offloading/result_store.py
python cookbook/02_agents/20_result_offloading/focused_readback.py
```

- [Page through the report](result_store.py). The first page ends on line 5. Follow `next_start_line` from 6 until it becomes `None`. After cleanup the list of live IDs should be empty.
- [Read a search hit](focused_readback.py). Both matches are on line 1 at different character offsets. The sync and async excerpts should both include `AGENTIC`. Change `matches[-1]` to `matches[0]` in both places to read the introduction.

## Give an agent a catalog

Set `OPENAI_API_KEY` for the remaining examples. Model requests can incur charges. The catalog and other datasets are generated locally. The model receives previews and any passages it requests.

```bash
uv pip install openai
python cookbook/02_agents/20_result_offloading/offload_tool_results.py
```

[Find SKU-00042](offload_tool_results.py) in warehouse C. The catalog has 4,000 rows. Compare the size of the saved tool message with the original. The answer is outside the preview, so the agent needs to search the saved result.

With `offload_tool_results=True`, Agno stores eligible text longer than 16,000 characters and puts a preview and result ID in the conversation. The agent can use `search_result` to find matches and `read_result` to fetch a passage. To read a small excerpt, pass the match's line number and character offset as `start_line` and `start_char`. Both `ResultStore.read` and `aread` accept `max_chars` from 1 to 16,000, with 16,000 as the default.

Errors, results that end the run and the read and search tools' own replies stay in the conversation. Only text is replaced. Media stays attached. If a write fails, the message reports the failure with samples from the start and end of the result. The run can continue.

## Inspect storage and cleanup

Run any of these independently. They use in-memory SQLite. The shipping example also creates a temporary directory.

```bash
python cookbook/02_agents/20_result_offloading/where_results_live.py
python cookbook/02_agents/20_result_offloading/custom_store_settings.py
python cookbook/02_agents/20_result_offloading/payloads_on_disk.py
python cookbook/02_agents/20_result_offloading/delete_session_cascade.py
```

| Example | What to check |
| --- | --- |
| [Find a failed request](where_results_live.py) | Order 777 returned status 500. The session holds the preview, `agno_tool_results` holds the index and `agno_fs` holds the full log. Check that the recovered log matches the original. |
| [Expire inventory data](custom_store_settings.py) | A custom `ResultStore` lowers the threshold to 4,000 characters and limits the preview to three lines and 200 characters. The agent binds a copy to its database. The sweep uses a timestamp 61 minutes in the future to expire the one-hour result. |
| [Keep files on disk](payloads_on_disk.py) | Shipment 00942 needs cold storage. Deleting the session removes both the index row and the file. |
| [Delete one user's results](delete_session_cascade.py) | Bob's attempt leaves Alice's tickets intact. After Alice deletes her session, Bob still has one index row and one file. |

## Compare PostgreSQL schemas

Offloading needs `SqliteDb` or `PostgresDb`. With an unsupported database Agno issues a warning and leaves offloading disabled.

Set `OFFLOAD_DB_URL` to a SQLAlchemy URL starting with `postgresql+psycopg://` for a **disposable PostgreSQL database**. The example creates tables in the `ai` and `fs` schemas. It deletes its own session after the lookup. Tables and interrupted runs can remain, so discard the database when finished.

```bash
uv pip install 'psycopg[binary]'
python cookbook/02_agents/20_result_offloading/postgres_layout.py
```

[Locate employee-1200](postgres_layout.py) in the sales department working remotely. The index lives in `ai.agno_tool_results`. The payload lives in `fs.agno_fs`, shared across database schemas. Look for zero matching payload rows after deletion.

For large member responses, see [Team result offloading](../../03_teams/28_result_offloading/).
