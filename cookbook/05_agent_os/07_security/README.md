# AgentOS Security

Start with [basic scopes](#check-scopes-and-audience) to compare a reader and a runner. Then try access to a single resource, user isolation or service accounts. Each script runs its own server.

| Try | What to compare |
| --- | --- |
| [One resource](#limit-access-to-one-resource) and [route permissions](#customize-route-permissions) | A named agent, a wildcard and an extra application permission |
| [Public keys](#verify-a-public-key), [rotation](#rotate-public-keys) and [cookies](#set-and-clear-a-reader-cookie) | How the server verifies the caller |
| [Sessions](#separate-users-sessions) and [knowledge](#separate-private-and-shared-knowledge) | What two users can read or change |
| [Workflow permissions](#give-one-caller-permission-to-run-a-workflow) | A reader and a runner using a local release note |
| [Service accounts](#service-accounts) and [declared workers](#credentials-for-declared-service-accounts) | What happens before and after revocation |

Start with the local examples below. The [WorkOS example](#verify-an-existing-workos-token) requires your issuer's settings. The [UI walkthrough](#test-with-the-agentos-ui) uses persistent storage.

## Run locally

Use a fresh interactive shell without other JWT or AgentOS security settings. The server listens on `127.0.0.1:7777`. Run one example at a time, wait for Uvicorn to start, then send the requests in the same shell. Use `fg` and Ctrl+C to stop the server. Close the shell to discard temporary credentials. The requests below need no model key.

Activate the demo environment at the repository root. In the same shell, prepare a local signing key and a helper for 15-minute tokens. Pass the audience, subject and scopes in that order. Use the helper only for local development. The RSA, cookie and WorkOS examples use separate keys.

```bash
examples=cookbook/05_agent_os/07_security
base=http://127.0.0.1:7777
export DEMO_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
demo_token() {
  python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[2], secret=os.environ["DEMO_SIGNING_KEY"],
                       audience=sys.argv[1], scopes=sys.argv[3:], expires_in=900))
' "$@"
}
```

## Check scopes and audience

[basic_scopes.py](basic_scopes.py) — Compare a reader, a runner and an administrator on one AgentOS.

```bash
python "$examples/basic_scopes.py" &
```

When the server is ready, try these requests.

```bash
reader="Authorization: Bearer $(demo_token security-demo alice agents:read)"
runner="Authorization: Bearer $(demo_token security-demo sam agents:read agents:run)"
admin="Authorization: Bearer $(demo_token security-demo operator agent_os:admin)"
wrong="Authorization: Bearer $(demo_token another-os alice agents:read)"
curl -i "$base/agents" -H "$reader"
curl -i "$base/agents/security-agent/runs" -H "$reader" -F message=Demo -F stream=false
curl -i "$base/agents" -H "$runner"
curl -i "$base/config" -H "$admin"
curl -i "$base/agents" -H "$wrong"
```

The reader can list agents (200) but cannot run one (403). The runner can list agents and the admin can read the configuration. A token issued for another audience gets 401. To try a model call, set `OPENAI_API_KEY` before starting the server and repeat the run with the runner's header. This can incur charges.

## Authentication and Authorization

JWT validation answers "who presented this credential, and is it valid?"
Authorization answers "may that identity perform this operation?" Set
`authorization=True` to enforce scopes. Without it, valid JWTs are
authenticated but their scopes are not used to protect routes.

These are some common scopes.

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

## Limit access to one resource

[per_resource_scopes.py](per_resource_scopes.py) — Compare a named agent with a wildcard and run one local workflow.

```bash
python "$examples/per_resource_scopes.py" &
```

When the server is ready, try these requests.

```bash
named="Authorization: Bearer $(demo_token resource-scope-demo alice agents:research-agent:read teams:research-team:read workflows:review-workflow:read)"
all="Authorization: Bearer $(demo_token resource-scope-demo sam 'agents:*:read')"
review="Authorization: Bearer $(demo_token resource-scope-demo alice workflows:review-workflow:run)"
curl -sS "$base/agents" -H "$named"
curl -sS "$base/teams" -H "$named"
curl -sS "$base/workflows" -H "$named"
curl -sS "$base/agents" -H "$all"
curl -sS "$base/workflows/review-workflow/runs" -H "$review" -F message=Demo -F stream=false
```

Alice sees the research agent, its team and the review workflow. Sam also sees the private agent. The workflow echoes `Ready for review: Demo` without using a model.

## Customize route permissions

[custom_scope_mappings.py](custom_scope_mappings.py) — Replace the default configuration scope and add an application permission to runs.

```bash
python "$examples/custom_scope_mappings.py" &
```

When the server is ready, try these requests.

```bash
default_scope="Authorization: Bearer $(demo_token custom-scope-demo alice config:read)"
app_scope="Authorization: Bearer $(demo_token custom-scope-demo alice app:read)"
runner="Authorization: Bearer $(demo_token custom-scope-demo sam agents:run)"
curl -i "$base/config" -H "$default_scope"
curl -i "$base/config" -H "$app_scope"
curl -i "$base/agents/security-agent/runs" -H "$runner" -F message=Demo -F stream=false
```

Expect 403, 200 and 403. The run needs both `agents:run` and `app:execute`. To try the allowed request, set `OPENAI_API_KEY` before starting the server and issue a token with both scopes. This can incur charges.

## Leave a status route public

[excluded_routes.py](excluded_routes.py) — Expose a custom status page while requiring authentication for agent discovery.

```bash
python "$examples/excluded_routes.py" &
```

When the server is ready, try these requests.

```bash
reader="Authorization: Bearer $(demo_token excluded-routes-demo alice agents:read)"
curl -i "$base/public/status"
curl -i "$base/health"
curl -i "$base/agents"
curl -i "$base/agents" -H "$reader"
```

The public status and health endpoints return 200. Listing agents requires a token. Expect 401 followed by 200.

## Verify a public key

[asymmetric_keys.py](asymmetric_keys.py) — Sign a temporary reader token with a private key and give the verifier only the public key.

The server prints a local reader token valid for 15 minutes. At the `read` prompt paste it, then send the requests. Keep the token out of logs.

```bash
python "$examples/asymmetric_keys.py" &
```

When the server is ready, try these requests.

```bash
read -r token
curl -i "$base/agents" -H "Authorization: Bearer $token"
curl -i "$base/config" -H "Authorization: Bearer $token"
unset token
```

Expect 200 and 403. The token grants only agent discovery. The signing key stays in memory. In a deployment the issuer holds the private key.

## Rotate public keys

[multiple_verification_keys.py](multiple_verification_keys.py) — Accept signatures from two trusted keys and reject a third.

The server prints three local reader tokens valid for 15 minutes. Run the `read` command separately, paste a token, then send the request. Keep these tokens out of logs.

```bash
python "$examples/multiple_verification_keys.py" &
```

When the server is ready, try these requests.

```bash
read -r token
curl -i "$base/agents" -H "Authorization: Bearer $token"
unset token
```

Repeat for each token in order. The first two keys are in `JWT_VERIFICATION_KEY` and return 200. The third key is outside that set and returns 401.

## Set and clear a reader cookie

[cookie_auth.py](cookie_auth.py) — Use a temporary local certificate and an HTTP-only cookie over HTTPS.

Use OpenSSL with `-addext` support to make a one-day certificate for this local server.

```bash
cert_dir=$(mktemp -d)
export DEMO_TLS_CERT="$cert_dir/tls.crt" DEMO_TLS_KEY="$cert_dir/tls.key"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -addext subjectAltName=IP:127.0.0.1 -keyout "$DEMO_TLS_KEY" -out "$DEMO_TLS_CERT"
python "$examples/cookie_auth.py" &
```

When the server is ready, try these requests.

```bash
secure=https://127.0.0.1:7777
jar="$cert_dir/cookies"
curl --cacert "$DEMO_TLS_CERT" -i "$secure/agents"
curl --cacert "$DEMO_TLS_CERT" -sS -X POST -c "$jar" "$secure/auth/cookie"
curl --cacert "$DEMO_TLS_CERT" -i -b "$jar" "$secure/agents"
curl --cacert "$DEMO_TLS_CERT" -sS -X DELETE -b "$jar" -c "$jar" "$secure/auth/cookie"
curl --cacert "$DEMO_TLS_CERT" -i -b "$jar" "$secure/agents"
```

Listing agents returns 401, then 200, then 401. The demo sign-in grants read access to anyone on the local machine. Keep it local. In a real app issue the cookie after authentication. Discard the temporary directory after stopping the server.

## Inspect trusted claims

[jwt_claims.py](jwt_claims.py) — Read profile fields and organization membership from a verified token.

```bash
python "$examples/jwt_claims.py" &
```

When the server is ready, try these requests.

```bash
profile=$(python -c '
import os
from agno.os import create_dev_token
print(create_dev_token("user-123", secret=os.environ["DEMO_SIGNING_KEY"],
    audience="claims-security-demo", expires_in=900,
    extra_claims={"name": "Ada Lovelace", "email": "ada@example.com",
                  "roles": ["developer", "reviewer"], "organization_id": "org-456"}))
')
curl -sS "$base/whoami" -H "Authorization: Bearer $profile"
```

Look for the profile under `dependencies` and the organization ID under `session_state`. The agent tool reads the same profile fields from its run context. This endpoint demonstrates authentication alone. Enable authorization to enforce route scopes.

## Separate users' sessions

[user_isolation.py](user_isolation.py) — Create two sessions and compare what each verified subject can read.

```bash
python "$examples/user_isolation.py" &
```

When the server is ready, try these requests.

```bash
for person in alice bob; do
  auth="Authorization: Bearer $(demo_token isolation-security-demo "$person" sessions:write sessions:read)"
  curl -sS "$base/sessions?type=agent" -H "$auth" -H 'Content-Type: application/json' \
    -d "{\"session_id\":\"$person-session\",\"agent_id\":\"isolation-agent\",\"user_id\":\"ignored\"}"
  curl -sS "$base/sessions?type=agent" -H "$auth"
done
admin="Authorization: Bearer $(demo_token isolation-security-demo operator agent_os:admin)"
curl -sS "$base/sessions?type=agent" -H "$admin"
```

The token subject determines ownership even when the request supplies a different user ID. Each person sees one session and the administrator sees both. Stopping the server discards the SQLite database.

## Separate private and shared knowledge

[user_isolation_knowledge.py](user_isolation_knowledge.py) — List personal notes beside a shared handbook and delete only the caller's notes.

```bash
python "$examples/user_isolation_knowledge.py" &
```

When the server is ready, try these requests.

```bash
alice="Authorization: Bearer $(demo_token knowledge-isolation-security-demo alice knowledge:read knowledge:write knowledge:delete)"
bob="Authorization: Bearer $(demo_token knowledge-isolation-security-demo bob knowledge:read)"
content="$base/knowledge/content"
curl -sS "$content" -H "$alice"
curl -i -X DELETE "$content/company-handbook" -H "$alice"
curl -i -X DELETE "$content/bob-notes" -H "$alice"
curl -i -X DELETE "$content" -H "$alice"
curl -sS "$content" -H "$alice"
curl -sS "$content" -H "$bob"
```

Use only this temporary demo database. Alice sees her notes and both shared entries. Attempts to delete a shared row and Bob's row return 403 and 404. After the bulk delete, both shared entries and Bob's notes remain. This example uses metadata only and skips embedding.

## Service accounts

[service_accounts.py](service_accounts.py) — Issue a machine credential, try its default permissions and revoke it.

Install `jq` for the commands below. Run them in a private shell with command tracing off.

```bash
python "$examples/service_accounts.py" &
```

When the server is ready, try these requests.

```bash
admin="Authorization: Bearer $(demo_token service-account-security-demo operator agent_os:admin)"
accounts="$base/service-accounts"
account=$(curl -fsS "$accounts" -H "$admin" -H 'Content-Type: application/json' -d '{"name":"reporting"}')
account_id=$(printf '%s' "$account" | jq -er .id)
machine="Authorization: Bearer $(printf '%s' "$account" | jq -er .token)"
curl -i "$base/config" -H "$machine"
curl -i "$accounts" -H "$machine"
curl -i -X DELETE "$accounts/$account_id" -H "$admin"
curl -i "$base/config" -H "$machine"
unset account account_id machine admin
```

The machine can read the configuration (200). Listing accounts requires more permission (403). Revoking the account returns 204 and the old token gets 401. Use jq and keep the one-time secret out of logs. The local database disappears on shutdown.

## Verify an existing WorkOS token

[workos_byot.py](workos_byot.py) — Use a local copy of the issuer's public keys and read scopes from the permissions claim.

Use an existing test application's trusted JWKS file. Set `WORKOS_JWKS_FILE` to its path, `WORKOS_ISSUER` to the exact issuer and `WORKOS_CLIENT_ID` to the expected audience. Use a test token issued for that audience in `WORKOS_ACCESS_TOKEN`. Obtain these values from the trusted application configuration. The script reads the file locally and makes no provisioning changes.

```bash
python "$examples/workos_byot.py" &
```

When the server is ready, try these requests.

```bash
curl -i "$base/health"
curl -i "$base/agents"
curl -i "$base/agents" -H "Authorization: Bearer $WORKOS_ACCESS_TOKEN"
```

Health is public. The agent list returns 401 without a token. A valid token with `agents:read` in `permissions` returns 200. Missing permission returns 403. An unexpected audience or issuer returns 401. Refresh the local JWKS when the issuer rotates keys.

## Give one caller permission to run a workflow

[workflow_scopes.py](workflow_scopes.py) lists an agent, a team and a local release note workflow. A reader can discover the workflow. A runner can execute it too. These requests use no model and need no external credentials. AgentOS stores the results in `tmp/workflow_scopes.db`.

From the repository root, start the server in a fresh terminal with an ephemeral development key.

```bash
export JWT_VERIFICATION_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python cookbook/05_agent_os/07_security/workflow_scopes.py &
```

When the server is ready, create two local tokens in the same shell and compare the responses.

```bash
workflow_token() {
  python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[1], secret=os.environ["JWT_VERIFICATION_KEY"], audience="release-os", scopes=sys.argv[2:]))
' "$@"
}
reader="$(workflow_token reader workflows:read)"
runner="$(workflow_token runner workflows:read workflows:run)"
workflow_base=http://127.0.0.1:7777/workflows
curl -i "$workflow_base" -H "Authorization: Bearer $reader"
curl -i "$workflow_base/release-note/runs" -H "Authorization: Bearer $reader" \
  -F 'message=Exports now include the timezone.' -F 'stream=false'
curl -i "$workflow_base/release-note/runs" -H "Authorization: Bearer $runner" \
  -F 'message=Exports now include the timezone.' -F 'stream=false'
```

The reader gets HTTP 200 for the list and HTTP 403 for the run. The runner receives `Release note: Exports now include the timezone.` in `content`. Try changing the audience in the token helper and issuing a new token. The server should reject it with HTTP 401.

Use `fg` and Ctrl+C to stop the server. Clear the development key and tokens with `unset JWT_VERIFICATION_KEY reader runner` before starting another server.

## Credentials for declared service accounts

[declared_service_accounts.py](declared_service_accounts.py) — Issue a named credential for a code-declared worker and run its private workflow.

Install `jq` for the commands below. Run them in a private shell with command tracing off.

```bash
python "$examples/declared_service_accounts.py" &
```

When the server is ready, try these requests.

```bash
admin="Authorization: Bearer $(demo_token docs operator agent_os:admin)"
accounts="$base/service-accounts"
account_id=$(curl -fsS "$accounts" -H "$admin" | jq -er '.data[] | select(.name=="docs-sync-worker") | .id')
tokens="$accounts/$account_id/tokens"
credential=$(curl -fsS "$tokens" -H "$admin" -H 'Content-Type: application/json' \
  -d '{"name":"github-actions","expires_in_days":90}')
credential_id=$(printf '%s' "$credential" | jq -er .id)
worker="Authorization: Bearer $(printf '%s' "$credential" | jq -er .token)"
runs="$base/workflows/sync-docs/runs"
result=$(curl -fsS "$runs" -H "$worker" -F 'message={"revision":"release-v1"}' -F stream=false)
run_id=$(printf '%s' "$result" | jq -er .run_id)
session_id=$(printf '%s' "$result" | jq -er .session_id)
curl -sS "$runs/$run_id?session_id=$session_id" -H "$worker" | jq '{user_id, content}'
curl -i -X DELETE "$tokens/$credential_id" -H "$admin"
curl -i "$runs" -H "$worker" -F 'message={"revision":"release-v1"}' -F stream=false
unset worker credential admin
```

Look for `sa:docs-sync-worker` and the revision `release-v1`. Revocation returns 204 and another run gets 401. The SQLite server discards its data on shutdown. The UI variant below uses persistent storage.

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
