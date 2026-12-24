# Playbook and Super Agent

[Company OS](../) · [Examples in this section](./)

| File | Demonstrates |
| --- | --- |
| [Manage a playbook](../09_files/) | Record a decision, create a wiki page and resolve a conflicting edit with the async manager. |
| [Plan a release](../01_getting_started/#plan-a-release) | Prepare a Goal, Routine, Project and Task offline, then try [company details in chat](../01_getting_started/company_details/). |
| [Company files](../09_files/#find-and-attach-a-page) | Search the file tree and attach a page to a Task. |

Each Goal has a durable wiki folder, and a second folder holds company context.
A folder holds what was written in it: no page is created with a Goal or with the
company wiki. A Goal's objective is a field of the Goal, changed with
`PATCH /company/goals/{id}`, and `status.md` is the page agents report the Goal's
current work in, created by the first status that is written. GET `/company/goals/{id}/wiki`
lists pages; GET and PUT `/company/goals/{id}/wiki/{path}` read and write them.
The company wiki has the same surface at `/company/wiki`. Writes require the
filesystem `expected_version` read with the page; zero means create only. Conflicts
return 409. Pages are Markdown and paths must be relative and normalized.

Wiki reads require `wiki:read`; writes require `wiki:write`. Goal and company
pages are shared documents, so any caller with `wiki:write` can change them, and
every caller with read permission can read both. Company services use FileSystem;
its existing backend owns storage and version checks.

GET and POST `/company/decisions` use `decisions:read` and `decisions:write`.
Decisions are learning log entries in the `company` namespace, never a file.
Listings support text, agent, session and age filters plus standard paging.
The server stamps human identity; agents get identity from injected run context.
Super Agent holds no decision-log tools. Mini Agent holds none either and has no
decision log in its prompt, in a Routine run or a Task run: it reads Sources and
briefs that nobody vetted, so it neither writes Company decisions nor recalls
them. The API above and `CompanyTools` on your own agents write and search the log. A Task run on any other executor that holds
CompanyTools is refused a write to the log.
An agent you give `LearningMachine(decision_log=CompanyDecisionLogStore(db))`
recalls human and agent decisions across the company; explicit searches can
still filter by agent. The learning machine binds the agent ID when supplying
decision tools. Standalone CompanyTools leave agent attribution unset. The log
is append-only: later outcomes are new entries that reference the original
decision.

See [company files and task inputs](../09_files/reference.md) for the shared tree, version checks and explicit attachments.

Super Agent has the Company tools by default on supported databases. People do
Company work by talking to Super Agent at `/teams/superagent`. It reads company
details, Goals, Projects, Tasks, Sources and the playbook, proposes Projects
and Backlog Tasks, edits owned proposals, writes `status.md` with a version check,
saves company details and creates Routines. It can add website
Sources with permission and Goal ownership. When the person asks, it approves
a Project, accepts a Task and reviews a finished one; see [chat decisions](../04_tasks/execution.md#decisions-from-chat-and-mini-agent-tasks). Ownership changes, local Source additions, Goal
maintenance and outbound summaries are
not among its Company tools. Routines use the model from `GoalsConfig(model=...)`,
otherwise Super Agent's model, otherwise the first registry model. If none exists,
diagnostics warns, a Routine on Mini Agent fails with that reason, and manual APIs
still work.

Try [a local Source scan](../05_sources/) without a model or [a scheduled review](../06_routines/) with Mini Agent.

Optional Company tool arguments accept `null` for omission. Empty strings are
normalized to omission as well; omitted pagination uses 20 results on page 1.
Required identifiers and titles still require valid values.

Async PostgreSQL derives its default database ID from the connection URL and
schema, like synchronous PostgreSQL. Async SQLite already derives a stable ID
from its connection details. Reuse those details (or an explicit stable `id`)
after restart and across replicas so saved run database references resolve.
This does not rewrite references saved with older randomly generated IDs;
retaining a known old ID explicitly is necessary for those references.
