# AgentOS File System

## Try a local store

From the repository root, activate the demo environment and start one server.

```bash
uv pip install -e "libs/agno[os,sqlite]" openai
python cookbook/05_agent_os/29_filesystem/read_only_consumer.py
```

In another terminal, inspect the shared store and read the sample record.
Neither request calls a model.

```bash
curl -fsS http://127.0.0.1:7777/filesystem/namespaces
curl -fsS "http://127.0.0.1:7777/filesystem/content?filesystem_id=research/decisions&path=decisions/2026-09.md"
```

Use the same command with one of these filenames to compare stores.

| File | Check |
|---|---|
| `custom_filesystem.py` | The agent has the explicit namespace `agents/research-agent`. |
| `local_filesystem.py` | The `research` namespace uses a directory under `tmp/agent-files`. |
| `multiple_filesystem.py` | Three agents share that local store. The fourth has a separate managed store. |
| `multiple_stores_agent.py` | The analyst reads the handbook and has a separate writable drafts store. |
| `multiple_stores_per_agent.py` | Hand-picked toolkits route reads to the handbook and writes to drafts. |
| `os_level_filesystem.py` | The declared handbook appears even though no agent holds it. |
| `read_only_consumer.py` | Only the recorder has tools to edit decisions. |

These seven demos expose `app()` factories. Sample records are added only
when missing. SQLite state persists under `tmp/`. The two local directory
examples share files and the first three examples share `tmp/filesystem.db`.
Use a private working directory with synthetic data. Keep the demo server
on loopback. A read-only agent toolset does not protect the API from callers
who can run a different agent. Set `OPENAI_API_KEY` only for model runs,
which can incur charges. Stop with Ctrl+C before switching examples.

## Find a file in three stores

Stop the previous server. Leave `JWT_VERIFICATION_KEY`, `FILESYSTEM_CONFIG_MODE`
and `FILESYSTEM_POSTGRES_URL` unset for this local example.

```bash
python cookbook/05_agent_os/29_filesystem/multiple_type_filesystem.py
```

In another terminal, ask for the stores named `analyst/drafts`. All three
contain `q3-review.md`. The namespace alone is ambiguous, so the second
request returns HTTP 409.

```bash
base=http://127.0.0.1:7777/filesystem
curl -fsS "$base/namespaces?query=analyst/drafts"
curl -i "$base/content?filesystem_id=analyst/drafts&path=q3-review.md"
```

Use each returned `id` as the `filesystem_id` to read the three versions.

```bash
curl -fsS "$base/content?filesystem_id=analyst/drafts:filesystem-db:agno_fs&path=q3-review.md"
curl -fsS "$base/content?filesystem_id=analyst/drafts:archive-db&path=q3-review.md"
curl -fsS "$base/content?filesystem_id=analyst/drafts:filesystem-db:alternate_fs&path=q3-review.md"
```

Compare the draft, the archived copy in a second database and the alternate
copy in a different table of the first database. The server keeps edits across
restarts. Stop with Ctrl+C. Set `FILESYSTEM_CONFIG_MODE=empty` and restart
to see an empty namespace list.

Set `FILESYSTEM_POSTGRES_URL` to add a PostgreSQL store. For the optional
user isolation example, set `JWT_VERIFICATION_KEY` to a disposable HS256
secret and use a short-lived token with subject `alice` or `bob`, audience
`filesystem-config-os` and scopes `config:read`, `agents:read` and
`filesystem:read`.

## Postgres and managed stores

Run one demo at a time from the repository root. Each binds to
`127.0.0.1:7777`. Stop it with Ctrl+C. Use a dedicated PostgreSQL database,
since AgentOS can create tables and persist conversations and files.
`./cookbook/scripts/run_pgvector.sh` starts the local demo database on port 5532.
`basic.py` and `with_user_isolation.py` also accept a `DATABASE_URL` override.
Set `OPENAI_API_KEY` before running an agent. Model calls can incur charges.

```bash
uv pip install -e 'libs/agno[os,pages]' cryptography openai
```

Use `basic.py` for an agent-managed namespace or `postgres_filesystem.py` for
an explicit one. Ask the agent to save a short note. Open File System to find
it under `filesystem-agent` or `agents/research-agent` respectively. Each
namespace is shared by users of that example. Changing the namespace does
not migrate earlier notes.

```bash
python cookbook/05_agent_os/29_filesystem/basic.py
python cookbook/05_agent_os/29_filesystem/postgres_filesystem.py
```

`basic.py` enables durable files with one agent setting.

```python
Agent(id="filesystem-agent", db=db, filesystem=True)
```

You can also supply a configured filesystem directly:

```python
from agno.fs import FileSystem

fs = FileSystem(db, namespace="agents/research-agent")
agent = Agent(id="research-agent", db=db, filesystem=fs)
```

The explicit form keeps the supplied backend, namespace, and limits. The
application owns its isolation policy; AgentOS only derives a namespace for the
managed `filesystem=True` shorthand.

### Search published pages and save notes

`knowledge_fs.py` sets up the PostgreSQL page store and pgvector index on
startup. It reuses existing content by default. For the first import, add
`--sync-pages` to fetch the Agno docs and pay for OpenAI embeddings. A sync
can update or remove previously mirrored pages. Use a disposable database.
A partial sync stops startup. Inspect the report before retrying.

```bash
python cookbook/05_agent_os/29_filesystem/knowledge_fs.py --sync-pages
```

Ask "How do I run an agent? Cite your source and save a short note."
The agent reads `product-docs` and writes to `working-notes`. Both are
shared. Start the same script without the flag to reuse the index.

### Compare two users

Set `JWT_VERIFICATION_KEY` to your test issuer's RSA public PEM. Keep its
private key with the issuer. Use two short-lived RS256 tokens with different
`sub` values and `aud` set to `isolated-files-os`. Give both users
`agents:read`, `agents:run` and `filesystem:read` scopes. See the
[local issuer example](../07_security/asymmetric_keys.py) for token creation.

```bash
python cookbook/05_agent_os/29_filesystem/with_user_isolation.py
```

Ask the personal assistant to save `notes/preferences.md` for one user.
Set `TOKEN` to each test token in turn and compare the listings.

```bash
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:7777/filesystem/files
```

Files are stored under `tmp/agent-files` in separate user partitions of
`research`. The server still uses PostgreSQL for sessions. Use ordinary
accounts here because administrators can inspect other users' partitions.

## Permissions and several stores

`filesystem` takes `True`, a `FileSystem`, or a list of them. What an agent may do
with a store is set on the `FileSystem`: `read_only`, `allow_delete`, `include_tools`
and `instructions`. A consumer that must never change the records gets the three
read tools only (`read_only_consumer.py`):

```python
decisions = FileSystem(db, namespace="research/decisions")
decisions_read_only = FileSystem(db, namespace="research/decisions", read_only=True)
recorder = Agent(id="recorder", db=db, filesystem=decisions)
answerer = Agent(id="answerer", db=db, filesystem=decisions_read_only)
```

Both objects point at the same files; the options only shape the agent's tools,
never the `FileSystem`'s own `read()` and `write()`. They are stored with the
agent config.

An agent with several stores lists them, `filesystem=[drafts, handbook]`, and each
store's tools get a distinct name (`multiple_stores_agent.py`). Give each store a
`description`, `FileSystem(db, namespace="team/handbook", description="The team
handbook.")`: one sentence on what the store is for and when to use it. The
agent reads it on every tool of that store and at the top of the store's
instructions, as `Description: The team handbook.`. It is shown as written, so
to point at a tool, write the name the agent sees, such as
`fs_2_team_handbook_read_file`. Known limit: custom `instructions` that contain
a file path with a tool name in it, such as `manuals/read_file.md`, are still
rewritten when the agent holds several stores. To attach the
toolkit yourself instead, use `tools=[fs.tools(...)]`; `tools()` defaults to the
FileSystem's own options. The setting and a manually attached toolkit cannot be
combined on one agent.

AgentOS discovers filesystems from both the setting and `tools`. `/config` lists
each namespace's linked `agents`, with `access: "read_only"` on read-only agents
and omitted `access` defaulting to `"full"`. To browse one of an
agent's several stores, pass its `id` from `GET /filesystem/namespaces` to the
`/filesystem` routes as `filesystem_id`.

## File systems declared on AgentOS

A file system can also be declared on the AgentOS itself (`os_level_filesystem.py`).
Pass one, or a list of any number:

```python
handbook = FileSystem(db, namespace="handbook")
drafts = FileSystem(db, namespace="drafts")
agent_os = AgentOS(db=db, agents=[...], filesystem=[handbook, drafts])
```

A declared file system is listed in `/config` and browsable through the
`/filesystem` routes even when no agent holds it. `/config` marks it with
`declared: true`, and shows `agents: []` when no agent holds it. With
authorization enabled, `filesystem:read` alone is enough to browse it. A request
for it loads no agent.

It is not handed to agents: an agent gets file tools on it only by holding the
same store with `filesystem=` or `tools=`, as `AgentOS(knowledge=[...])` does not
give agents a knowledge base. `Agent(filesystem=True)` keeps its own `{agent_id}`
namespace.

Any backend works: a database, or a local folder. Namespaces are not restricted.
Two declared file systems may use one namespace on two databases, or on two
tables of one database.

A namespace may use `{user_id}`, which is filled from the caller.

A namespace that uses `{agent_id}` is filled from the agent that holds the
store. It has no entry in `/config` until an agent holds it, and then it is
listed with that agent's id in place: `scratch/{agent_id}` held by the agent
`writer` is the file system `scratch/writer`.

A namespace that uses `{team_id}` is filled only when a team runs. Nothing on
these routes fills it. Declared alone it has no entry in `/config`. When an
agent holds it, `/config` lists the namespace as it is written, for example
`teams/{team_id}/notes`, and the `/filesystem` routes do not open it.

`AgentOS(user_isolation=True)` partitions a declared file system by user unless
the store sets `user_scoped` itself. The setting is applied to what the AgentOS
serves, not written onto the `FileSystem` you declared, so one `FileSystem`
declared on two AgentOS instances follows the setting of each.

One table and namespace is one entry, whoever holds it. When a store is declared
shared and an agent holds a user-scoped view of the same table and namespace:

- `/config` lists one entry, described by the declaration (`user_isolation: false`).
- Read by `filesystem_id`, it is the shared partition, for a user and for an admin.
- The files the agent's runs wrote for each user are in the users' partitions.
  They are listed only with `agent_id`, which reads the store as that agent holds
  it: a user sees their own partition, an admin every partition.

## Namespaces and isolation

The agent receives its filesystem tools automatically. The managed namespace is
always `{agent_id}`. Files are keyed by `(namespace, user_id, path)`: `user_id` is
the user partition, and `""` is the shared partition.

With the default `user_isolation=False`, every user of the agent works in the
shared partition of that namespace. When `AgentOS(user_isolation=True)` is set
(the legacy `AuthorizationConfig(user_isolation=True)` still works), AgentOS marks
every agent filesystem user-scoped: each run acts in the
partition of its verified user, a run with no user is refused, and two users of one
agent never see each other's files. The namespace stays the same either way.

An explicit `FileSystem` can decide for itself with `user_scoped`, which AgentOS
leaves alone:

```python
FileSystem(db, namespace="handbook", user_scoped=False)  # one store for every user, even under isolation
FileSystem(db, namespace="diary", user_scoped=True)      # per user even without it; refuses a run with no user
```

The browser routes follow the same rule for the requesting user. An admin (the
`agent_os:admin` scope) sees every partition of a user-scoped store, with each
file's `user_id`, and may pass `user_id` to browse or open one user's files; other
callers may name only their own.

A namespace that names `{user_id}` isolates by name instead; its files stay in
the shared partition, so data written before partitions existed is still found.

Agent component versions with the same stable `agent.id` share this namespace;
versioning the component does not fork or snapshot its files. Bound user and agent
IDs preserve case, so `Alice` and `alice` stay distinct. Literal namespace text is
normalized to lowercase and percent-encoded.

In isolated mode the user id comes from trusted run/request context and missing
identity fails closed. AgentOS exposes read-only browser routes:

- `GET /filesystem/namespaces` — list every filesystem the caller can reach
- `GET /filesystem/files` — list or search across every filesystem the caller can reach
- `GET /filesystem/entries` — files and directories directly under one directory
- `GET /filesystem/content` — a preview of one file
- `GET /filesystem/search` — content search within one filesystem

A filesystem is addressed by its id. `GET /filesystem/namespaces` lists every
filesystem the caller can reach, each with its `namespace` and its `id`. Pass the id
to `entries`, `content` and `search` as `filesystem_id`:

```bash
curl "http://localhost:7777/filesystem/entries?filesystem_id=handbook"
```

The id is the namespace resolved for the caller. When two filesystems share a
namespace, each id also names its backend: `handbook:main-db`, and
`handbook:main-db:fs.agno_fs` when the two are tables of one database. A digest of
the database follows when those names are the same too. A declared
filesystem keeps its id whatever agents hold.

`namespace` and `agent_id` are still accepted:

- `namespace` alone browses that filesystem when the AgentOS declares it or an agent
  the caller can read holds it. One namespace on two backends returns 409: pass
  `filesystem_id`.
- `agent_id` alone browses that agent's first filesystem (the setting, then `tools` order).
- Both together pick one of an agent's several filesystems.

A filesystem `/config` lists has one id, with or without `agent_id`. For a store
`/config` does not list, a request with `agent_id` can return a shorter id than
the unfiltered listing. `filesystem_id` with
`agent_id` opens a filesystem only when that agent holds the one the id names;
otherwise the request returns 404. A request that names an agent reads the
store with that agent's limits.

A filesystem only an agent holds is reachable through the agents the caller may
read: one none of them holds returns 404, the same as one that does not exist.
Responses carry the `filesystem_id`, the resolved `namespace` and the accessible
`agent_ids` holding it; a request with `agent_id` names only that agent. A declared
filesystem read by `filesystem_id` loads no
agent, so its `agent_ids` is empty; `/config` names the agents that hold it.

`GET /filesystem/files` accepts optional `filesystem_id`, `agent_id`, `namespace`, and
`query` filters, plus `page` and `limit`. A filter cannot widen access beyond the
caller's filesystems and user scope. Every row carries its `filesystem_id`. Shared
files are returned once with their accessible `agent_ids`. Remote agents are skipped
in a global listing; selecting one explicitly returns an unsupported response.

`GET /filesystem/namespaces` is the list the File System page opens on. It sees the
agents the browse routes see: agents declared in code, factory agents and agents
stored in the database. Each entry includes its `id`, its `namespace`, whether it is
`declared`, whether it is the `company` filesystem, backend metadata, limits, and
linked agents with access in `agents`. `namespace` filters it to one namespace and
`agent_id` to one agent. An agent that cannot be loaded is left out of the list.

The list is sorted by `id` and paged like `/filesystem/entries`: `page` (from 1) and
`limit` (50 by default, at most 100), with a `meta` block beside `namespaces`.
`sort_by=namespace` sorts by namespace instead, and `sort_order=desc` reverses either.
`query` keeps the entries whose `id` or `namespace` contains it, ignoring case, so a
search covers every page and not only the one shown:

```bash
curl "http://localhost:7777/filesystem/namespaces?query=notes&page=1&limit=20"
```

```json
{
  "namespaces": [{"id": "notes-agent", "namespace": "notes-agent", "file_count": 1, "...": "..."}],
  "meta": {"page": 1, "limit": 20, "total_pages": 1, "total_count": 1, "search_time_ms": 0.0}
}
```

Without `limit`, a caller gets the first 50 entries; read `meta.total_pages` for the rest.

`GET /config` carries the same entries in `filesystem.namespaces` for the AgentOS
`filesystem` setting, the Company filesystem and concrete local agents. Factory and
stored agents are not included there. When identity is unavailable, placeholders
remain in the namespace; browsing requires the missing identity.

Take ids from `GET /filesystem/namespaces`, not from `/config`. An id is the
shortest name no other visible filesystem shares. `/config` does not see the
store of a factory or stored agent, so it can give a store the id `notes` where
the routes, which see another `notes` store, need `notes:main-db`. The routes
answer 409 to an id that names two stores.

With Company on, the Company filesystem is one entry: namespace `company`, with
`wiki/`, `goals/<goal-id>/`, `tasks/<task-id>/` and `notes/` under it. With authorization
enabled it needs `wiki:read` beside `filesystem:read`, and `tasks/` needs `tasks:read` too,
as on the Company routes. Without `wiki:read` it is not listed.

Every entry of `GET /filesystem/namespaces` carries `file_count`, `folder_count` and
`total_bytes`. They cover every file the caller can read, at any depth: `notes/2026/b.md`
is one file in two folders. They are left out when the filesystem cannot be read.
Counting reads every path of a filesystem, so only the entries of the returned page are
counted.

Stores that share every name are numbered, as `notes:main:agno_fs:1` and `:2`, and a number
depends on every agent. While an agent cannot be loaded, such an entry carries
`available: false` and its id is refused.

A path's length is limited when a file is written: 512 characters, 16 names, 128
characters a name. A file that is stored is listed and read whatever the length of
its path.

With authorization enabled, file routes require `filesystem:read`. A declared
filesystem needs nothing more. A filesystem only an agent holds also needs
`agents:read` or the corresponding per-agent read scope. Config requests require
`config:read`. Content previews use the row's `filesystem_id` and relative `path`,
with `offset` and `limit` for continuation. The API provides no write or delete routes.

Listing reads each distinct filesystem once, with bounded concurrency. Page
counts are computed after collecting results; pagination does not yet limit
backend reads.

## Existing data

A filesystem table created by an earlier release is refused with
`SchemaOutdatedError` until it is upgraded: the change to the table's key is a
deliberate step. Run `libs/agno/migrations/migrate_filesystem_postgres.py` or
`migrate_filesystem_sqlite.py` once, or call
`DbFileSystem(db=db).upgrade_schema()`. Existing rows keep their namespace and land
in the shared partition, so a custom `users/{user_id}/...` template still finds
its files.

Development builds before that used `agents/{agent_id}`; those files are not
moved. Configure the old namespace explicitly to keep reading them:

```python
fs = FileSystem(db, namespace="agents/{agent_id}")
agent = Agent(id="research-agent", db=db, filesystem=fs)
```
