# Sources

- [Read a release twice](#read-a-release-twice) with local Markdown and no API key.
- [Triage GitHub issues](#triage-github-issues) in code or ask Super Agent to set up a monitor.
- [Read a Slack thread](#read-a-slack-thread) and keep a link to the original bug report.

## Read a release twice

The release notes change after the first scan. You still want one task to
explain the Python version check. Try this with Agno and SQLAlchemy from
the repository root. The example uses a temporary Markdown file and SQLite
database. It needs no API key.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_sources/heartbeat.py
```

Each scan discovers the page and reads its current content. The proposal
uses the page link and hash as evidence. Its `proposal_key` identifies
the requested work within this Source. Both scans print the first run ID
and the backlog contains one task.

Change the key to `f"python-version-check-{scan}"` to give each scan
a separate task. For a scheduled scan, try the
[weekly review](../05_routines/#review-a-goal-on-a-schedule).

## Triage GitHub issues

Set `OPENAI_API_KEY`. Start one server at a time from the repository root.
Stop it with Ctrl+C. A review sends selected reports to OpenAI and can
incur charges. Use a development database and treat reports as untrusted
input. This example leaves automatic acceptance off.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_sources/github_issues.py
```

[The server](github_issues.py) looks for open issues labelled `bug`
in `agno-agi/agno` updated within two days. The Routine asks Mini Agent
to read up to two. Follow [the review steps](#run-a-review) for
`sdk-bugs.bug-intake`. An empty backlog can mean there were no matching
reports. State persists in `tmp/github-issues.db`.

Without these filters a GitHub Source lists open issues and pull requests
updated within seven days. Use one Source per repository and adjust
`kinds`, `state`, `labels` and `days` together. A public repository needs
no token. If access requires one, supply the name of an environment
variable in `credential_ref` when declaring the Source. Consider who can
see task descriptions and evidence before connecting a private repository.

### Ask Super Agent to set up the monitor

Restart in chat mode. This uses `tmp/github-chat.db` and skips the
declaration. Send the following request once in a second terminal.

```bash
.venvs/demo/bin/python cookbook/08_company_os/04_sources/github_issues.py --chat
```

```bash
curl -s http://127.0.0.1:7777/teams/superagent/runs \
  -F 'user_id=ada' -F 'session_id=monitor' -F 'stream=false' \
  -F 'message=Monitor open issues labelled bug in https://github.com/agno-agi/agno updated within two days. Check every weekday at 9am London time. Leave proposed tasks for human review.'
curl -s http://127.0.0.1:7777/company/goals
curl -s http://127.0.0.1:7777/company/sources
curl -s http://127.0.0.1:7777/company/routines
```

Check the saved repository, filters, schedule and acceptance setting.
The monitor can make further model calls while this server is running.
Stop the server after trying it. The saved schedule can resume on restart.

## Read a Slack thread

Set `OPENAI_API_KEY`, `SLACK_TOKEN` and `SLACK_SIGNING_SECRET` in a
development environment with `slack-bolt`. Invite your bot to a dedicated
test channel. Give it `channels:read` and `channels:history` for a public
channel or `groups:read` and `groups:history` for a private one. Only
connect a channel whose contents can be shared with your model provider
and everyone who can read the task board.

Post “The export button returns a 500” as a new message. Reply with
“It only happens for large CSV files.” Start [the server](slack_threads.py)
with `SLACK_CHANNEL` set to its name. The server requires an explicit
channel before it opens the database.

```bash
SLACK_CHANNEL='#demo-bugs' python cookbook/08_company_os/04_sources/slack_threads.py
```

Run `product-quality.slack-intake` below. Check for a proposal that
mentions the CSV detail and links to the original thread. Each thread is
one document. A new reply to a thread started more than 24 hours ago
falls outside this example's window. The bot's own posts are excluded.

A fresh `tmp/slack-threads-*.db` is created for each server start. Compare
both scans before stopping the server. To report a discovery across
channels instead, try [Slack Findings](../06_findings/#send-a-finding-to-slack).

## Run a review

In a second terminal, copy the matching Routine ID into `ROUTINE_ID`.
Wait for the trigger to finish. Review the proposed tasks before accepting
anything.

```bash
base=http://127.0.0.1:7777/company
curl -s "$base/routines"
curl -s -X POST "$base/routines/ROUTINE_ID/trigger"
curl -s "$base/routines/ROUTINE_ID/runs"
curl -s "$base/tasks?routine_id=ROUTINE_ID"
```

Inspect the link and content hash in each task's evidence. Trigger the
same Routine again. The same issue or Slack thread should keep its task
ID. New reports may produce additional tasks. A failed read is different
from a successful scan with no proposals. Check the run error and the
bot's membership or GitHub rate limits before retrying.
