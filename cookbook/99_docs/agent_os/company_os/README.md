# CompanyOS and Super Agent

Use the two previews to inspect the inputs without a model, account or server.
Then try the GitHub triage application or give Super Agent a release note to edit.
See [CompanyOS](../../../08_company_os/) for more examples.

From the repository root, activate the demo environment. The server examples
use relative paths for SQLite. Choose a fresh working directory so the scheduler
can only see your sample data. Use this same directory when restarting a demo.

```bash
source .venvs/demo/bin/activate
uv pip install --python "$VIRTUAL_ENV/bin/python" -e 'libs/agno[os,sqlite]' openai
repo="$PWD"
examples="$PWD/cookbook/99_docs/agent_os/company_os"
work=$(mktemp -d)
cd "$work"
```

## Preview sources and acceptance rules

```bash
python "$examples/preview_sources.py"
python "$examples/preview_policies.py"
```

The first script describes GitHub, Slack and website readers without contacting
those services. It creates three temporary files. The Markdown reader selects
two and the local Git reader selects one. Compare the paths and content hashes.
Add `draft.md` to one reader's path list to see how the evidence changes.

The second script compares two policies without applying them. Both restrict
input to `agno-github`, keep Project approval manual and use Mini Agent.
One caps open Tasks at two. The other accepts up to three Tasks in a week.
Finishing work only frees space under the first policy.

## Review GitHub proposals

Set `OPENAI_API_KEY` in the server terminal. Triggering the Routine reads public
issues and pull requests from `agno-agi/agno` and sends data to OpenAI. Model
runs can incur charges. Run one server at a time on `127.0.0.1:7777`. The
default examples have no authentication. Keep them local and stop with Ctrl+C.

```bash
python "$examples/company_app.py"
```

Look up the ID for `agno-maintenance.Triage GitHub issues` in
[the routines list](http://127.0.0.1:7777/company/routines).
Set `ROUTINE_ID` in a second terminal before running these commands.

```bash
base=http://127.0.0.1:7777/company
curl -fsS -X POST "$base/routines/$ROUTINE_ID/trigger"
curl -fsS "$base/routines/$ROUTINE_ID/runs"
curl -fsS "$base/tasks?goal_id=agno-maintenance"
```

The trigger waits for the scheduler. Check the run status and evidence even
when there are no proposals. Mini Agent proposes work for human review. It
cannot edit GitHub with this Source. The Goal and the on-demand Routine persist
in `company.db`. A saved schedule or acceptance policy also survives restart.

### Optional Task execution

Stop the server. To start accepted work, use a dedicated empty PostgreSQL
database. Set `QUEUE_DB_URL` to its `postgresql+psycopg://` URL. This starts a
worker that can pick up queued jobs and incur charges. Review saved policies
and the backlog before enabling it.

```bash
uv pip install --python "$VIRTUAL_ENV/bin/python" 'psycopg[binary]'
python "$examples/company_app.py" --queue
```

Use [the API](http://127.0.0.1:7777/docs) to review a proposed Task and choose
an executor. The queue uses PostgreSQL. The Goal and sessions stay in SQLite.

## Delegate to the Editor

Set `OPENAI_API_KEY`. The team and specialist can make separate paid calls.
The server saves sessions and traces in `team.db`. Use sample text.

```bash
python "$examples/manager_app.py"
```

In a second terminal, ask Super Agent to delegate a revision.

```bash
curl -fsS http://127.0.0.1:7777/teams/superagent/runs \
  -F 'message=Ask the Editor to shorten this release note: On 4 July we released version 2.3.' \
  -F 'stream=false'
```

Check the date and version in the response. Inspect
[the traces](http://127.0.0.1:7777/traces) to see whether the team called the
Editor. Start the server without `--slack-channel` for this local exercise.

### Optional Slack decisions

This mode can make paid calls and post real decisions, Findings and evidence
to Slack. Choose a private test channel whose members may see **all** the
work. Posting a Finding can clear it from shared Attention. Start with a fresh
`review.db` and synthetic data. The scheduler checks every 15 minutes.

Follow [the Slack setup](../../../05_agent_os/17_slack/README.md), invite the
bot, and set `SLACK_TOKEN` and `SLACK_SIGNING_SECRET`. Set `JWT_VERIFICATION_KEY`
to a private random HS256 secret of at least 32 bytes for local testing. Keep
it separate from Slack credentials. Only make the signed Slack event endpoint
reachable from Slack.

```bash
uv pip install --python "$VIRTUAL_ENV/bin/python" -e "$repo/libs/agno[os,sqlite,slack]"
python "$examples/manager_app.py" --slack-channel '#release-review'
```

Use a valid bearer token to manage Goals in this mode. Create an active Goal
and a backlog proposal. Look for one item at the next check. The channel
receives posts independently of reply permissions. To act in a thread, an
authorized operator must first grant the sender's Slack member ID a role
that permits Super Agent access and the intended action. See the
[sender authorization example](../../../05_agent_os/17_slack/authorize_senders.py).
Stop the server with Ctrl+C.
