# Test Log: 07_security

## 28 December 2026 · Local permissions

**PASS** Verified scope checks, audience checks, selected resources, cookie sign-in and sign-out, trusted claims, session isolation, temporary service accounts and revocation in development and demo. Used synthetic keys, disposable databases and in-process requests. The local release and sync workflows returned their inputs. Regression tests also covered shared knowledge and a local issuer fixture. No live WorkOS, connected UI, TLS server or cloud database.

## 25 December 2026 · Local HTTP checks

Ran in the demo and development environments with fresh temporary state. Invoked each script with Uvicorn startup intercepted, then exercised the FastAPI app in process. Outbound connections were blocked. Provider replies and external clients used fixtures.

### basic_scopes.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/07_security/basic_scopes.py` with the setup in the README. Check unauthenticated, wrong audience and reader requests.

**Result:** Missing and wrong-audience tokens returned 401. An agent reader listed agents but got 403 on a run. No model requests.

---

### custom_scope_mappings.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/07_security/custom_scope_mappings.py` with the setup in the README. Compare native scopes with the configured route scopes.

**Result:** The config route rejected `config:read` and accepted `app:read`. A caller with only `agents:run` received 403 on the run.

---

## 2026-12-24 · Security servers

Tested the examples below in both the development and demo environments. Loaded each file without starting a server or writing data, then exercised its direct entry point with Uvicorn bound to an ephemeral loopback port in a temporary directory. Each environment passed 73 HTTP checks. Used temporary keys, SQLite and scripted model responses. External connections were blocked. Replayed 53 curl requests across the 13 command-line lessons, with the same local substitutions.

To repeat one lesson, run `python cookbook/05_agent_os/07_security/<filename>` after the [local setup](README.md#run-locally) and follow its request sequence. Run the durable checks with `python -m pytest -q libs/agno/tests/integration/os/test_security_cookbooks.py libs/agno/tests/integration/os/test_rbac_enforcement.py`.

### basic_scopes.py

**PASS local** — Agent discovery required authentication. A reader could list agents and got 403 on a run. Wrong audience returned 401. An administrator could read the configuration.

### per_resource_scopes.py

**PASS local** — Compared exact IDs with wildcards across agent, team and workflow lists. The local review workflow echoed its input.

### custom_scope_mappings.py

**PASS local** — Only app:read granted configuration access. Either run scope alone returned 403. Both together reached the scripted model response.

### excluded_routes.py

**PASS local** — Anonymous health and public status returned 200. Agent discovery went from 401 to 200 with a reader token.

### asymmetric_keys.py

**PASS local** — An ephemeral RS256 reader token listed agents and got 403 on configuration.

### multiple_verification_keys.py

**PASS local** — Two trusted public keys returned 200 and a third key returned 401.

### cookie_auth.py

**PASS local** — Verified loopback TLS, Secure, HttpOnly and SameSite=Strict, reader access and denial after sign-out.

### jwt_claims.py

**PASS local** — The identity endpoint rejected anonymous requests, exposed only the selected profile and organization fields, and omitted an unrelated claim.

### user_isolation.py

**PASS local** — The server ignored conflicting owner input. Alice and Bob each saw their own session and the administrator saw both.

### user_isolation_knowledge.py

**PASS local** — Shared edits and deletes returned 403. Another user's note returned 404. Bulk deletion removed only Alice's note. An administrator could delete both shared and owned rows.

### service_accounts.py

**PASS local** — Issued a temporary account, checked default scopes, read configuration and confirmed 403 on management. Revocation returned 204 and subsequent use returned 401.

### declared_service_accounts.py

**PASS local** — Issued a named worker token, ran and polled the local workflow as sa:docs-sync-worker and confirmed rejection after revocation.

### declared_service_accounts_server.py

**PASS local** — Verified the missing-key guard, then used a synthetic administrator and isolated SQLite. Issue, run, revoke and rejection passed over HTTP. The UI and PostgreSQL paths were not exercised.

### workos_byot.py

**PASS local** — A synthetic JWKS and matching token allowed agent discovery. Wrong issuer and audience returned 401. Missing permissions returned 403 even with a separate scopes claim. No WorkOS tenant or live tokens were used.

### workflow_scopes.py (2026-12-24)

**PASS local** — Ran `.venv/bin/pytest -q libs/agno/tests/integration/os/test_rbac_enforcement.py` against the actual app in a temporary directory. The 11 original route checks passed. The documented curl requests ran twice against an isolated loopback server. Both attempts returned 200 for listing, 403 for the reader and the formatted release note for the runner. No model calls.

## Earlier checks

Last updated: 2026-11-24

Added `multiple_verification_keys.py` for several comma-separated keys in
`JWT_VERIFICATION_KEY`. Ran it and `asymmetric_keys.py` with the branch's `.venv`, with
`AgentOS.serve()` stubbed so each file builds its app, runs its smoke and returns. Both exit 0.

Earlier (2026-09-24):

After the low-severity authorization fixes, re-ran `asymmetric_keys.py`, `basic_scopes.py`,
`excluded_routes.py`, `per_resource_scopes.py`, `service_accounts.py`, `test_scopes.py`,
`user_isolation.py` and `user_isolation_knowledge.py` with `.venvs/demo` against the branch's
`libs/agno`, with `AgentOS.serve()` stubbed so each file builds its app and returns. All exit 0.
`test_scopes.py` prints "RBAC enforcement smoke passed" and `user_isolation_knowledge.py` prints
"Per-user knowledge ownership smoke passed"; the 403 and 404 lines in the second are the refusals
it checks for.

Earlier (2026-08-07):

Server verification used `.venvs/demo` with the pinned worktree library on
`PYTHONPATH`. The ten local server examples (`basic_scopes.py`,
`asymmetric_keys.py`, `per_resource_scopes.py`, `custom_scope_mappings.py`,
`excluded_routes.py`, `cookie_auth.py`, `jwt_claims.py`, `user_isolation.py`,
`user_isolation_knowledge.py`, and `service_accounts.py`) were started through
`AgentOS.serve()`: all returned 200 from `/health` and 401 from an
unauthenticated `/config` request before clean termination.

### basic_scopes.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Built the HS256 AgentOS app with authorization and audience
verification enabled, then exercised its REST routes with a FastAPI
`TestClient`.

**Result:** Reader list 200; reader run without `agents:run` 403; runner list
200; admin config 200; mismatched audience 401.

---

### asymmetric_keys.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Generated an RS256 keypair, signed a token with the private
key, and verified it in AgentOS with only the public key.

**Result:** Audience-bound `GET /agents` returned 200.

---

### multiple_verification_keys.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Generated three RS256 key pairs, put two public keys in
`JWT_VERIFICATION_KEY` separated by a comma, and built an AgentOS with
`authorization=True`. Signed a token with each private key and called `GET /agents`.

**Result:** The first and second issuers' tokens returned 200. The token signed by the
key AgentOS was not given returned 401.

---

### per_resource_scopes.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Built two agents, one team, and one workflow, then requested
all three list endpoints with both per-resource and wildcard read/run scopes.

**Result:** The per-id token exposed exactly `research-agent`,
`research-team`, and `review-workflow`, filtering out `private-agent`. The
wildcard token exposed both agents plus the registered team and workflow.

---

### custom_scope_mappings.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Overrode `GET /config` to require `app:read` and added
`app:execute` alongside `agents:run` for agent runs.

**Result:** `app:read` received 200 from `/config`; a token with only
`agents:read` received 403.

---

### excluded_routes.py

**Status:** PASS

**Test mode:** SMOKE

**Description:** Configured `AuthorizationConfig.excluded_route_paths` with
`/public/*` pattern, then verified custom and default exclusions work while
protected routes still require JWT.

**Result:** Custom exclusion (`/public/status`) returned 200 without auth.
Default exclusion (`/health`) still worked. Protected route (`/agents`)
returned 401 without auth and 200 with a valid token.

---

### cookie_auth.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Requested the local login route over HTTPS, accepted its
secure HTTP-only JWT cookie, and called the protected AgentOS list route.

**Result:** No cookie returned 401; setting the cookie returned 200; the
cookie-authenticated `GET /agents` returned 200.

---

### jwt_claims.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Sent a verified JWT to `/whoami`, built the same `RunContext`
injected into the registered agent tool, and read its trusted dependencies.

**Result:** `sub` became `request.state.user_id`; the audience was preserved;
name, email, and roles became `RunContext.dependencies`; organization id
became session state.

---

### user_isolation.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Created one session as each of two unique JWT subjects while
`user_isolation=True`, including an attempted owner spoof in the first body.

**Result:** The spoofed owner was replaced by the JWT subject. Each caller saw
exactly its own session, while the admin response included both.

---

### user_isolation_knowledge.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Seeded two shared content rows and one row per JWT subject
while `user_isolation=True`, then drove the knowledge routes as a non-admin and
as an admin.

**Result:** The non-admin listing held its own row plus both shared rows.
`PATCH` and `DELETE` on a shared row returned 403, `DELETE` on the other
subject's row returned 404, and the bulk delete cleared only the caller's own
row. The admin deleted a shared row and the other subject's row with 200 each,
leaving the same two rows behind across three consecutive runs.

---

### service_accounts.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Used an admin JWT to mint and list a service account,
exercised the opaque token, checked its authorization boundary, revoked it, and
retried it.

**Result:** Mint returned 201 and an `agno_pat_` token with the exact current
defaults: `agents:run`, `teams:run`, `workflows:run`, `sessions:read`, and
`config:read`. The admin list contained the new account; the PAT received 200
from `/config`, 403 from `/service-accounts`, and 401 after the admin revoked
it with a 204 response.

---

### workos_byot.py

**Status:** PASS

**Test mode:** CONSTRUCTION_SMOKE

**Description:** Generated a local RS256 JWKS equivalent, constructed the
WorkOS configuration with `permissions` scopes and explicit audience
verification, and inspected the mounted OpenAPI paths.

**Result:** The app constructed successfully with 69 routes; `/health`,
`/config`, and `/agents` were mounted. A live provider run still requires
`WORKOS_CLIENT_ID`, `WORKOS_API_KEY`, and the `workos` package.

---

### test_scopes.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the same local enforcement matrix as a script and with
pytest.

**Result:** Eleven checks passed: anonymous 401; agent/team/workflow list 200;
reader agent/team/workflow runs 403; authorized local workflow run 200;
component create 403; admin config 200; mismatched audience 401. Pytest
reported `1 passed`.

---

### declared_service_accounts.py

**Status:** PASS

**Description:** Ran `cookbook/05_agent_os/07_security/declared_service_accounts.py` with temporary SQLite and PostgreSQL 18. The first PostgreSQL run rejected an unstructured message. Updated the example to send a typed release payload and reran both variants.

**Result:** Both variants issued an expiring credential, ran and read the private workflow as `sa:docs-sync-worker`, revoked the credential and verified a 401 on reuse. PostgreSQL also served with anonymous Docs chat configured. Reran both variants after switching to automatic startup binding. Both passed without a separate administrator synchronization step.

---

### declared_service_accounts_server.py

**Status:** PASS

Started the server on loopback with a temporary RS256 key and administrator JWT.
Tested SQLite and a dedicated PostgreSQL database with PublicSurface. Verified
the CORS header for localhost:3000, listed accounts, issued a named credential,
and started and polled sync-docs as sa:docs-sync-worker. The credential worked
after a server restart. Anonymous requests and reuse after revocation returned
401. These checks used HTTP directly and did not exercise browser login.

---

### declared_service_accounts.py

**Status:** PASS

**Description:** Ran `cookbook/05_agent_os/07_security/declared_service_accounts.py` on fresh temporary SQLite storage after separating initial provisioning from upgrades.

**Result:** The deployment hook issued a credential, started and read a private workflow run, and rejected the revoked credential.

---

### workflow_scopes.py

**Status:** PASS (local, 2026-12-25)

**Description:** Compare workflow discovery and execution with local development tokens.

**Result:** The reader could list workflows but received 403 on execution. The runner received a formatted note from the local step. No model calls. Verified with the development and demo interpreters with external connections blocked.

---

### jwt_claims.py

**Status:** PASS (local, 2026-12-25)

**Description:** Read the profile endpoint with and without a local development token.

**Result:** An anonymous request received 401. Verified sample claims placed the name in dependencies and organization in session state. Verified with the development and demo interpreters with external connections blocked.

---
