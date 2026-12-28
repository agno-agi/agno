# PostgreSQL

Install `sqlalchemy` and `psycopg[binary]`. The engine example configures a pool without opening a connection. For the storage examples, set `STORAGE_POSTGRES_URL` to a dedicated test database using `postgresql+psycopg://`. Allow the account to create the example schema and tables and write session data.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root in the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/postgres/shared_engine.py
```

Look for `True` when the filesystem borrows the same pool. Try the workflow example with a test database and inspect the saved session.

## Examples

- [postgres_for_agent.py](postgres_for_agent.py) — Recall a travel plan across two calls and read its session from PostgreSQL.
- [postgres_for_team.py](postgres_for_team.py) — Save a structured team briefing in PostgreSQL and read the session back.
- [postgres_for_workflow.py](postgres_for_workflow.py) — Run a two-step content planner and read the workflow session from PostgreSQL.
- [shared_engine.py](shared_engine.py) — Share a PostgreSQL engine with a filesystem without opening a connection.

## Async

Install `sqlalchemy[asyncio]` and `psycopg[binary]`. Set `STORAGE_POSTGRES_URL` to a test database using `postgresql+psycopg://`. Allow the account to create the example schema and tables and write session data. The client is closed in the same event loop.

For the agent and team examples, install `openai` and set `OPENAI_API_KEY` for GPT-6.1 Terra. Model calls can incur charges. The command below needs no model key.

Run from the repository root.

```bash
.venvs/demo/bin/python cookbook/10_storage/03_databases/postgres/async_postgres_for_workflow.py
```

Look for the newsletter outline, a new session ID and one saved run. Change the topic in the workflow input and repeat.

### Async examples

- [async_postgres_for_agent.py](async_postgres_for_agent.py) — Recall a travel plan across two calls and read its session from PostgreSQL.
- [async_postgres_for_team.py](async_postgres_for_team.py) — Save a structured team briefing in PostgreSQL and read the session back.
- [async_postgres_for_workflow.py](async_postgres_for_workflow.py) — Run a two-step content planner and read the workflow session from PostgreSQL.

## Configuration

```python
from os import environ

from agno.agent import Agent
from agno.db.postgres import PostgresDb

db = PostgresDb(id="app-db", db_url=environ["STORAGE_POSTGRES_URL"])

agent = Agent(
    model="openai:gpt-6.1-terra",
    db=db,
    add_history_to_context=True,
)
```

Create one database per application process. Pass it to `AgentOS(db=db)`,
agents, teams, workflows, `DocsKnowledge(db=db, ...)`, `PgVector(db=db, ...)`
and `DbFileSystem(db=db)`. Application SQL can use `db.db_engine`. Construction
does not open a network connection. Each new URL-based instance owns a separate
pool. See [shared_engine.py](shared_engine.py) for a runnable example.

## Component references and upgrades

Use a stable, unique database ID for each store and schema. Component configs
keep the ID, adapter type and table names. The stored PostgreSQL schema must
match the configured database. On restart, supply the same ID to AgentOS or
register additional databases with `Registry(dbs=[runtime_db])` on every
worker. Table overrides reuse the configured engine. An unresolved PostgreSQL
reference cannot run against another database.

```python
from agno.registry import Registry

config = agent.to_dict()
restored = Agent.from_dict(config, registry=Registry(dbs=[db]), strict=True)
assert restored.db is db
```

Keep `db.to_dict()` private. It includes the URL for trusted reconstruction
with `PostgresDb.from_dict()` or `AsyncPostgresDb.from_dict()`. Use
`agent.to_dict()` for a component or `db_reference(db.to_dict(), public=True)`
from `agno.db.utils` for a connection-free reference. Never log a raw URL,
including its query string.

Legacy versions with URLs can still load. Register their databases before
saving new versions or rolling out workers that read references. New writes
omit credentials and the API filters older versions for all callers.
Existing rows, logs and backups are unchanged. Rotate exposed credentials
and handle historical copies according to your retention policy. No schema
migration is required.

## Shared engine configuration

Use `create_postgres_engine` when storage and application SQL need the same pool:

```python
from os import environ

from agno.db.postgres import PostgresDb, create_postgres_engine
from agno.fs.db import DbFileSystem

engine = create_postgres_engine(
    environ["STORAGE_POSTGRES_URL"],
    connect_args={"connect_timeout": 5},
)
db = PostgresDb(id="app-db", db_engine=engine)
files = DbFileSystem(db=db, table_name="agent_files", db_schema="ai")
```

Both constructors and both factories use pre-ping, a 3,600-second recycle
interval and Agno's JSON serializer. Pass a preconfigured engine to retain
its pool, hooks and settings. The async equivalent is
`AsyncPostgresDb(db_engine=create_async_postgres_engine(url))`.

Plain `postgres://` and `postgresql://` select Psycopg 3 when available.
An installation with only psycopg2 (sync) or asyncpg (async) can still
use its driver. To keep psycopg2 when both are installed, specify
`postgresql+psycopg2://`. Use `postgresql+asyncpg://` for asyncpg.
An explicit URL change can change an autogenerated ID. Set `id=` to the
old value before changing drivers or rotating credentials.

The default connection timeout is three seconds. For a slower endpoint,
set `connect_timeout` for Psycopg or `timeout` for asyncpg. SQLAlchemy
`connect_args` take precedence over the URL. The primary Psycopg engine
defers to `PGCONNECT_TIMEOUT` and libpq services. An explicit libpq
`connect_timeout=0` restores an unlimited wait. This setting is independent
of pool checkout, statement and lock timeouts. Keepalive tuning is optional.

DocsKnowledge refresh holds a session advisory lock across transactions.
Use a direct endpoint or declare a session pool with
`create_postgres_engine(url, pooler_mode="session")`. Transaction and statement
pools cannot hold that lock. Page storage and public rate limits keep their
own bounded pools.

## Verify a managed PostgreSQL connection

Pass your provider's URL unchanged to either factory. With Psycopg and libpq
16 or newer, `sslrootcert=system` uses the TLS library's trusted roots, defaults
to `sslmode=verify-full` and rejects weaker modes. The driver verifies the
certificate chain and the server hostname. Use the hostname on the certificate.

Some Psycopg wheels bundle OpenSSL with a different default certificate
directory from the host. If that installation can't find your trusted roots,
point `SSL_CERT_FILE` at a trusted PEM bundle available to the process, or
configure `SSL_CERT_DIR` with an OpenSSL certificate directory. This keeps
`sslrootcert=system` intact. These settings can also affect other OpenSSL clients.

To choose a bundle for just these engines, pass both options explicitly.
A file path by itself loses the special verification default of `system`.

```python
from agno.db.postgres import create_async_postgres_engine, create_postgres_engine

tls = {"sslrootcert": "/etc/myapp/postgres-ca.pem", "sslmode": "verify-full"}
engine = create_postgres_engine(db_url, connect_args=tls)
async_engine = create_async_postgres_engine(db_url, connect_args=tls)
```

SQLAlchemy gives `connect_args` precedence over matching URL parameters. Only
use this override when you intend to replace the URL's trust settings. Agno
keeps explicit CA paths and passes driver options through without substituting
a bundle or retrying failed verification. Other drivers have their own options.
See [libpq connection parameters](https://www.postgresql.org/docs/current/libpq-connect.html#LIBPQ-CONNECT-SSLROOTCERT).

For [DocsKnowledge page sync](../../../11_knowledge/06_docs_knowledge/README.md#postgresql-connections),
use a direct connection or a session pool. The optional `pooler_mode` keyword
on either factory declares the upstream pooling mode independently of the
port and SQLAlchemy pool settings.

Page storage and AgentOS public rate limits use dedicated pools. These
connections use transactions even if you enable autocommit on the application
engine. They cap PostgreSQL's connection timeout at three seconds per host
and honor shorter positive settings subject to the driver minimum. The
application engine keeps its own settings.

If AgentOS uses a transaction pool for ordinary traffic, declare
`pooler_mode="transaction"` on its engine. The public rate limiter sets query
and lock timeouts inside each transaction. Give page storage a separate
direct or session-pooled connection.

With Psycopg 3, this mode also turns off automatic prepared statements, which
fail when the pooler switches backends without tracking them. If your pooler
tracks them, set `prepare_threshold` in `connect_args` to turn them back on.
Other drivers, such as asyncpg, need their own settings.
