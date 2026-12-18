# Daytona sandboxes

`DaytonaSandbox` runs a session's computer as a Daytona sandbox created from a prepared snapshot. It implements the same `Sandbox` contract as the Docker and AgentCore providers.

```bash
uv pip install "agno[daytona]"
```

The extra needs Python 3.10 or newer and `daytona>=0.224.0,<1`. On Python 3.9 the extra installs no SDK. SDK loading is deferred until use; a missing SDK raises an `ImportError` with the installation requirement.

## Setup

```python
from agno.sandbox.daytona import DaytonaSandbox

sandbox = DaytonaSandbox(snapshot="my-snapshot", target="us", api_key="...")
```

- `snapshot` must contain Python and the same `agno` version as the host.
- `target` is required for coordinator use. The coordinator records the region and the organization the credentials belong to before it sends a create, and refuses to start without both. JWT authentication is not supported for this.
- Credentials are never written to the database, to labels or to logs.

## Creates whose outcome is unknown

A create that times out or loses its reply may still have produced a sandbox. Before sending any create, the coordinator commits a row in the `<sandbox table>_creates` table, keyed by namespace and session id, holding a random attempt token, the generation and the account and region. The token is sent to Daytona as the `agno_attempt` label.

While that row exists, no create is sent for the same session id, even from another agent. A blocked turn ends as a non-retryable error. The row is resolved when the sandbox is durably bound to the session in the same transaction, when it is seen and confirmed deleted, or when a create is proven never to have been sent. A durable binding takes over responsibility for the known sandbox.

If a conversation is deleted while a row is open, the row is kept. Operators list and resolve such rows from Python:

```python
coordinator.list_unresolved_creates()
coordinator.reconcile_create("session-id")
```

The async versions are `alist_unresolved_creates` and `areconcile_create`. `reconcile_create` looks the sandbox up by its attempt token under the recorded account and region, deletes it, and clears the row only after the sandbox is confirmed gone. An empty lookup is not evidence of absence, so the row stays. There is no force-clear, no expiry and no automatic retry.

This reduces, but does not remove, the chance of an orphaned sandbox. Whether Daytona accepts one create request at most once, and whether a lookup eventually shows every accepted create, have not been established against the live service.

## Supported database configurations

Tracking needs PostgreSQL through `PostgresDb` or `AsyncPostgresDb`, with SQLAlchemy 2.0.43 or newer and the `psycopg` (version 3) or `asyncpg` driver. The tracking connection must be in READ COMMITTED and not in autocommit. Any other configuration is refused before the first create. Both drivers are covered by the PostgreSQL integration tests.

## Deleting a conversation

Deleting a session whose computer might be the unconfirmed create first records that computer's reference in the open row. If the row already holds a different reference, the table is missing, or the connection is not supported, the whole deletion is rolled back and `SandboxDeletionRefused` (HTTP 409) is raised. No sandbox or checkpoint is removed after a refused deletion. Retrying the deletion is safe and nothing retries it automatically.

Both Postgres adapters raise this refusal; all other sandbox cleanup errors during deletion keep their existing best-effort behavior.

## Upgrading

Stop every process that uses the same database before starting the new version. Running old and new processes together is not supported: the old version does not read the tracking table.

## Lifetime and retention

`ttl_minutes` (default 120) is the lifetime requested from Daytona, not proof of deletion. A sandbox is gone only when a later lookup confirms it. By default a stopped sandbox is retained (`auto_delete_interval=-1`) and may incur storage charges until it is destroyed or expires. Snapshots are not deleted by this provider; remove unused snapshots in Daytona.

## Codex in a Daytona sandbox

Codex running inside this sandbox has been observed to work only with full filesystem access (`sandbox_mode="danger-full-access"`); the workspace-write mode failed in the tested environment on a network-namespace error. That observation was made before the most recent client change and is not a validated guarantee for this version.

Full access means the agent can read and change anything inside the sandbox, including every file and credential placed there. Keep secrets out of the snapshot and the sandbox environment, and rely on the sandbox boundary and `block_network=True` rather than on Codex's own restrictions. The provider never falls back from workspace-write to full access automatically; choosing full access is an explicit configuration.

## Tests

```bash
.venv/bin/python -m pytest libs/agno/tests/unit/sandbox/test_daytona.py libs/agno/tests/unit/sandbox/test_daytona_tracking.py -q
AGNO_TEST_SANDBOX_DB_URL=postgresql+psycopg://user:password@localhost:5432/db \
  .venv/bin/python -m pytest libs/agno/tests/integration/sandbox/test_create_daytona.py -q
```

These use a fake Daytona service. No credential, network or hosted resource is involved.
