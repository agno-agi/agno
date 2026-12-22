# PostgreSQL Integration

Examples demonstrating PostgreSQL database integration with Agno agents, teams, and workflows.

## Setup

```shell
uv pip install "psycopg[binary]"
```

## Configuration

```python
from agno.agent import Agent
from agno.db.postgres import PostgresDb

db = PostgresDb(db_url="postgresql+psycopg://username:password@localhost:5432/database")

agent = Agent(
    db=db,
    add_history_to_context=True,
)
```

## Async usage

Agno also supports using your PostgreSQL database asynchronously, via the `AsyncPostgresDb` class:

```python
from agno.agent import Agent
from agno.db.postgres import AsyncPostgresDb

db = AsyncPostgresDb(db_url="postgresql+psycopg://username:password@localhost:5432/database")

agent = Agent(
    db=db,
    add_history_to_context=True,
)
```

## Examples

- [`postgres_for_agent.py`](postgres_for_agent.py) - Agent with PostgreSQL storage
- [`postgres_for_team.py`](postgres_for_team.py) - Team with PostgreSQL storage
- [`postgres_for_workflow.py`](postgres_for_workflow.py) - Workflow with PostgreSQL storage

## Shared engine configuration

Use `create_postgres_engine` when storage and application SQL need the same pool:

```python
from agno.db.postgres import PostgresDb, create_postgres_engine
from agno.fs.db import DbFileSystem

engine = create_postgres_engine(
    "postgresql://username:password@localhost:5432/database",
    connect_args={"connect_timeout": 5},
)
db = PostgresDb(id="app-db", db_engine=engine)
files = DbFileSystem(db=db, table_name="agent_files", db_schema="ai")
```

The factory supplies pre-ping, a 3,600-second recycle interval and Agno's JSON
serializer. SQLAlchemy keyword arguments override those defaults. Plain
`postgres://` and `postgresql://` URLs select Psycopg 3; explicit drivers and TLS
parameters are preserved. Existing `PostgresDb(db_url=...)` and
`AsyncPostgresDb(db_url=...)` driver selection remains unchanged; the convenience
normalization applies to the new factories. Use a SQLAlchemy `URL` object to supply unescaped
credentials. Each call creates a separate pool, so create and reuse one engine.

`create_async_postgres_engine` accepts the same options and returns an
`AsyncEngine` for `AsyncPostgresDb(db_engine=engine)`. Engine construction is
synchronous and opens no connection; database operations use `await`.

Constructing `PostgresDb` from an engine keeps the connection URL out of its
serialized configuration. Register and reuse that live database instance when
loading components; the serialized config cannot recreate its connection.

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

For [DocsKnowledge page sync](../../07_knowledge/06_docs_knowledge/README.md#postgresql-connections),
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

- [`shared_engine.py`](shared_engine.py) - Configure and share a pool without connecting
