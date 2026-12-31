# AgentOS authorization

Start with Bob. As a viewer he can read the research agent. Change his role to
member and he can run it. Remove the role and he loses both permissions.

Run from the repository root in your active virtual environment. The terminal
examples use local data and need no model key. A successful model run from
the browser console requires `OPENAI_API_KEY` and can incur charges.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai 'pyjwt[crypto]'
examples=cookbook/05_agent_os/26_authorization
python "$examples/managed_roles.py"
```

Follow the same subject through three decisions in an in-memory database.

| Bob's role | Read the research agent | Run the research agent |
|---|---|---|
| Viewer | Allowed | Blocked |
| Member | Allowed | Allowed |
| No role | Blocked | Blocked |

## Try a policy in the terminal

These examples print decisions and exit. They simulate the identities and
claims that a server would obtain after token verification.

| File | What to look for |
|---|---|
| `managed_roles.py` | Bob gets a role, changes roles and loses access. |
| `idp_roles_claim.py` | Erin's stored role applies when the claim is absent. A role claim takes precedence. |
| `custom_authorization_provider.py` | A tier grants specific agent actions. The route gate blocks unrelated permissions. |
| `built_ins_need_their_own_scope.py` | Compare the support team with Super Agent. A type-wide or wildcard team read grant misses Super Agent. |

## Run a local server

Each remaining example serves one AgentOS at `http://127.0.0.1:7777` with a
new temporary SQLite database. Stop it before starting another. The database
and any local audit file disappear on shutdown. Use a fresh shell with no
existing AgentOS or JWT settings.

Three examples have a self-contained mode. Set the path in your new shell and run one server in the foreground.
Use a second terminal for requests. Stop the server with Ctrl+C.

```bash
examples=cookbook/05_agent_os/26_authorization
python "$examples/directory_without_auth.py"
python "$examples/manage_users_and_roles.py" --console
python "$examples/idp_workos_auth0.py" --demo
```

- `directory_without_auth.py` runs a workflow without a model. Submit two different user IDs and see
  them in the directory. Anyone can assert an ID here. Use only sample data.
- `manage_users_and_roles.py` serves [the console](http://127.0.0.1:7777/dev/console). Paste the
  temporary token printed by the server. Try viewing the research agent as Bob,
  then give him the runner role. Only console mode mounts `POST /dev/mint`,
  and only an admin can issue a token. The browser forgets the token on reload.
  In API mode, even an authenticated admin gets HTTP 404 on `/dev/console`.
- `idp_workos_auth0.py` creates a temporary RSA key pair and a local public key set. The
  printed member token reads the agent and gets HTTP 403 for `/config`.
  To use an identity provider instead, omit `--demo` and set `JWT_JWKS_FILE`,
  `JWT_ISSUER` and `OS_ID` to the public key file, issuer and intended audience.
  The provider maps the verified `roles` claim to permissions.

```bash
base=http://127.0.0.1:7777

# directory_without_auth.py
curl -sS "$base/workflows/inbox/runs" -F user_id=alice -F message=Hello -F stream=false
curl -sS "$base/workflows/inbox/runs" -F user_id=bob -F message=Hello -F stream=false
curl -sS "$base/users"

# idp_workos_auth0.py, with the temporary member token in MEMBER_TOKEN
curl -i -H "Authorization: Bearer $MEMBER_TOKEN" "$base/agents/research-agent"
curl -i -H "Authorization: Bearer $MEMBER_TOKEN" "$base/config"
```

## Try the same request before and after a change

For the other servers use a disposable signing key. In a fresh interactive shell
run this setup once from the repository root. The helper takes a subject followed
by optional scopes. It signs a local token with a one-hour lifetime.

```bash
examples=cookbook/05_agent_os/26_authorization
base=http://127.0.0.1:7777
export JWT_VERIFICATION_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"

demo_token() {
    python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[1], secret=os.environ["JWT_VERIFICATION_KEY"],
                       audience="authorization-demo", scopes=sys.argv[2:]))
' "$@"
}

alice="Authorization: Bearer $(demo_token alice)"
bob="Authorization: Bearer $(demo_token bob)"
operator="Authorization: Bearer $(demo_token operator agent_os:admin)"
python "$examples/managed_users.py" &
```

Wait for startup, then use the same shell. The three reads as Bob should
return 200, 403 and 200 with the *same* token.

```bash
curl -i -H "$bob" "$base/agents/research-agent"
curl -i -X PATCH -H "$alice" -H 'Content-Type: application/json' \
    -d '{"disabled":true}' "$base/users/bob"
curl -i -H "$bob" "$base/agents/research-agent"
curl -i -X PATCH -H "$alice" -H 'Content-Type: application/json' \
    -d '{"disabled":false}' "$base/users/bob"
curl -i -H "$bob" "$base/agents/research-agent"
```

Bring the server to the foreground with `fg` and stop it with Ctrl+C.
Start another with `python "$examples/managed_roles_audit.py" &`, replacing
the filename as needed. The next table gives a request to try for each server.

| File | Try this in the same shell |
|---|---|
| `managed_users.py` | Use the commands above. A new visitor gets the viewer role on first use. |
| `managed_roles_sessions.py` | See the two sample sessions with `curl -sS -H "$bob" "$base/sessions?type=agent"`. Try deleting one below. |
| `managed_roles_audit.py` | Read the agent as Bob. Compare `curl -sS -H "$alice" "$base/authz/audit"` with `curl -sS -H "$alice" "$base/authz/decisions"`. |
| `complete_setup.py` | Try `curl -i -H "$bob" "$base/users"` and repeat with `"$alice"` or `"$operator"`. Alice has an admin role. The operator has an admin scope. |
| `manage_users_and_roles.py` | In API mode, `curl -i -H "$operator" "$base/authz/roles"` lists roles. The seeded admin subject defaults to `admin@example.com`. |
| `manage_users.py` | `curl -i -H "$operator" "$base/users"` lists users. The same caller gets 404 on `/authz/roles` because this server installs only the scope provider. |
| `user_management_metrics.py` | `curl -sS -H "$alice" "$base/users/metrics"` shows six users, one disabled and two analysts. |
| `custom_audit_sink.py` | Read the research agent as Bob and then as an unknown user. Inspect the printed JSON Lines path while the server is running. |
| `custom_policy_engine.py` | Replace a role's scopes using the admin API below. The in-memory engine stores the change for this process. |
| `fga_relationship_based.py` | Bob can read the research agent. Carol needs a relationship or a matching token scope. Compare the two requests below. |
| `roles_and_default_role.py` | Promote Dana from member to platform and retry `GET /config` below. |

```bash
# managed_roles_sessions.py. Bob gets 403 and Val gets 204. Only one sample session remains.
curl -i -X DELETE -H "$bob" "$base/sessions/sess-123"
curl -i -X DELETE -H "Authorization: Bearer $(demo_token val)" "$base/sessions/sess-123"

# custom_policy_engine.py. Carol can read the agent until Alice removes that permission.
carol="Authorization: Bearer $(demo_token carol)"
curl -i -H "$carol" "$base/agents/research-agent"
curl -i -X PUT -H "$alice" -H 'Content-Type: application/json' \
    -d '{"scopes":["sessions:read"]}' "$base/authz/roles/viewer/scopes"
curl -i -H "$carol" "$base/agents/research-agent"

# fga_relationship_based.py. Either provider can grant access. Expect 403, then 200.
curl -i -H "Authorization: Bearer $(demo_token carol)" "$base/agents/research-agent"
curl -i -H "Authorization: Bearer $(demo_token carol agents:research-agent:read)" \
    "$base/agents/research-agent"

# roles_and_default_role.py. Provision Dana on first use. Expect 403 on config before promotion and 200 after.
dana="Authorization: Bearer $(demo_token dana)"
curl -i -H "$dana" "$base/agents/research-agent"
curl -i -H "$dana" "$base/config"
curl -i -H "$operator" -H 'Content-Type: application/json' \
    -d '{"role":"platform"}' "$base/authz/subjects/dana/roles"
curl -i -H "$dana" "$base/config"
```

Close the demo shell when finished. Run the self-contained examples in a
fresh shell so AgentOS picks up no leftover verification keys.

## Evaluation access for platform users

Any role built with `READ + RUN + PLATFORM` can list registered suites and read
results (`evals:read`). It can also run suites, submit custom evaluations, update
runs and cancel them (`evals:write`). Runs can incur model costs. The caller
still needs permission to run the target agent or team. With user isolation
enabled, platform users can only see their own results. Deletion requires
`evals:delete`, which `PLATFORM` omits. A member with only `READ + RUN` has
no evaluation access.

After upgrading Agno and restarting, newly created roles using `PLATFORM`
include both scopes. AgentOS preserves existing stored scopes, even for roles
originally defined in code. An administrator can add the missing permissions
with `PATCH /authz/roles/{slug}/scopes`. Inspect `GET /authz/roles/{slug}` first.
Omit any denied scopes from the upsert. Adding an allow for the same scope
overwrites its deny. For example, if `evals:write` is denied, send only
`{"upsert": ["evals:read"]}`. If both permissions are missing and approved,
the following request grants both while leaving other entries intact.

```json
{"upsert": ["evals:read", "evals:write"]}
```

AgentOS checks managed roles on each request, so users can keep their current
tokens after a role update. If access comes only from scopes embedded in a
token, update the issuer and obtain a new token.

## Choose an approach

| You have | Use |
|---|---|
| Only JWT scopes, no directory | `07_security` — no provider needed |
| No identity provider, want roles in your DB | `managed_roles.py` + `managed_users.py` |
| An existing IdP (WorkOS / Auth0 / Okta) | `idp_roles_claim.py` (roles on the token, definitions in your DB) or `idp_workos_auth0.py` (a provider of your own) |
| Your own policy backend, but keep the `/authz` admin API | `custom_policy_engine.py` |
| Audit events that belong in your SIEM or log pipeline | `custom_audit_sink.py` |
| Permissions that depend on relationships, not roles | `fga_relationship_based.py` |
| An authorization service of your own | `custom_authorization_provider.py` |

A list of providers grants access when any provider allows the request.
For relationship-only access in `fga_relationship_based.py`, pass `FGAAuthorizationProvider(fga)` alone.

## Token Verification

The server verifies who issued a token and which audience should accept it.
The policy then decides what the caller may do. `idp_workos_auth0.py` supplies both
values when configuring token verification.

```python
Authorization(
    verification_keys=[PUBLIC_KEY],
    verify_audience=True,
    audience=OS_ID,
    issuer="https://acme.example-idp.com/",
)
```

## Additional Resources

- [AgentOS Security documentation](https://docs.agno.com/agent-os/security/overview)
- [Security](../07_security/) — authentication, JWT scopes, service accounts, user isolation
