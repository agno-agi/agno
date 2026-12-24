# Heartbeat and Source readers

[Company OS](../) · [Examples in this section](./)

| File | Demonstrates |
| --- | --- |
| [Read a release twice](../05_sources/) | Use a stable proposal key to avoid duplicate work when a local Source changes. |
| [Paused weekly review](../06_routines/#review-a-goal-on-a-schedule) | A visible, initially disabled Routine that a human enables through the API used by the UI; activation survives restart. |

Import `Goal`, `Source` and `Routine` from `agno.goals` and pass `goals=[...]` to
`AgentOS`. You can also declare them in YAML. Choose one place for declarations.
The earlier `company.goals` and `company.products` YAML keys still work.

```yaml
goals:
  - id: documentation
    name: Documentation
    objective: Keep docs current
    sources:
      - type: markdown
        reference: /workspace/docs
        credential_ref: DOCS_ACCESS_TOKEN
    routines:
      - name: intake
        template: intake
        executor_type: agent
        executor_id: source-reader
        cron: "0 9 * * 1-5"
```

Set `enabled=False` on a Python `Routine` (or `enabled: false` in YAML) to
create it visibly but inactive. The default is `True`. Enable it later from the
UI or `POST /company/routines/{id}/resume`. The initial value applies only when
creating a routine; startup preserves saved enabled/disabled choices and other
human edits. The same flag is accepted when creating a routine through the API
or the sync/async `CompanyManager` and Company tools.

The executor must already be registered; an invalid declared target fails startup
with an error naming the Goal, the Routine and the executor. Give it `CompanyTools(db)` and
`load_routine_skills()` for reader, Intake and Summary tools. AgentOS binds its
interfaces to custom `CompanyTools(db)` executors automatically; an explicit
`interfaces=` override is preserved, and `summary_tools=False` disables delivery.
Super Agent has no outbound Summary tool; Mini Agent does. Enable the existing AgentOS scheduler and queue to run schedules; the
cookbook only creates and inspects them. Scheduling alone never grants acceptance.
The OS scheduler database owns Routine definitions/history even with a separate
Company database. `metadata.routine_ids` links them to Goals.

The templates are packaged `SKILL.md` files under `agno/company/skills`, loaded
through `LocalSkills`. Creation snapshots the selected Skill's instructions into
the schedule, with the Goal id explicitly included in the model message.
Following scheduler behavior, restarting or editing a Skill or code declaration
never overwrites saved schedule instructions.

## Update saved Routine instructions

For an existing Routine, inspect its saved instructions before upgrading a
proposal workflow. Keep its custom objective, evidence requirements and constraints,
and add the Project approval step: create Backlog proposals in a suitable Project,
then wait for human approval before accepting or running its Tasks.

Apply the **complete revised instruction text** with an authorized PATCH:

```http
PATCH /company/routines/{routine_id}
Content-Type: application/json

{"instructions": "Your complete revised instructions, including the Project approval step."}
```

The `instructions` field replaces the saved text; it does not append a paragraph.
Supply the instruction text only, without the stored Goal-context prefix;
the endpoint adds that context. Do not send the schedule's raw payload or
delete/recreate the Routine. An instructions-only update retains its ID, owner,
executor, cadence, run history and acceptance policy. Keep customized instructions
instead of replacing them wholesale with a new template.

Make the update between runs. A scheduled Routine can be paused while editing
and resumed afterward; on-demand Routines cannot be paused. An in-flight run may
still use its original instructions. Read back the saved instructions, restart,
and verify a subsequent run can create Backlog proposals before Project approval.
Acceptance and execution still wait for approval. Existing Task auto-accept policies
still apply where configured; this edit does not grant Project approval or change them.

## Source readers

Source types are `git` (a local checkout), `markdown` (a
file or directory), `website` (a single page) and `slack` (the threads started lately in
one channel, described below). Optional `config.paths` limits
local reads to relative files. Workspace exclusions and path confinement apply;
credential references name environment variables, whose presence diagnostics
report without disclosing values. These readers use local files or an unauthenticated
website GET: `credential_ref` is a diagnostic prerequisite, not an authentication
adapter, and its value is never passed to an executor or reader.
Source reads require `sources:read`, not a separate filesystem grant.
`read_goal_source` without `path` returns a content-free index (`data`,
`total_count`, `next_offset`). Use a filename glob in `pattern` and `offset`/`limit`
to page through it. Discovery does not open document contents. Pass a returned
`path` to read one document; the response contains evidence and up to 8,000
characters by default (`max_chars` can be 1..16,000). `next_content_offset` lets
you continue a large document using `content_offset`. Every tool response is
capped at 64 KiB of serialized JSON, including metadata. The full-document
`content_hash` must stay the same across fragments; reread if it changes.
Selection can narrow but never expand a human's `config.paths`, and Workspace
exclusions and root confinement still apply. Website Sources only read their
configured URL. The programmatic whole-Source `read_source` API still skips
undecodable/oversized directory entries and reports `skipped_paths`; explicit
selected-file reads fail on reader errors.
Source reads produce evidence with the run id,
a SHA-256 hash of reader content, and a link. Task deduplication is per Goal,
including completed and soft-deleted proposals. Failed reads create no proposals.
Reader failures fail the executor and Routine run, appear in Routine history,
and contribute to the Goal's failed attention count. Routine authority uses
the configured Source's confined reader under `sources:read`; the human creating
the Routine does not need an additional `filesystem:read` grant.
Reading files creates no Tasks. The reader first decides whether useful work is
needed, then supplies a title, concise brief, selected `evidence_links`, an
`evidence_hashes` mapping from each selected link to the `content_hash` observed
in the preceding read, and a stable Source-local `proposal_key` to Intake.
Intake rereads only the selected links, verifies their hashes, and rejects
evidence changed since observation. Read again and reconsider the proposal after
such a rejection. It stores hashes and links, without copying document content
into the Task. Reuse the issue key across content and wording edits; a distinct issue
has a distinct key. Database uniqueness remains scoped to the Goal.
Routines must use evidence-backed Intake: plain `propose_company_task` and
Company service Task creation reject Routine authority. Human and Super Agent
proposals retain their normal behavior.

### A Slack channel

`Source(type="slack", reference="#bugs", config={"lookback_hours": 24})` reads the
threads started in one channel, given by name, in the last `lookback_hours`: 24 by
default, 168 at most. Each thread is one document: the first message and the replies it
has when it is read, with who wrote each and when. Its link is the permalink of the first
message, which opens the thread in Slack, and its `path` in the index is the thread's
timestamp. Try the [Slack example](../05_sources/#read-a-slack-thread).

- Name the channel on the Goal's Source. A channel the Slack bot is a member of can be a Source. What people
  write there reaches Task titles and briefs on the Company board, and from there what
  Super Agent reports.
- The reference is the channel's name, `#bugs`, or its channel ID.
- The channel Super Agent posts its own reports to is never read, by name or by ID, also
  after it is renamed.
- A Source added in chat or through the API is stored under the channel's name and bound to
  the workspace and channel ID it stands for that day. A rename does not move it to
  another channel. A Source declared in code is bound the same way, by the first read
  that finds its channel, and it keeps that channel across restarts. A channel a person
  added in chat and the same channel declared in code are one Source.
- The channel is read with the token of the Slack interface on AgentOS. A Slack Source
  takes no `credential_ref`.
- The bot must be a member of the channel: invite it. Adding a channel it is not in is
  refused with the next step, "Invite me to #bugs, then ask me again.", and nothing is
  saved. A declared Source for such a channel fails each read until the bot is invited.
- One thread is one Task: a later scan that proposes work from the same thread gets the
  Task that exists, whatever key the model gives. The Routine is told to cite one thread
  per proposal.
- A read that finds no thread says the channel was read and nobody posted. A read Slack
  refuses, as for a missing permission, is an error and fails the Routine run.
- The bot's own messages are left out, and a thread the bot started is not a document, so
  a Routine never proposes work from what the bot itself posted.
- The window selects by when a thread started, not by its latest reply. A thread started
  inside the window is read again on each scan, so a reply that comes later is seen. A new
  reply to a thread that started before the window is not seen, however often the Routine
  runs: keep the window longer than the time people take to answer. `lookback_hours` is not
  how often a Routine runs. At most 200 threads are listed, and 200 replies read per thread.
- The index gives, for each thread, the start of its first message and its reply count, so
  the Routine reads only the threads that may hold work. Each thread it reads is one tool
  call, and a run stops at the tool call limit (96 by default). A post that shows no text
  and has no replies, as an image alone, is not listed.
- The read uses only the bot token. The signing secret is what the Slack interface needs
  to accept events from Slack.
- With several Slack bots attached to AgentOS, a Source says which workspace it reads:
  `config={"team_id": ...}`. Without it the read is refused; no bot is picked for it. Two
  bots in the same workspace are also refused: a Slack Source needs exactly one.
- The Slack app needs `channels:history` and `channels:read` for a public channel, and
  `groups:history` and `groups:read` for a private one. The manifest in
  `agno/os/interfaces/slack/manifest.json` lists all four. An app installed without one
  of them must add it and be reinstalled to the workspace; the read says which is missing.
- The same setup works from chat with Super Agent. "Monitor this channel", said in a Slack
  channel, uses that conversation's channel ID and workspace. "Monitor #bugs", said anywhere
  else, finds the channel by name through the Slack interface. Either way Super Agent
  creates the Goal, its Source and a Routine, and asks how often to check when that was
  not said. A Routine or Task run cannot add a channel. Asking for a channel the Goal
  already declares in code returns that Source.
- A Routine created in chat on a Goal that reads a Slack channel only proposes: its
  auto-accept is stored off.
- Anyone in the channel can write a message, so every proposal of a Goal that reads a Slack
  channel waits for a person, also where the Routine's auto-accept is on. A policy accepts
  them only when its `source_ids` names every Slack channel and GitHub Source of the Goal.
- An alert an integration posts is read as it shows: the text of its blocks and attachments,
  its fields, and each button with the link it opens. The evidence link stays the thread's
  permalink in Slack.
- A channel is its workspace and channel ID, so one channel is one Source on a Goal however
  it is named, and one thread is one Task whichever Source read it.

`/company/routines` wraps the scheduler. Writes require both `routines:write`
and `schedules:write`; histories require `routines:read` and `schedules:read`.
Routine creation saves the schedule disabled, links its id to the Goal, then
activates it through the scheduler. If linking or activation fails, retrying the
same request as the same creator resumes the pending creation. Edited requests
and already-created schedules still return 409; a retry never undoes a deliberate
pause. Resume also repairs a missing Goal link before activation.

Routine reads and histories are company-wide, including under user isolation.
Like Projects and Tasks, any caller with the Routine write scopes can add a
Routine to any active Goal, including an unowned declared Goal, and edit,
pause or resume any Routine; the creator stays recorded on the schedule.
Pause/resume use scheduler disable/enable and its filtered state response; saved
authorization claims are never returned. Routine schedule names follow scheduler
validation, including the 255-character limit on `goal_id + "." + name`.
Invalid names return 422 before creation, including setup. Sources use `sources:read`,
`sources:write` and `sources:delete` on any Goal.
`POST /company/setup` uses `goals:write` to seed a blank deployment; nested
Sources and Routines also require their own write permissions. Retries and
restarts repair interrupted creation and linking, retain existing edits and do not
restore archived records. Setup returns 201 for creation and 200 for a retry.
If the deployment already has Goals other than this setup identity, setup
returns 409.

Summary uses Goal metadata such as
`{"summary": {"interface": "slack", "destination": "C012345"}}` and the matching
interface configured on AgentOS. The executor supplies its narrative to
`summarize_company_goal`; the page includes counts, that narrative, changes
since the last delivered summary, and failed-Task details. Summary updates the versioned
`summary.md` Goal wiki page before delivery. Delivery receipts and the last
delivered snapshot persist in a separate Goal filesystem namespace, outside
the wiki and executor input, so report retention cannot resend a delivered run or
reset the change baseline. Existing report receipts migrate before expiry.
A repeated run does not resend after intervening successful runs;
a transport failure remains a failed run with the report retained and the previous
delivery baseline unchanged. The baseline advances with the receipt only after
transport succeeds, so the next report still includes undelivered changes. Provider
retry guarantees still apply if a process dies after sending but before recording
success. The [Slack walkthrough](../07_findings/#send-a-finding-to-slack) can deliver real messages when configured.

Task evidence identity and deduplication are part of the initial Company schema.
Task responses expose `origin`, `routine_id` and `dedupe_key`. Human-created Tasks
have origin `human`, agent proposals, including Super Agent's, have `product_manager`, and Routine
proposals have `routine` with the trusted Routine id.
Check [the acceptance defaults](../06_routines/acceptance.md) for your setup. Code declarations and Routines created through chat can have different defaults.
