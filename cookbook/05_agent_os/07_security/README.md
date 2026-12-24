# AgentOS Security

This lesson secures AgentOS from the outside in: authenticate a caller, verify
that the token was issued for this AgentOS, authorize the requested route, and
isolate user-owned data. It also covers cookie transport, trusted claim
plumbing, machine identities, and a bring-your-own token issuer.

## Prerequisites

The local JWT, scope, isolation, and service-account smokes need no external
credentials. Set `OPENAI_API_KEY` only for model-backed agent or team runs.
The WorkOS example additionally needs `WORKOS_CLIENT_ID`, `WORKOS_API_KEY`,
and the `workos` package for live issuer provisioning; without them it runs
the documented construction smoke.

## Files

| File | Lesson |
|---|---|
| `basic_scopes.py` | HS256 JWT authentication, default scopes, admin bypass, and real audience rejection |
| `asymmetric_keys.py` | RS256 signing and the production private-key/public-key boundary |
| `multiple_verification_keys.py` | Several comma-separated public keys in `JWT_VERIFICATION_KEY`, so one AgentOS accepts tokens from several issuers |
| `per_resource_scopes.py` | Wildcard and per-id scopes for agents, teams, and workflows |
| `custom_scope_mappings.py` | Add or override route-to-scope mappings |
| `excluded_routes.py` | Mark custom routes as public using fnmatch patterns |
| `cookie_auth.py` | Read a JWT from a secure HTTP-only cookie |
| `jwt_claims.py` | Move trusted claims through request state into agent dependencies |
| `user_isolation.py` | Restrict sessions and other user-owned data to the JWT subject |
| `user_isolation_knowledge.py` | Read shared and owned knowledge content, but modify only owned rows |
| [`declared_service_accounts.py`](declared_service_accounts.py) | Issue an expiring credential for a code-declared account and run a private workflow |
| [`declared_service_accounts_server.py`](declared_service_accounts_server.py) | Manage named credentials from the AgentOS UI on a persistent local server |
| `service_accounts.py` | Mint, use, list, and revoke opaque `agno_pat_` machine credentials |
| `workos_byot.py` | Verify WorkOS JWKS tokens and read scopes from `permissions` |
| [workflow_scopes.py](workflow_scopes.py) | Compare read and run permissions on a local workflow |

## Give one caller permission to run a workflow

[workflow_scopes.py](workflow_scopes.py) lists an agent, a team and a local release note workflow. A reader can discover the workflow. A runner can execute it too. These requests use no model and need no external credentials. AgentOS stores the results in `tmp/workflow_scopes.db`.

From the repository root, start the server in a fresh terminal with an ephemeral development key.

```bash
export JWT_VERIFICATION_KEY="$(.venvs/demo/bin/python -c 'import secrets; print(secrets.token_hex(32))')"
.venvs/demo/bin/python cookbook/05_agent_os/07_security/workflow_scopes.py &
```

When the server is ready, create two local tokens in the same shell and compare the responses.

```bash
workflow_token() {
  .venvs/demo/bin/python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[1], secret=os.environ["JWT_VERIFICATION_KEY"], audience="release-os", scopes=sys.argv[2:]))
' "$@"
}
reader="$(workflow_token reader workflows:read)"
runner="$(workflow_token runner workflows:read workflows:run)"
base=http://127.0.0.1:7777/workflows
curl -i "$base" -H "Authorization: Bearer $reader"
curl -i "$base/release-note/runs" -H "Authorization: Bearer $reader" \
  -F 'message=Exports now include the timezone.' -F 'stream=false'
curl -i "$base/release-note/runs" -H "Authorization: Bearer $runner" \
  -F 'message=Exports now include the timezone.' -F 'stream=false'
```

The reader gets HTTP 200 for the list and HTTP 403 for the run. The runner receives `Release note: Exports now include the timezone.` in `content`. Try changing the audience in the token helper and issuing a new token. The server should reject it with HTTP 401.

Use `fg` and Ctrl+C to stop the server. Clear the development key and tokens with `unset JWT_VERIFICATION_KEY reader runner` before starting another server.

## Try the basic server

```bash
.venvs/demo/bin/python cookbook/05_agent_os/07_security/basic_scopes.py
```

The file performs a local smoke test before serving on port 7777. It prints
reader, runner, and admin tokens that can be used with the REST API.

## Authentication and Authorization

JWT validation answers "who presented this credential, and is it valid?"
Authorization answers "may that identity perform this operation?" Set
`authorization=True` to enforce scopes. Without it, valid JWTs are
authenticated but their scopes are not used to protect routes.

The default scope vocabulary includes:

```text
agent_os:admin
config:read
registry:read
agents:read
agents:run
agents:<agent-id>:read
agents:<agent-id>:run
agents:*:run
teams:read
teams:run
teams:<team-id>:read
teams:<team-id>:run
workflows:read
workflows:run
workflows:<workflow-id>:read
workflows:<workflow-id>:run
sessions:read
sessions:write
```

Per-id and wildcard scopes apply to agents, teams, and workflows. Other
protected AgentOS domains use the global `resource:action` form. See
`agno/os/scopes.py` for the complete current route map.

Custom mappings are additive and replace an entry when the same route key is
provided. Built-in resource routes also apply their resource-aware filtering
and run dependencies, so retain the matching resource scope when adding an
extra application-specific requirement. For example, the custom lesson makes
an agent run require both `agents:run` and `app:execute`.

## Audience Verification

`basic_scopes.py` enables `verify_audience=True`. Its valid tokens carry
`aud="security-demo"` and receive 200 on an allowed route. The in-file smoke
also mints a token for `another-agent-os` and observes a 401 rejection. The
other JWT examples that mint tokens follow the same audience-bound pattern.

If one issuer serves several AgentOS instances, pass an explicit `audience`.
Otherwise, audience verification uses the AgentOS id.

## Excluded Routes

Some routes should be public even when JWT authentication is enabled. Use
`Authorization(excluded_route_paths=[...])` to mark them:

```python
from agno.os import Authorization

AgentOS(
    authorization=Authorization(
        verification_keys=[JWT_SECRET],
        excluded_route_paths=[
            "/public/*",     # Wildcard: matches /public/anything
            "/webhooks/*",   # External webhooks with their own auth
        ],
    ),
)
```

Patterns use `fnmatch` syntax - `*` matches any characters including `/`. Note
that `/public/*` does not match the bare `/public` path; list both if needed.
The default exclusions (`/`, `/health`, `/info`, `/docs`, `/redoc`,
`/openapi.json`) are always preserved; custom paths are additive. Use this for
webhooks, login flows, or any route that handles authentication differently.

## Cookies and Trusted Claims

`cookie_auth.py` changes only the credential transport. Scopes and audience
checks remain the same. Production cookies should be secure, HTTP-only, and
paired with an appropriate CSRF defense.

`jwt_claims.py` is intentionally separate from RBAC. It demonstrates:

```text
signed JWT claims
  -> request.state
  -> session_state and dependencies
  -> agent tool arguments
```

Only extract claims from a verified token or a trusted upstream identity
layer. Do not use `validate=False` for internet-facing applications.

## User Isolation

RBAC controls routes; `user_isolation=True` also scopes user-owned database
operations. A non-admin JWT caller is pinned to its `sub` value for session
reads and writes. The configured admin scope bypasses isolation. Unauthenticated
requests remain rejected because the example enables JWT authentication.

Knowledge content adds a shared arm on top of that pinning: a content row with
no owner is org-wide. A non-admin reads their own rows plus the shared ones but
may only modify or delete rows they own, so a scoped `PATCH` or `DELETE` on
shared content returns 403 and a bulk delete clears only the caller's own rows.
Another user's row is invisible, so acting on it returns 404. Only an admin can
remove shared content.

Metrics are stored one bucket per user, with the empty string as the bucket for
unowned sessions. A scoped caller reads only its own bucket. An unscoped read
folds every bucket into one row per date and aggregation period, returned under
a synthesised `{date}_{period}` id.

Schedules have a nullable owner but no shared arm: a scoped caller sees,
updates, and deletes only the schedules it owns, and a schedule name is unique
per owner rather than globally. An unowned schedule is invisible to every
scoped caller but still fires, because the poller claims due schedules across
all users.

## Service Accounts

Service accounts are first-party machine identities. Their plaintext
`agno_pat_` token is returned once, while AgentOS stores only its hash. The
current default scopes are:

```text
agents:run
teams:run
workflows:run
sessions:read
config:read
```

The default expiry is 90 days. Successful verification is cached for 30
seconds by default. Revocation evicts the token immediately on the worker that
handles it; other workers converge when their cache entry expires. Set
`service_account_cache_ttl_seconds=0` when every request must check storage.

Write, delete, admin, and service-account-management scopes are privileged.
Minting them requires `allow_privileged_scopes=true`, and a scoped minter may
grant only scopes it already holds.

## WorkOS BYOT

`workos_byot.py` keeps the AgentOS integration small:

1. Download the WorkOS JWKS to a local file.
2. Set `scopes_claim="permissions"`.
3. Enable authorization and audience verification.
4. Use the WorkOS client id as the expected audience.

The optional demo provisioning ceremony is isolated in
`provision_demo_tokens()`. Without WorkOS credentials, the file constructs an
equivalent local JWKS, builds the protected app, and asserts `/health`,
`/config`, and `/agents` are mounted. A live WorkOS run additionally needs
`WORKOS_CLIENT_ID`, `WORKOS_API_KEY`, and the `workos` Python package.

## Validation

Run the folder checks with:

```bash
.venv/bin/python cookbook/scripts/check_cookbook_pattern.py \
  --base-dir cookbook/05_agent_os/07_security \
  --recursive
.venv/bin/pytest -q libs/agno/tests/integration/os/test_rbac_enforcement.py
```

See `TEST_LOG.md` for the observed live and construction-smoke results.

## Credentials for declared service accounts

[Run the example](declared_service_accounts.py) with a temporary SQLite database
or set `PAGE_DEMO_DB_URL` to a dedicated PostgreSQL database to include public chat.

```bash
.venv/bin/python cookbook/05_agent_os/07_security/declared_service_accounts.py
```

Admins can use `GET /authz/scopes` to discover the `read` and `run` scopes for
registered agents, teams and workflows. For example, a workflow with ID
`sync-docs` exposes `workflows:sync-docs:read` and `workflows:sync-docs:run`.
Assign the scopes to a role to grant access.

Define the identity and its permissions once in Python.

```python
from agno.os.authz import Authorization, Role, ServiceAccount

docs_sync = Role("docs-sync", scopes=["workflows:sync-docs:run", "workflows:sync-docs:read"])
worker = ServiceAccount(name="docs-sync-worker", role=docs_sync)
authorization = Authorization(roles=[docs_sync], service_accounts=[worker])
```

Pass this authorization to AgentOS with your JWT verification settings and
register `sync_docs` in `AgentOS(workflows=[sync_docs], ...)`. Leave it out
of `PublicSurface`. Name the private workflow in the role's grants as shown
above. A broad grant like `workflows:run` does not give the account access to
private workflows. The account starts with no credentials. A Routine can use
the identity without a token.

### Test with the AgentOS UI

Connect a local AgentOS at `http://127.0.0.1:7777` with JWT enabled.
Set `JWT_VERIFICATION_KEY` in the repository root `.env` to the public PEM
key from the connection settings. The [server example](declared_service_accounts_server.py)
verifies RS256 signatures and allows the local UI on port 3000. It uses a
fixed deployment ID and skips JWT audience matching for local testing.
For production, enable `verify_audience=True` and set `audience` to the
connected AgentOS ID.

From the repository root, with the SDK environment activated, run

```sh
python cookbook/05_agent_os/07_security/declared_service_accounts_server.py
```

SQLite stores credentials in `tmp/docs-sync-demo.db`. For the public chat
configuration, set `PAGE_DEMO_DB_URL` to a dedicated PostgreSQL database
before starting. Only the Docs agent is public. The workflow echoes a
revision and needs no model credentials.

As an administrator, open **User Management → Service Accounts →
docs-sync-worker → Tokens**. Add a token named `github-actions`. Save the
one-time secret as `SYNC_DOCS_TOKEN` in a second terminal and try

```sh
curl -sS http://127.0.0.1:7777/workflows/sync-docs/runs \
  -H "Authorization: Bearer $SYNC_DOCS_TOKEN" \
  -F 'message={"revision":"release-v1"}' -F 'stream=false'
```

Check for `sa:docs-sync-worker` and `release-v1` in the response. Revoke
the token in the UI and repeat the request. Expect HTTP 401.

### Issue and manage credentials

Use an administrator JWT with a verified subject. The new management routes
also enforce the normal service account route permissions. A token with just
`service_accounts:write` cannot issue credentials for a declared account.
Issuance is an explicit administrator action. No Python opt-in flag is needed.
The scheduler dispatch identity and roles granting admin or service account
write/delete access are ineligible for external credentials.

Find the account and its role with `GET /service-accounts`. Substitute its
`id` for `{id}` below. Send this request over HTTPS from a trusted admin client.

```http
POST /service-accounts/{id}/tokens
Content-Type: application/json
Authorization: Bearer <administrator JWT>

{"name":"github-actions","expires_in_days":90}
```

Save the response's `token` field directly in a GitHub Actions secret. The
plaintext is available only in the issue or rotation response. Keep bearer
headers and response bodies out of CI output, proxy logs and traces. Credentials
expire after 90 days by default. Choose from 1 to 3650 days. Each integration
can use a separate name. All credentials have the same principal
(`sa:docs-sync-worker`), role and ownership boundary. Use different accounts
for integrations that must be isolated from one another.

| Method and path | Effect |
|---|---|
| `GET /service-accounts?include_revoked=false` | Exclude revoked and retired accounts from results and pagination totals. Suspended accounts remain visible. |
| `GET /service-accounts/{id}` | Inspect the identity, role and account status. |
| `GET /service-accounts/{id}/tokens?page=1&limit=20` | Read paginated metadata, including prefix, expiration, last use and revocation. |
| `POST /service-accounts/{id}/tokens/{token_id}/rotate` | Replace a live token atomically. The replacement keeps the original lifetime starting at rotation unless you supply `expires_in_days`. The previous secret stops working immediately. |
| `DELETE /service-accounts/{id}/tokens/{token_id}` | Revoke only this credential. Other tokens and internal work continue. |
| `PATCH /service-accounts/{id}` | Send `{"disabled":true}` to suspend internal and external use. Set it to false to resume unexpired, unrevoked credentials. |
| `DELETE /service-accounts/{id}` | Permanently revoke the identity and its credentials. Restarting does not restore them. |

For declared accounts, `GET /service-accounts` and `GET /service-accounts/{id}`
return the latest recorded `last_used_at` across all tokens, including revoked
and expired ones. `active_token_count` counts unexpired, unrevoked tokens.
Suspending the account blocks use without changing that count. Account
`expires_at` stays null because each token expires independently.

A worker checks the original credential when it has capacity to start a job.
If you rotate or revoke that token, or it expires while the job is queued,
the job fails. For an uninterrupted switch, issue a second token with a new
name, update the integration, and let jobs submitted with the old token
finish before revoking it. Revoke expired entries before reusing their names.
Schedules created with a declared account's token also check it when they fire.
If you reassign the account to another role, queued jobs and schedules use
the new role. They can still run if it grants access to the target.
For recurring work that should outlive a token, use a Routine bound to the
declared account.

Credential changes and their local audit records commit together. The audit
contains actor and credential IDs, with no secret. With auditing enabled,
use `GET /authz/audit` to inspect credential changes and role reassignments.
Use `GET /authz/decisions` to see which requests were allowed or denied.
AgentOS forwards committed changes to a separate authorization database
or custom audit sink on a best-effort basis. If forwarding fails, the local
record remains available.

The hook sends the saved bearer with a form POST to
`/workflows/sync-docs/runs`, then reads
`/workflows/sync-docs/runs/{run_id}?session_id={session_id}` with the same
identity. Match the workflow input schema. Use `background=true` with a
configured durable queue to poll a long run. Service accounts stay subject to
request validation, ownership checks and the public deployment's limits.

### Migration and rolling deployments

Give each deployment a stable AgentOS `id`. Its replicas should share the
same ID and account table. Use separate schemas or service account tables
for independent deployments, even if they declare different accounts.
Two schedulers can both register `scheduler-worker`, and an ownership
conflict stops startup. Unnamed apps sharing a table are treated as one deployment.

If you started without an ID or name, you can set your first explicit
`id` while keeping the same active accounts and roles, provided no named
deployment shares the account table. Active credentials keep working.
Revoked accounts and retired credentials stay revoked. If you rely on a
name-derived ID, set `id` to its current value before renaming the app.

New PostgreSQL and SQLite account tables include the declaration columns.
If you ran a development build that stored `managed_by="retired"`, rerun
the service account migration below before restarting. It sets ownership
back to `deployment` and fills `retired_at` from the latest retirement audit
event, falling back to the migration time if no event exists.

When `auto_provision_dbs=True` and declared accounts are configured, AgentOS
can create credential storage on a fresh installation. If the account table
already exists, startup leaves its schema unchanged and does not create
missing credential tables. Existing API tokens and tokenless identities
continue working. Named credential operations return HTTP 500 with
`error_id="migration_required_error"` until you migrate and restart.
The migration preserves legacy tokens in place. It does not convert legacy
accounts into declared identities or require token rotation.

For an existing installation, run the normal database migration against the
service account database. To upgrade only the service account tables, use
the following in async code with your existing database adapter.

```python
from agno.db.migrations.manager import MigrationManager

await MigrationManager(db).up(table_type="service_accounts")
```

For restricted workers, run the migration as the schema owner using the
same adapter configuration, including any custom schema or account table.
Grant workers read and write access to the account, token and audit tables.
Restart the workers with `auto_provision_dbs=False`. The migration can be
run again safely.

Startup creates missing accounts. Restarting a replica with an older list of
accounts leaves existing bindings and tokens intact. A replica rejects tokens
when its declaration is missing or its role differs from the stored role.
Use the roles API to edit grants. Restarts preserve stored permissions.

For role reassignments, scheduler conversions, removals or renames, run this
once in a deployment job using the new release's **complete** configuration.
Keep this step out of replica startup. Serialize release jobs so an older job
cannot run after a newer one.

In a synchronous release script, use a fresh FastAPI app. The helper starts
and stops its lifespan, so startup and shutdown hooks also run.

```python
from agno.os.service_accounts import reconcile_service_accounts
from my_server import app

if __name__ == "__main__":
    reconcile_service_accounts(app)
```

If your deployment job already manages the app lifespan, use the async variant
inside that lifespan.

```python
from agno.os.service_accounts import areconcile_service_accounts

await areconcile_service_accounts(app)
```

Reassignment keeps existing credentials under the new role. Reconciliation
permanently revokes credentials for omitted accounts, even when the list is
empty, and for accounts converted to scheduler use. A renamed account needs
fresh credentials. Until reconciliation, replicas with the previous declaration
can still accept those tokens. For immediate revocation, use the account DELETE
endpoint. If the database is unavailable, retry the job when it recovers.

Retired accounts keep `managed_by="deployment"` and expose a `retired_at`
timestamp. Adding the account back and explicitly reconciling clears
`retired_at`. It preserves any administrator suspension (`disabled_at`) and
cannot restore revoked accounts or their previous tokens.

Revoke credentials before switching away from managed roles to a custom
authorization provider or reverting to a version without credential support.
Those configurations skip account retirement. Leave the additive schema in place.
