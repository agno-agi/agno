# Test Log: 26_authorization

## 28 December 2026 · Authorization walkthroughs

**PASS** Exercised all 17 scripts locally in both environments. Checked Bob's three role states, the two-user inbox, the local issuer, console and API-only routes, admin-only token creation, scopes, disabled users, metrics, audit and session deletion. Reused the same token across changes to a role and a user's status. Used temporary SQLite databases and synthetic identities. No external identity provider, browser or model call.

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### managed_roles.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/26_authorization/managed_roles.py` from the repository root.

**Result:** Bob moved from read-only to run access, then lost both permissions.

---

### idp_roles_claim.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/26_authorization/idp_roles_claim.py` from the repository root.

**Result:** Local role claims produced read and management decisions.

---

### custom_authorization_provider.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/26_authorization/custom_authorization_provider.py` from the repository root.

**Result:** The tier examples printed both allowed and blocked operations.

---

### built_ins_need_their_own_scope.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/26_authorization/built_ins_need_their_own_scope.py` from the repository root.

**Result:** Compared team visibility under several scopes. The output included both visible and hidden results.

---

## 24 December 2026

From the repository root, run `.venvs/demo/bin/python cookbook/05_agent_os/26_authorization/<filename>`.
Use the [local setup and request examples](README.md) for server commands and
flags. The checks used this worktree's Agno code, temporary SQLite files and
synthetic identities. All 17 modules imported without writing files or building
apps. The four terminal examples ran twice. Server checks intercepted the
entry point to bind Uvicorn on individual loopback ports. The demo run made
103 HTTP checks plus a console page load. External sockets were blocked.
Successful model runs used scripted responses. Browser interactions, external
issuers, remote FGA and paid models remain untested.

### managed_roles.py

**Status:** PASS offline

**Result:** Bob could read as viewer, could run as member and lost both grants after removal.

### managed_users.py

**Status:** PASS offline

**Result:** Bob read the agent, got 403 after disabling and read it again with the same token after reactivation. Dave was provisioned as viewer. A missing token and wrong audience returned 401.

### directory_without_auth.py

**Status:** PASS offline

**Result:** Three anonymous workflow runs produced the expected echo and two distinct directory users.

### managed_roles_sessions.py

**Status:** PASS offline

**Result:** Bob could list two sessions. His update and deletion returned 403. Val deleted one with 204 and the count fell to one.

### managed_roles_audit.py

**Status:** PASS offline

**Result:** Alice saw both role changes and allow and deny decisions. Bob received 403 on both audit routes.

### complete_setup.py

**Status:** PASS offline

**Result:** Bob could inspect both agents and could not run the research agent. Carol got the scripted reply. Both an assigned admin and scoped operator could list users.

### manage_users_and_roles.py

**Status:** PASS offline

**Result:** The API had no persona endpoint. In console mode the HTML loaded, an unrelated token failed and Bob could not mint a token. The same persona token went from blocked to a successful scripted run after promotion and was denied after disabling. A configured key prevented console startup.

### manage_users.py

**Status:** PASS offline

**Result:** Admin scope listed users. The seeded subject alone had no admin grant. The roles endpoint returned 404 even with admin scope.

### user_management_metrics.py

**Status:** PASS offline

**Result:** Metrics showed six users, five active, one disabled and two without a role. Daily counts were two, one and three. Bob received 403.

### idp_roles_claim.py

**Status:** PASS offline

**Result:** Checked seven combinations of single, list, missing and unknown role claims. Erin's local assignment supplied the fallback.

### custom_audit_sink.py

**Status:** PASS offline

**Result:** The temporary JSON Lines file recorded a role edit plus successful and denied reads.

### custom_authorization_provider.py

**Status:** PASS offline

**Result:** Checked five tiers, missing and malformed claims, visible resources and rejection of unrelated route scopes.

### idp_workos_auth0.py

**Status:** PASS offline

**Result:** Both the built-in demo issuer and a separate local JWKS fixture worked. Member read access and admin config access succeeded. Wrong issuer or audience returned 401. Unknown and malformed roles returned 403.

### custom_policy_engine.py

**Status:** PASS offline

**Result:** Carol could run after a scope update. Denied reads disappeared from both the detail and collection endpoints. Replacing the role with only sessions access removed the agent grant.

### fga_relationship_based.py

**Status:** PASS offline

**Result:** Alice ran with a relationship, Bob could only read, and Carol needed a matching scope to read.

### roles_and_default_role.py

**Status:** PASS offline

**Result:** Dana's config request changed from 403 to 200 after promotion. Erin remained a member and the operator could use a token scope.

### built_ins_need_their_own_scope.py

**Status:** PASS offline

**Result:** Member and wildcard team reads excluded Super Agent. Platform, admin and the named scope included it.

## Earlier checks

Last updated: 2026-12-04 (the `PLATFORM` list now holds `filesystem:read`, so a platform user
reads files through Super Agent. Ran 16 and 17 with the branch's `libs/agno` and with `main`'s,
each from a clean `tmp/` database: both exit 0 with no traceback and print the same ALLOWED and
BLOCKED lines on both. 16 keeps its database between runs, so a second run finds dana already on
`platform` and prints ALLOWED for her first `GET /config`.)

Earlier (2026-11-25): (added `built_ins_need_their_own_scope.py`: a wildcard or type-wide
scope no longer reaches Super Agent, Platform Builder or Mini Agent. Ran 16 and 17 with the
branch's `.venv`: both exit 0.)

Earlier (2026-11-24): (added `roles_and_default_role.py` for roles as objects, the scope
lists and the default role on the user directory. On this branch the role store and `/authz` are
on whenever authorization is on, and token scopes count beside roles unless
`trust_token_scopes=False` is set. Re-ran 01 to 06 and 09 to 15 with the branch's `.venv` and with
`main`'s: every file exits 0 and prints the same ALLOWED and BLOCKED lines on both. 07 and 08
serve on a port and were not re-run.)

Earlier (2026-09-24): (after the low-severity authorization fixes: scope and slug validation,
reserved principals, the approval gate failing closed and the WebSocket PAT decision. Re-ran 01 to
15 with the demo venv against the branch's `libs/agno`: every file exits 0 end to end, and every
ALLOWED and BLOCKED line matches the outcome the file explains. 07 and 08 booted with `serve`
stubbed and mount `/authz` and `/users` with `/users/metrics`. The 403 lines in the 06 and 09 logs
are the non-admin bob being refused the admin API, which both files expect.)

Earlier (2026-09-22): (import path: the examples import the two objects from the package root,
`from agno.os import AgentOS, Authorization, UserDirectory`; the plumbing a custom integration
names still comes from `agno.os.authz`. Re-ran 01 to 15 with the demo venv and `PYTHONPATH` on the
branch's `libs/agno`: every file except 07 and 08 exits 0 end to end; 07 and 08 booted with `serve`
stubbed.)

Earlier (2026-09-21): files renumbered so the folder reads in increasing complexity and
starts at 01 like every other cookbook folder: the built-in setup one piece at a time (01 to 05),
the complete setup on one page (06) and the admin API for a frontend (07 to 09), then the escape
hatches ordered by how much you write (10 to 15). Old -> new: 00 quickstart -> 06 complete_setup,
06 -> 07 manage_users_and_roles, 07 -> 08 manage_users, 08 -> 12 custom_authorization_provider,
09 -> 13 idp_workos_auth0, 10 -> 15 fga_relationship_based, 11 -> 09 user_management_metrics,
12 -> 10 idp_roles_claim, 13 -> 14 custom_policy_engine, 14 -> 11 custom_audit_sink; 01 to 05
unchanged. Entries below dated before this use the old numbers. Re-ran all fifteen files after the
rename with the demo venv and `PYTHONPATH` on the branch's `libs/agno`: every file except 07 and 08
exits 0 end to end; 07 and 08 booted with `serve` stubbed and mount `/authz` and `/users`.
`ruff format --check` and `ruff check` pass on the folder.)

Earlier (2026-09-18): after the store fold: `RoleStore` is private behind `Authorization`
(`authz.set_role`, `authz.set_role_scopes`, `authz.roles_of`, `authz.audit_log`,
`authz.decisions`, ...), `UserStore` is folded into `UserDirectory` (the directory IS the roster:
`users.upsert`, `users.set_disabled`, ...), and the plumbing exports are gone. Re-ran
00/01/02/03/04/05/08/09/10/11 plus the three new files 12/13/14 end to end, all exit 0, and
booted 06/07 without serving to confirm they mount `/authz` and `/users` with `/users/metrics`.
Run with the demo venv and `PYTHONPATH` pointed at the branch's `libs/agno`.)

Earlier (2026-09-14): after the rename to `RoleStore` / `UserStore` / `UserDirectory` and the
`GET /users/metrics` endpoint landed on this branch: re-ran 00/01/02/03/04/05/08/09/10/11 end to end,
all exit 0, and booted 06/07 without serving to confirm they mount `/authz` and `/users` with
`/users/metrics`.

Earlier (2026-09-11): the user directory is now fully separate from `Authorization`. It is the
top-level `AgentOS(user_directory=...)` switch, a peer of `user_isolation`, and its roster is seeded
on the `UserStore` directly (`users.upsert(...)`). `Authorization` never touches it:
`seed()` bootstraps the admin ROLE only, and per-user roles are assigned via `role_store.assign(...)`.
The directory-using cookbooks (00/02/06/07) build the store, seed it, and pass it via
`UserDirectory(user_store=...)`. Re-ran 00/02 end to end (pass) and 06/07 to boot with the
correct `/authz` + `/users` routes. 03 was already top-level; 01/04/05/08/09/10 are roles-only or
no-directory and unchanged.

Earlier (2026-09-10): migrated 01-10 from AuthorizationConfig/RoleStore to the `Authorization`
object; all re-run clean.

All examples were run with `.venvs/demo/bin/python` against the branch's library.
None of the local examples need a database server, a model key, or an external
authorization engine: managed roles persist to throwaway SQLite under `tmp/`, the
FGA example runs on an in-memory store, and the IdP example mints its own
throwaway keys.

### managed_roles.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Defines three roles and two subjects, then makes real requests
through the AgentOS pipeline and prints ALLOWED or BLOCKED for each, including a
role change applied while the server is running.

**Result:** Exit 0, no traceback. Viewer reads allowed and runs blocked; the
runtime role change took effect on the next request with no new token.

---

### managed_users.py

**Status:** PASS

**Test mode:** LIVE

**Description:** The credential-less user directory: auto-provisioning a row from
token claims, granting the default role (is_default) on first provision, and the
disabled-user kill switch.

**Result:** Exit 0, no traceback. A disabled user is denied at the enforcement
point while still holding a valid, unexpired token. A brand-new user (dave),
never seen before, is auto-provisioned on his first request AND granted the
default role (`viewer`, flagged `is_default`) in the same request, so he is
ALLOWED (200) immediately with `role=viewer` rather than landing inert.

---

### directory_without_auth.py

**Status:** PASS

**Test mode:** LIVE (real gpt-5.5 runs via OpenAIResponses)

**Description:** The `AgentOS(db=db, user_isolation=True, user_directory=True)`
shape -- a user directory and per-user isolation with NO auth at all. Drives real,
unauthenticated runs through a `TestClient` (a form `user_id`, no Authorization
header) and checks the directory auto-provisions from them, then shows the
`disabled` flag is advisory without a verified identity.

**Result:** Boot logged the expected one-line warning that the disabled kill
switch and isolation are advisory. Directory started empty; a no-token run as
`chegizkhan` auto-registered him (`get` False -> True), and `subotai` registered
on his run too, leaving a two-person roster. After `set_disabled("chegizkhan",
True)`, his next no-token run still returned ALLOWED (200) -- confirming the flag
is advisory, not enforced, without auth. Points to managed_users.py for the
enforced kill switch.

---

### managed_roles_sessions.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Role enforcement over real session data — who may delete a chat
session.

**Result:** Exit 0, no traceback. Delete allowed for the owning role, blocked
otherwise.

---

### managed_roles_audit.py

**Status:** PASS

**Test mode:** LIVE

**Description:** The audit trail: role-change events plus a record of every
allow/deny decision.

**Result:** Exit 0, no traceback. Both the change trail and the decision trail
were written and printed.

---

### complete_setup.py

**Status:** PASS

**Test mode:** LIVE (driven via TestClient; no model calls needed)

**Description:** The `Authorization` object carries verification + roles + audit + the
admin API in one object that borrows the OS db; the user directory is separate, a
`UserStore` seeded directly and passed as the top-level
`AgentOS(user_directory=...)`. Defines three roles, bootstraps an admin role, assigns
two users their roles, and makes real requests.

**Result:** alice (admin) ran vault, carol (runner) ran research, bob (viewer) read
research -- all ALLOWED; bob running research BLOCKED (viewer is read-only). dave, an
unknown subject, was JIT-provisioned with the default `viewer` role and could read
(ALLOWED). An operator token carrying `agent_os:admin` scope but no role ran vault
(ALLOWED, via `trust_token_scopes`). `/authz/roles` and `/users` were auto-mounted:
alice (admin) listed both; bob was refused (403). No `include_router` in the file.

---

### manage_users_and_roles.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Serves the `/authz` admin API through `AgentOS.serve()`. Started
in the background and driven over HTTP, then terminated.

**Result:** Admin `GET /users` and `GET /authz/roles` returned 200; an
unauthenticated request returned 401; a viewer token on an admin route returned
403; a viewer read returned 200.

---

### manage_users.py

**Status:** PASS

**Test mode:** LIVE (driven via TestClient; no model calls needed)

**Description:** A users-ONLY serving backend -- a user directory with authorization
(scope plane) but NO role store, mounting only `/users`. The users-only counterpart
of manage_users_and_roles.py, for a frontend that renders a plain User-Management
page (no role selector).

**Result:** Admin token (agent_os:admin scope) listed the seeded users
(admin@example.com, bob, carol) and added `dave` -- both 200. A token with no admin
scope was refused (403). After `PATCH /users/bob {"disabled": true}`, bob's next
request bounced (403) -- the kill-switch is enforced here because auth is on. Route
inspection confirmed NO `/authz` surface exists (only `/users`, `/users/{user_id}`),
so a frontend gets a clean users-only API.

---

### user_management_metrics.py

**Status:** PASS

**Test mode:** LIVE (driven via TestClient; no model calls needed)

**Description:** Seeds a six-person directory (three of them backdated) and a role
store, then reads `GET /users/metrics` through the AgentOS pipeline. Checks that the
endpoint is admin-only like the rest of `/users`, that the date range bounds only the
per-day series, and that a delete moves every number on the next read with no
refresh step.

**Result:** Exit 0. The analyst was refused (403); the admin read the endpoint (200)
and got total 6, active 5, disabled 1, without_role 2, a three-day series (2, 1, 3)
and the role breakdown admin 1, analyst 2, viewer 1. `starting_date=today` returned
only today's point with the total still 6. After deleting carol the total dropped to
5 and analyst to 1 on the very next read.

Re-ran 2026-09-15 after role display names were added to the responses: each `by_role`
entry now carries `role_slug` and `role_name` ("Administrator", "Data analyst", and "viewer"
for the role defined without one), and `GET /users/bob` returned `role_slug analyst` with
`role_name Data analyst`. Exit 0, same counts as above.

---

### idp_roles_claim.py

**Status:** PASS

**Test mode:** LIVE (driven via TestClient; no model calls needed)

**Description:** `Authorization(roles_claim="roles")`: roles are defined once in code and the
token names which role the caller holds. Exercises a list-valued claim (Auth0 style), a
string-valued claim (WorkOS style), an undefined role on the token, a token with no claim and
no stored assignment, a token with no claim but a stored `authz.assign`, and admin via a
role on the token.

**Result:** Exit 0. member ran the agent (200); viewer read (200) but could not run (403);
the undefined `guest` role and the claim-less unassigned user were refused (403); the
claim-less user with a stored viewer assignment read (200); the token-role admin listed
`/authz/roles` (200) and the member was refused there (403).

---

### custom_audit_sink.py

**Status:** PASS

**Test mode:** LIVE (driven via TestClient; no model calls needed)

**Description:** `Authorization(audit=<AuditSink>)` with a JSON-lines sink written in the
file. Makes three role changes (one by the system, two by an admin actor) and two real
requests, then tails the file.

**Result:** Exit 0. The file held five lines: three change events (`role.set_scopes` x2,
`user.assigned`) with actor and before/after, and two decision events (`access.allowed`
for the viewer's read, `access.denied` for the unknown caller's run) with the required
scopes in metadata. `authz.decisions()` returned an empty list, as documented for a sink
without a database reader.

---

### custom_authorization_provider.py

**Status:** PASS

**Test mode:** LIVE

**Description:** A hand-written `AuthorizationProvider` enforced at the same
choke points as the built-in one.

**Result:** Exit 0, no traceback. The custom decision was honoured on both the
route gate and the per-resource gate.

---

### idp_workos_auth0.py

**Status:** PASS

**Test mode:** LIVE (offline, self-minted JWKS)

**Description:** An external identity provider owns identity while AgentOS
enforces what each role may do. Also exercises the token plumbing: a foreign
signing key and a foreign issuer.

**Result:** Exit 0, no traceback. Member run and read 200; guest and no-role 403;
admin 200; a token signed by a different key 401; a token from an untrusted
issuer 401.

Note: the wrong-issuer case returned 200 before `AuthorizationConfig(issuer=...)`
was implemented — the kwarg was silently dropped and the `iss` claim was never
verified. It is now enforced, and this example is the regression demo for it.

---

### custom_policy_engine.py

**Status:** PASS

**Test mode:** LIVE (driven via TestClient; no model calls needed)

**Description:** `Authorization(engine=...)` with a dict-backed `PolicyEngine` written in
the file: `define_role`, `seed` and `assign` land in the custom engine, the route and
per-resource gates decide through it, and the `/authz` admin API edits a role on it at
runtime. Role metadata lives in the OS db the object borrows.

**Result:** Exit 0. The engine held the three roles and three assignments after setup;
member ran (200), viewer read (200) and could not run (403), an unknown subject was
refused (403); the seeded admin listed `/authz/roles` (200) and widened viewer through
`PUT /authz/roles/viewer/scopes` (200), after which the viewer's run was allowed (200) and
the engine's own dict showed the new scope.

---

### fga_relationship_based.py

**Status:** PASS

**Test mode:** LIVE (in-memory FGA store)

**Description:** Relationship-based access through the `FGAClient` protocol. No
OpenFGA server is required — the example ships a stand-in implementing the same
two methods `OpenFGAClient` implements.

**Result:** Exit 0, no traceback. alice read and run allowed via her
relationship; bob and carol denied.

---

### roles_and_default_role.py

**Status:** PASS

**Test mode:** LIVE (in-process TestClient, throwaway SQLite, no model key)

**Description:** Two roles built from the scope lists (`member` = `READ + RUN`, `platform` =
`READ + RUN + PLATFORM`) passed as `Authorization(roles=[...])`, with
`UserDirectory(default_role=member)`. A new user's first request, an admin moving that user to
`platform` through `/authz`, a token that carries scopes, and a role created at runtime.

**Result:** Exit 0, no traceback. dana's first request created her as a member: reading the agent
ALLOWED (200), `GET /config` BLOCKED (403). After `POST /authz/subjects/dana@example.com/roles`
with `platform`, the same token got `GET /config` ALLOWED (200). A token with `config:read` was
ALLOWED on its scopes, and another new user with no scopes was BLOCKED as a member. The `support`
role was created (201) and listed beside `member` (default, 8 scopes) and `platform` (43 scopes).

---

### built_ins_need_their_own_scope.py

**Status:** PASS

**Test mode:** LIVE (in-process TestClient, throwaway SQLite, no model key)

**Description:** An AgentOS that serves Super Agent and a support team, with a `member` role
(`READ + RUN`), a `platform` role (`READ + RUN + PLATFORM`) and an `admin` role. Reads Super
Agent and lists the teams as each role, then with tokens that carry `teams:read`,
`teams:*:read` and `teams:superagent:read`.

**Result:** Exit 0, no traceback. The member read the support team (200), was BLOCKED on Super
Agent (403) and saw only `support` in the list. The platform user and the admin read Super
Agent (200), and the platform user saw `support` and `superagent`. The tokens with `teams:read`
and `teams:*:read` were BLOCKED (403); the token with `teams:superagent:read` was ALLOWED (200).

---

### console.html

**Status:** PASS

**Test mode:** LIVE (driven in a real Chrome via playwriter)

**Description:** The static browser console for the `/authz` admin API, served
from `http://localhost:3000` (a CORS-allowed origin) against a running
`manage_users_and_roles.py` and driven end to end in a real browser: connect
with the printed admin token, become bob (viewer), exercise the playground,
change his role live, and read every admin tab.

**Result:** Connect succeeded (`GET /authz/scopes` 200) and the persona bar
loaded. As bob (viewer): look 200, run 403 with the correct required-scope
message. After promoting bob to runner from the console (same token), the same
run returned 200; demoting back to viewer also took effect. Users, Roles and
Scope-catalog tabs rendered from the API; the Change-audit tab showed the live
`user.assigned bob ["viewer"] -> ["runner"]` entry and the Decisions tab showed
every allow/deny with its jti reference. No console errors.
