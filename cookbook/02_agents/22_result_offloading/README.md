# Result Offloading

A single large search result can fill the conversation. Sending it back to
the model on every turn takes up context and increases the cost of the run.

`Agent(offload_tool_results=True)` makes the transcript hold a pointer instead
of a payload. A result longer than 16,000 characters is written to the database
and the message gets an envelope:

```
<result id="res_a91c4f20b3" tool="fetch_catalog" lines="4000" size="142.9KB">
{first 20 lines / 1200 chars of the result}
</result>
Full result stored; read with read_result("res_a91c4f20b3") or search_result("res_a91c4f20b3", pattern).
```

The agent gets `read_result` and `search_result` to go back for the rest.
Nothing is summarized away, there is no model call on the write path, and
every read back is capped. Substitution happens before the tool message is
built, so the persisted session row carries the envelope too.

Search returns multiple matches even when a JSON response occupies one line.
Use a match's line number and `start_char` with `read_result(max_chars=2000)`
to retrieve a focused passage. The same parameter is available on
`ResultStore.read` and `aread`; it is clamped to 1–16,000 characters and
defaults to 16,000. The full stored payload remains unchanged.

Pass a `ResultStore` to change the defaults:

```python
from agno.offload import ResultStore

Agent(offload_tool_results=ResultStore(threshold_chars=8000, ttl_seconds=86400))
```

`threshold_chars` defaults to 16,000, which is one `read_result` page. Below
that a stored result costs more to read back than it did inline.

**Never offloaded:** failed tool calls (the model needs the error text verbatim
to self-correct), results under the threshold, `read_result` /
`search_result`'s own output, a result that ends the run, and media. Only the
message text is replaced; images, videos, audio and files come through
untouched.

**Failure is loud, never silent.** If the write is refused or the backend
errors, the envelope says so and carries a head and tail preview instead of a
pointer, and the run continues.

**Requirements.** Offloading needs `SqliteDb` or `PostgresDb`; stored payloads
go through the sync filesystem backend. On any other database the setting is
honoured as off, with one warning naming the database.

**Where it is stored.** The session row holds the envelope only. The full text
goes to AgentFS (`agno_fs`: the same SQLite file as the sessions, or the
schema `fs` on PostgreSQL, shared by every `db_schema`), and one index row per
result goes to `agno_tool_results` in your schema, with the payload's
namespace and path, its size, a preview and an optional expiry. `ResultStore`
sets the threshold, the preview, the lifetime, and with `fs=` any AgentFS
backend for payloads. Deleting a session removes its index rows and payloads.

Teams offload member answers the same way: see
[`../../03_teams/27_result_offloading/`](../../03_teams/27_result_offloading/).

| Example | What it shows |
|---|---|
| [`01_offload_tool_results.py`](./01_offload_tool_results.py) | Find SKU-00042 in a 4,000-row catalog and compare the original size with the saved preview. |
| [`02_result_store.py`](./02_result_store.py) | `ResultStore` used directly: offload, read a page, search, `live_ids()`, paging through a whole payload, cleanup. |
| [`03_where_results_live.py`](./03_where_results_live.py) | The three places a result lands: the envelope in the session row, the index row in `agno_tool_results`, the payload in AgentFS (`agno_fs`), counted with plain SQL. |
| [`04_custom_store_settings.py`](./04_custom_store_settings.py) | Threshold, preview size and a one-hour lifetime through `ResultStore(...)`; the bound copy on `agent.result_store`; the expiry sweep. |
| [`05_payloads_on_disk.py`](./05_payloads_on_disk.py) | `ResultStore(fs=...)` sends payloads to a local directory while the index stays on the db; the delete cascade removes the files. |
| [`06_postgres_layout.py`](./06_postgres_layout.py) | PostgreSQL: the index in your `db_schema`, the payload table in the shared `fs` schema, queried side by side. Set `OFFLOAD_DB_URL` as described below. |
| [`07_delete_session_cascade.py`](./07_delete_session_cascade.py) | Two users, two sessions: a delete as the wrong user removes nothing, the right user's delete takes session, index row and payload together. |
| [`08_focused_readback.py`](./08_focused_readback.py) | Model-free sync/async search and small excerpts from a large single-line JSON response, using a temporary database. |

## Run an example

Start with the two model-free examples. Run these commands from the repository root with the demo environment installed.

```bash
.venvs/demo/bin/python cookbook/02_agents/22_result_offloading/02_result_store.py
.venvs/demo/bin/python cookbook/02_agents/22_result_offloading/08_focused_readback.py
```

For 01 and 03 through 07, set `OPENAI_API_KEY`. Model calls can incur charges.
The SQLite examples use temporary storage. Example 05 also writes a file in a temporary directory.

```bash
.venvs/demo/bin/python cookbook/02_agents/22_result_offloading/01_offload_tool_results.py
```

For 06, install `psycopg[binary]` and set `OFFLOAD_DB_URL` to a SQLAlchemy URL starting with
`postgresql+psycopg://` for a disposable PostgreSQL database. The script creates tables in
`ai` and `fs`. It gives each run a unique session ID and deletes that session after the lookup.
Tables remain in place. Discard the test database when you finish.

### Follow a search match

Run [the focused readback example](08_focused_readback.py) without credentials. The two offsets refer to different hits on the same JSON line. Both excerpts should include `AGENTIC`. Change `matches[-1]` to `matches[0]` in both places to read the introduction instead.
