# Let Alice use Math Helper

Use the [chapter setup](../README.md#start-locally) and run commands from the repository root.

[Managed access](managed_access.py) grants Alice permission to discover and run Super Agent and Math Helper and reopen her sessions. The server checks the audience and uses managed roles for permissions. Session isolation keeps other users' conversations private.

From the repository root, create a temporary development key and a token for Alice. Use a disposable local shell. The token stays in a shell variable.

```bash
export JWT_VERIFICATION_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
alice_token="$(python -c '
from os import environ
from agno.os import create_dev_token
print(create_dev_token("alice", secret=environ["JWT_VERIFICATION_KEY"], audience="manager-access-demo"))
')"
```

In the same shell, start the server in the background. It stores sessions in `tmp/manager-access.db`. Discovery works without a model key. To chat as well, set `OPENAI_API_KEY` before startup.

```bash
python cookbook/07_super_agent/03_operations/managed_access.py &
```

Once the server is ready, try the same request twice. Expect HTTP 401 without a token and HTTP 200 with Alice's token.

```bash
curl -i http://127.0.0.1:7777/teams/superagent
curl -i http://127.0.0.1:7777/teams/superagent -H "Authorization: Bearer $alice_token"
```

This optional request spends model credits. Look for Math Helper's answer of 42. Alice cannot publish a new component or create schedules.

```bash
curl -s http://127.0.0.1:7777/teams/superagent/runs \
  -H "Authorization: Bearer $alice_token" \
  -F 'message=Run math-helper to multiply 6 by 7.' -F 'stream=false'
```

Bring the server back to the foreground with `fg` and press Ctrl+C. Then clear the local credentials.

```bash
unset JWT_VERIFICATION_KEY alice_token
```

[All Super Agent examples](../README.md)
