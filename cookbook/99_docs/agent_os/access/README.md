# Control access to agents

Start with an in-memory permission check. The later examples use local tokens or a test issuer. Use a fresh terminal for each server so credentials from one example do not affect the next.

Run from the repository root in an activated environment. See [server setup](../#run-a-server) for the local address and shutdown instructions.

## Check a support role locally

[Check a role](support_role.py) before adding it to a server. This script uses in-memory SQLite. It needs no token or model key.

```bash
uv pip install -e "libs/agno[os,sqlite]"
python cookbook/99_docs/agent_os/access/support_role.py
```

Look for `support allowed` and `internal blocked`. The script checks the run permission for a sample subject. See [managed roles](../../../05_agent_os/26_authorization/) for examples that verify tokens on HTTP requests.

## Compare two callers

[Issue access](issue_access.py) uses an in-memory list of open issues.
It stores sessions in `issue_access.db`. Keep this server local. In a
fresh Bash shell with `OPENAI_API_KEY` set, start the server in the background.

```bash
uv pip install -e 'libs/agno[os,sqlite]' openai 'PyJWT[crypto]'
export DEMO_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python cookbook/99_docs/agent_os/access/issue_access.py &
```

After startup, run this in the same shell. These are local test tokens.

```bash
for user in user-123 user-456; do
  token=$(python -c '
import os, sys
from agno.os import create_dev_token
print(create_dev_token(sys.argv[1], secret=os.environ["DEMO_SIGNING_KEY"],
    audience="issue-demo", scopes=["agents:read", "agents:run"], expires_in=900))' "$user")
  curl -sS http://127.0.0.1:7777/agents/issue-reviewer/runs \
    -H "Authorization: Bearer $token" -F stream=false \
    -F 'message=Read issue 42 in engineering/api.'
done
```

Check the tool results. Only `user-123` can read the June import issue.
A close request pauses for confirmation. Reject it to leave the issue open.
Use `fg` and Ctrl+C to stop the server, then close the shell.

## Check authorization and public access

[Secure the runtime](secure_runtime.py) with your issuer’s verification key
in `JWT_VERIFICATION_KEY`. Keep the private signing key with the issuer.
No model key is needed to check discovery.

```bash
uv pip install -e "libs/agno[os]" "PyJWT[crypto]" openai
python cookbook/99_docs/agent_os/access/secure_runtime.py
```

In another terminal, compare anonymous `GET /config` (401) with requests from
your issuer. A valid non-admin token without `config:read` should return 403.
A token granting `config:read` should return 200.

[The public editor](public_editor.py) needs its own PostgreSQL development
database. Set `AGENTOS_DEMO_DB_URL` to a dedicated `postgresql+psycopg` URL
and `OPENAI_API_KEY` for the writing assistant. The server prepares shared
quota tables. Keep the product origin set to a test origin. Start in a new
terminal without JWT or service-key settings.

```bash
uv pip install -e "libs/agno[os]" "PyJWT[crypto]" openai "psycopg[binary]"
python cookbook/99_docs/agent_os/access/public_editor.py
```

Check that `GET /agents` lists only the assistant and `GET /config` returns
404. Stop the server. To compare operator access, set `JWT_VERIFICATION_KEY`
and restart with `--operators`. Anonymous config access should now return 401.
Public runs can still consume model credits. Review the
[public API guide](https://docs.agno.com/agent-os/public-surface) before use.

## Serve managed roles or a user directory

[managed_access.py](managed_access.py) assigns roles in a dedicated test PostgreSQL database and records authorization decisions. Use a different empty database for each mode. Startup writes initial roles and, with `--directory`, sample profiles. Changes persist. Running the agent sends the prompt to OpenAI and can incur charges.

Set `COOKBOOK_DB_URL` to a disposable `postgresql+psycopg://` URL. Use a test issuer and set `JWT_VERIFICATION_KEY` to its RS256 public key, `AGNO_ADMIN_SUBJECT` to a separate administrator subject and `OPENAI_API_KEY` for model requests. Use a test account with subject `user-123`. Keep any signing keys with your issuer.

```bash
uv pip install -e 'libs/agno[os]' openai 'psycopg[binary]' 'PyJWT[crypto]'
python cookbook/99_docs/agent_os/access/managed_access.py
```

In a second terminal set `DEMO_TOKEN` to the sample user's token with audience `managed-roles-os`. The runner can read and run the research agent.

```bash
curl -fsS -H "Authorization: Bearer $DEMO_TOKEN" http://127.0.0.1:7777/agents
```

Stop with Ctrl+C. Point `COOKBOOK_DB_URL` at the other test database, add `--directory` and use a token with audience `managed-users-os`. The viewer can list agents but cannot run them. Compare the viewer's 403 on `/users` with the administrator's list of profiles.
