# Inspect the AgentOS runtime

Start with three checks that need no model key. Then follow a request through a server, measure construction time or resume a stream on another replica.

Run from the repository root in an activated environment. See [server setup](../#run-a-server) for the local address and shutdown instructions.

## Inspect a running server

Install the local SDK once. Start each example separately. With Uvicorn
use `--factory` for the `app()` functions below. The first three checks use
no model credentials. Send requests from another terminal.

```bash
uv pip install -e "libs/agno[os,openai]" httpx
python cookbook/99_docs/agent_os/runtime/shared_client.py
```

Open [the client status](http://127.0.0.1:7777/client-status) twice.
Look for `"open": true`. Stop the server and check the terminal for
`HTTP client closed: True`. No upstream request is sent.

```bash
python cookbook/99_docs/agent_os/runtime/timing.py
```

Run `curl -i http://127.0.0.1:7777/health`. Compare the `Server-Timing`
header with the one from `/config`. The measurement ends when the handler
returns a response. A streamed body can take longer.

```bash
export DEMO_SIGNING_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python cookbook/99_docs/agent_os/runtime/browser_access.py
```

Try this preflight, then change the origin to `https://unrelated.example.com`.
Only the allowed site receives a matching allow-origin header. A plain
`GET /config` still needs a token. Close the demo shell when done.

```bash
curl -i -X OPTIONS http://127.0.0.1:7777/config \
  -H 'Origin: https://app.example.com' \
  -H 'Access-Control-Request-Method: GET' \
  -H 'Access-Control-Request-Headers: authorization'
```

## Follow a run from request to storage

Set `OPENAI_API_KEY` privately. These requests can incur charges. Choose
one server per run. The review and evaluation examples write SQLite data
in the current directory. Use a fresh directory for private test data.

```bash
python cookbook/99_docs/agent_os/runtime/hooks_server.py
```

Send a request and compare its `run_id` with the server's completion log.

```bash
curl -sS http://127.0.0.1:7777/agents/editor/runs -F stream=false \
  -F 'message=Shorten this sentence. We have added support for CSV exports.'
```

[Review a change](reviews.py), then ask a follow-up in the same session.
Both turns and their traces should appear in `reviews.db`.

```bash
python cookbook/99_docs/agent_os/runtime/reviews.py
```

In a second terminal, send both messages. Change the session ID to start over.

```bash
for prompt in 'Review a change from limit > 0 to limit >= 0.' 'Which test should I add?'; do
  curl -sS http://127.0.0.1:7777/agents/code-reviewer/runs \
    -F stream=false -F session_id=review --form-string "message=$prompt"
done
```

[Check a returns policy](returns_suite.py) with two deterministic scorers.
The suite records its runs in `support.db`.

```bash
python cookbook/99_docs/agent_os/runtime/returns_suite.py
```

In another terminal, submit the smoke case, then repeat with `{}` for
the full suite. Read the returned ID at `/eval-runs/{id}`. Check whether
each answer includes both `30 days` and `/returns`.

```bash
curl -sS 'http://127.0.0.1:7777/eval-suites/returns/runs?background=true' \
  -H 'Content-Type: application/json' -d '{"tag":"smoke"}'
```

## Compare construction times without a model call

[Measure the time to construct an editor](evaluation_app.py). Run it twice
from the same directory. Then serve the results from `tmp/evaluation.db`.

```bash
uv pip install -e "libs/agno[os]" openai
python cookbook/99_docs/agent_os/runtime/evaluation_app.py
python cookbook/99_docs/agent_os/runtime/evaluation_app.py
python cookbook/99_docs/agent_os/runtime/evaluation_app.py --serve
```

In another terminal, inspect [the results](http://127.0.0.1:7777/eval-runs).
Look for two different **Build editor** IDs. Each average excludes two warmup
iterations and covers 20 measured iterations.

## Send a support request

Use the same dependencies and set `OPENAI_API_KEY` privately in the server
terminal. Only sample data belongs here. Each agent run can incur charges.

[Choose the team members](support_team_factory.py) when the request arrives.

```bash
python cookbook/99_docs/agent_os/runtime/support_team_factory.py
```

Send this from another terminal. Repeat without the `factory_input` field.
Only the first request offers a technical specialist to the coordinator.
Inspect the member runs to see whether the coordinator used that specialist.
The team stores sessions in `tmp/support_team_factory.db`.

```bash
curl -fsS http://127.0.0.1:7777/teams/support-team/runs \
  -F 'message=What does prorated mean? Why did my invoice export time out?' \
  -F 'factory_input={"troubleshooting":true}' -F 'stream=false'
```

Stop that server. [Translate a ticket into a draft reply](ticket_interface.py)
with a custom interface. It returns a draft for a person to review.

```bash
python cookbook/99_docs/agent_os/runtime/ticket_interface.py
```

In another terminal, send both fields, then omit the subject to see the
validation error. For an application with its own routes, try the
[custom FastAPI example](../../../05_agent_os/06_customize/basic.py).

```bash
curl -fsS http://127.0.0.1:7777/support/draft \
  -H 'Content-Type: application/json' \
  -d '{"subject":"CSV export","body":"My exported file is empty."}'
```

## Set a goal and review a proposal

[Your first goal](first_goal.py) starts Super Agent, CompanyOS and the scheduler. Use a private local environment with `OPENAI_API_KEY` set. Chat and scheduled checks can incur charges. The example uses `company.db` in the current directory. Use a fresh database for this walkthrough. Restarting with the same file resumes any active schedules.

```bash
uv pip install -e "libs/agno[os,openai,sqlite]"
python cookbook/99_docs/agent_os/runtime/first_goal.py
```

Open [the teams list](http://127.0.0.1:7777/teams) and look for Super Agent. Follow [Your first goal](https://docs.agno.com/guide/first-goal) to connect locally. Start with “Create a goal called Improve setup instructions. Leave it without a routine.” Check the goal under Company. Add a source and a routine only when ready to read external data. Review proposals before accepting them. Turn off any routine you created before stopping the server.

## Resume a stream on a second replica

[Two replicas](replica.py) share jobs and sessions in PostgreSQL. Redis carries live events and cancellation requests. Use dedicated local services and the same settings in both terminals. PostgreSQL needs permission to create tables. The defaults use the [local PostgreSQL container](../../../scripts/run_pgvector.sh) on port 5532 and a standalone Redis on port 6379. Set `REPLICA_DB_URL` and `REPLICA_REDIS_URL` privately to use different endpoints. Keep the database and the Redis prefix separate from other deployments.

Set `OPENAI_API_KEY` in both terminals. A run makes a paid model request and can keep running after the client disconnects.

```bash
uv pip install -e "libs/agno[os,openai]" "psycopg[binary]" sqlalchemy redis
python cookbook/99_docs/agent_os/runtime/replica.py --port 7777
```

Use the same environment in the second terminal.

```bash
python cookbook/99_docs/agent_os/runtime/replica.py --port 7778
```

Start a request from a third terminal.

```bash
curl -fsSN http://127.0.0.1:7777/agents/resumable-stream-agent/runs \
  -F 'message=Write a detailed guide to PostgreSQL transaction isolation.' \
  -F 'stream=true' -F 'background=true'
```

Stop curl with Ctrl+C while the run is active. Set `RUN_ID`, `SESSION_ID` and `LAST_EVENT_INDEX` from the last event you read. Leave both servers running.

```bash
curl -fsSN http://127.0.0.1:7778/agents/resumable-stream-agent/runs/$RUN_ID/resume \
  -F "session_id=$SESSION_ID" -F "last_event_index=$LAST_EVENT_INDEX"
```

Look for the same run ID and higher event indexes. To try cancellation, stop curl and follow [the cancellation steps](https://docs.agno.com/agent-os/background-execution/multi-replica) before the run finishes. Both workers can claim jobs. Stop both servers after the run finishes. Saved sessions remain in PostgreSQL.

See the [CompanyOS guides](../company_os/) for a source preview, triage routines and a manager that delegates release editing.
