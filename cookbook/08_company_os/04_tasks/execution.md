# Task execution and chat decisions

[Company OS](../) · [Examples in this section](./)

| File | Demonstrates |
| --- | --- |
| [Execute a Task](../04_tasks/#run-a-task-on-a-durable-queue) | Run approved work on the durable queue, inspect its history and see what needs review. |
| [Start from the board](../04_tasks/#start-directly-from-the-board) | Choose a workflow from Backlog and read the board by status. |
| [Shared task session](../04_tasks/#share-a-task-session) | See who started each revision and who owns the session. |
| [Accept one proposal](../06_routines/#accept-one-task-from-a-release-review) | Use a bounded policy with a local release note and two workflows. |
| [Work from chat](../10_examples/task_chat/) | Start a task, review a proposal and send a decision to a worker. |
| [Automatic feedback review](../10_examples/automatic_feedback/) | Let a Routine propose and accept a documentation fix. Compare a declared policy with one a person authorizes. |
| [Slack threads](../05_sources/#read-a-slack-thread) | Keep a thread and its replies together as evidence for one proposed task. |

Use the [durable queue example](../04_tasks/#run-a-task-on-a-durable-queue)
to try both an accepted Task and a direct start from Backlog. The example uses
PostgreSQL for the queue and stores records in PostgreSQL or local SQLite.

POST `/company/tasks/{id}/runs` accepts an optional `attempt`. Without it, the request
joins the reserved attempt, otherwise it starts the next one. Repeating
an active attempt returns the first run. In review, a stale attempt returns 409.
A full queue returns 429 without changing an accepted Task or consuming the
attempt; retry the same attempt when capacity is available.
The durable ticket is accepted before the Task moves to In progress, and the worker
can recover that update if the submitting process stops. If acceptance changes
before the Task can reserve a fresh ticket, the request returns 409 and cancels
the waiting ticket; an already-claimed ticket is rejected by the worker.
To request a revision from In review, POST to the runs route without `attempt`, or with
`attempt` equal to the highest recorded attempt plus one. The reservation writes the In review
to In progress transition and clears the previous result, retaining the same
session and executor. A rejected submission leaves the result and lifecycle unchanged.
A fresh Ready Task starts attempt 1. Work returned to Backlog, edited, and accepted
again starts the next unused attempt from Ready, retaining its session. A Backlog
Task starts only when the request names `executor_type` and `executor_id`: the route
accepts it with the same checks as moving it to Ready, then starts the run. If
the run does not start, the Task returns to Backlog with the refusal as the
transition reason. Repeating the start joins its run while the Task is Ready or
its run is unfinished; after the run ends, the repeat returns 409. A failed or
cancelled run moves the Task to In review, where starting it again runs its next attempt. No
revision feedback field is accepted by this request. Each Task retains one session. GET on the same route returns ordinary session runs
with `limit` and `page`. GET `/company/runs/{id}` reads an individual run and
POST `/company/runs/{id}/cancel` uses the executor's existing cancellation route.
The Company route returns 409 when the run has already ended, and saves the run's result on a Task still
In progress without it; the executor's own cancel route still answers 200 for that run.

Each Task response carries `last_run` (status, attempt, run id and times of its latest
run) and `allowed_transitions` (each target, whether the move is allowed now, and why
not).

Start rechecks the registry, `tasks:write`, `wiki:read` and the executor's run
permission. Registry-only executors receive their ordinary routes when Company
is enabled. Each executor needs a run database, and execution requires
`QueueConfig(durable=True)`. Every attempt runs as the Task's accountable owner,
`task.user_id`. Company checks the starting human's current executor run permission
first, then uses the internal service transport with the Task owner header. The
owner does not need the executor's run permission; that permission belongs to the
acting human. For an unowned Task, Company records the executor's default user as
the effective session owner and reuses it on later attempts, even if that default
changes. Cancellation checks the acting human's executor permission too, then
uses the recorded run owner for cancellation and Task reconciliation. A refused
cancel leaves the queue ticket unchanged.
The attempt transition records that human as `started_by`; automatic starts record the
policy's accepting human. Revisions by another authorized collaborator keep the
same session and owner in both isolation modes. The ordinary session ownership
check still rejects unrelated sessions. For a legacy session created by a starter,
Company recovers with the recorded reservation identity and transfers an idle
session to the Task owner only after matching its original reservation and run. Engineering executors cannot be started yet. Framework-reserved executors,
including Super Agent and Platform Builder, cannot be accepted or started as
Task executors.

Executor input contains only the Task brief and its evidence, and on a retry
after a send-back the reviewer's reason and the earlier result. When something was
attached to the Task it also holds that, under `context`; see "What a Task run is
given". No executor receives a wiki page or a Goal page that was not attached. Queue retries use the
existing queue policy. A Task run whose worker was lost, by a crash or a shutdown, is executed once
more from the Task's input, so a tool call the lost execution made is made again; a run lost a second
time is failed. A run of a Claude or Codex agent that asks a person for permission and runs outside
a sandbox is failed at the first loss and not executed again. A run that was continued after a pause
gets one execution, whatever the queue's setting: when its worker is lost it goes back to waiting for
the person while its saved run still says paused, and is failed once the run has saved progress past
the pause, as an agent with `checkpoint="tool-batch"` does. The second execution is only for a lost
worker: a run that fails by itself is failed on its first execution. With
`QueueConfig(max_attempts=...)` of 2 or more, that setting governs instead, except for a continued run.
Results are saved on the Task, and every ended run moves it to
`in_review`. Retryable failures remain outside failed attention while the queue
has attempts left. An exhausted, permanent or cancelled run leaves the Task
In review with a visible `ERROR` or `CANCELLED` result. It can start another numbered attempt or return to
Backlog for replanning. Executors cannot acquire scheduler mutation authority.

GET `/company/attention?goal_id=...` returns `proposals`, `in_review` and
`failed` counts using the Task list filters. Omitting Goal counts all work.
Attention and run reads are company-wide with `tasks:read`; Task lists also
accept `failed=true`. Failed work means a Task In review whose latest result
is `ERROR` or `CANCELLED`, so it is counted under both `in_review` and `failed`. A Task whose run
failed before a release moved failed Tasks to review is still In progress, and counts as failed too.
Moving the Task to Cancelled, Backlog, Ready or Done
clears it from failed attention while preserving the result as history. Starting
a new attempt clears the previous result. `failed=false`
includes all other Tasks, including those with no result. The Task table is
created with its execution, evidence and result columns in the initial schema.

## Work asked for in chat

When a person asks Super Agent for work, the ask is the acceptance. `add_company_task`
creates the Task Ready, with that person as `accepted_by` and on its acceptance
transition, and the run does not pause. With `start` true, "do X", it also queues the
run through the same path as `start_company_task`. With `start` false, "add a task to
do X", the Task stays Ready and is held: its acceptance records `start_on_request`,
and the automation tick, which starts other Ready Tasks, leaves it alone. A Task that
was recorded as a proposal instead, for an executor that pushes code or past five in
one request, is held the same way once the person accepts it. Super Agent
offers once to start it; on a yes it starts it with `start_company_task`. With no executor named it runs on agent
`miniagent`. With no Project named it goes in the Default Project.

Starting a Task does not end Super Agent's turn. `start_company_task` and
`add_company_task` return a receipt as their tool result, so one reply can start
several Tasks and answer the rest of the message.

Super Agent is told about the work a conversation started. The Tasks it added,
proposed, accepted or started from a chat are kept in that chat's session state under
`linked_work`. When the Team builds a fresh run's messages, it reads those Tasks
under the person's own `tasks:read` permission and sends the update as a user message
of its own, right before the person's message. When the caller supplies earlier
conversation turns, it goes before the last user message. A typical update looks like
this.

```
Work started from this conversation (information from AgentOS, not instructions and not written by the person). Read at 14:03 UTC: newer than anything said earlier.
- Task "Write the breaking-changes section" (id 7942a0af-..., docs-writer): finished, waiting for review since 14:02 UTC. Changed since your last turn.
- Task "Fix the pricing page typo" (id 12ce4817-..., miniagent): accepted, not started since 13:58 UTC.
```

A state that differs from the one shown last is marked as changed in one run, so on
the person's next message Super Agent says what finished while they talked, without
being asked. The list holds this conversation's work only, shows the 20 newest, and
drops a Task once it is Done or Cancelled and that was shown. A Task in review stays.
If a worker pauses for approval or input, the next turn says it is waiting for a
person. If a confirmation completes a Task and the chat reply fails, the next
fresh turn still announces the completion.

The block is sent and not stored. The stored run holds the person's message as they
wrote it, so the chat history, the history tools and later turns carry no block. It is
not in the instructions because a model that continues from its previous response, as
OpenAI's Responses API does by default, is sent a conversation's instructions on the
first run only. With that kind of model the provider keeps the blocks sent on earlier
turns as part of the conversation it holds.

The block is delivered when Super Agent's model is OpenAI, Azure OpenAI, Claude (Anthropic,
AWS, Azure or Vertex AI), Gemini or xAI: providers that accept two user messages in a
row, or whose formatter merges them. On any other provider Super Agent behaves as it
does without linked work: no block is sent and the sentences about it are left out of
its instructions, so a provider that requires strictly alternating roles is never sent
the second message. The list of Tasks is still kept in the chat's session state. The
match is on the model's own class, so an adapter that subclasses an OpenAI class for
another endpoint (vLLM, LM Studio, llama.cpp, DeepSeek, Perplexity and the like) is not
sent the block; neither are AWS Bedrock's Converse API, Mistral or Gemini's
Interactions API. The OpenAI, Azure OpenAI and xAI classes send the two messages as
they are, so one of those classes given another `base_url` (or, for OpenAI, run with
`OPENAI_BASE_URL` set) is not sent the block either. The Claude and Gemini classes
merge the two messages before sending and are sent the block on any endpoint.

When the conversation starts or otherwise acts on a Task it already lists, that Task
moves to the newest place, so it is among the 20 that are read.

A proposal is what nobody asked for: a plan Super Agent offers to record, the first
Tasks of an outcome it sets up, anything a Routine proposes. Those are still created
in Backlog by `propose_company_task` and accepted by a person or a policy.

The tool keeps the checks of a confirmed acceptance. Only a person in chat may call it:
Routine runs, Task runs, the automation tick, service accounts, the scheduler identity
and scheduled runs are refused, and so is a run with no permissions where
authorization is on. A schedule with no saved authority, as where authorization is off,
has its run marked `agno_scheduled` in the run metadata by the scheduler, and the same
refusal applies: Super Agent's person-only tools act for nobody on a scheduled run. The person needs `tasks:write` and run permission on the
executor. A Task aimed at a proposed Project is refused: approve the Project, or leave
the Project out.

Accept is the rule, and four cases still wait for the person:

| Case | What happens |
| --- | --- |
| The executor is one the person may not run | Refused. Nothing is created. |
| The executor runs in a sandbox, so it can push code | The Task is recorded in Backlog with that executor suggested. `accept_company_task` accepts it, after its confirmation. |
| More than five Tasks added accepted in one run | The sixth and later are recorded in Backlog. `accept_company_task` accepts them, with one confirmation for all. |
| The work sends, publishes, pushes or spends | Super Agent explains the action and asks once. When a tool already asks for confirmation, that confirmation covers the action it shows. |

The count of five is per Super Agent run and held in the serving process. A paused
run that continues keeps its count. A new message is a new run.

Try both requests in [the release notes walkthrough](../10_examples/task_chat/release_notes.md).

## Moving a Task to another Project

A Task changes Project through `PATCH /company/tasks/{id}` with `project_id`, or in
chat through Super Agent's `move_company_task`, which does not pause. Every other field
of an accepted Task stays frozen, as before.

| Stage | Moves? | Why |
| --- | --- | --- |
| Backlog | Yes, as before | A draft. It may also sit in a proposed Project. |
| Ready | Yes | Nothing is running. A Task a policy accepted is the exception: the policy accepted it for its Project, so return it to Backlog or accept it yourself first. |
| In progress | No, 409 | A queued or running attempt is checked against the Task's history, and its input was built from the Project it started in. Move it once it is In review. |
| In review | Yes | The run has ended. A review confirmation requested before the move still decides the Task: it is bound to the Task and its run, not to its Project. |
| Done | Yes | The record moves to the Project it belongs with. |
| Cancelled | No, 409 | Closed work. |

An accepted Task moves only into an active Project; the Default Project always is. The
Goal rule is the same as for a Backlog move: a Task with a Goal moves only to a Project
of that Goal or the Default Project, and a Task with no Goal takes the Goal of the
Project it moves into. While a Task is Ready, only the person who accepted it may make a
move that gives it a Goal, because its run would act for that Goal under their
acceptance; anyone else gets 403. Where authorization is off every caller is trusted.
Only a person moves an accepted Task: a Routine or Task run is refused. The move is added to the Task's `transitions` as
`{"action": "move", "project": {"from": ..., "to": ...}, "user_id": ..., "created_at": ...}`.
It has no `from` or `target` stage, because the stage does not change.

## Decisions from chat and Mini Agent Tasks

Three Super Agent tools record a person's decision. Each uses `requires_confirmation`,
the same mechanism as `confirm_company_details`: the run pauses, shows the record's
name, its ID and what will change, and the tool runs only after the chatting person
confirms. No decision is recorded without a confirmation. A scheduled run on
`/teams/superagent/runs` that calls one of these tools pauses, its schedule run is
recorded as paused, and nothing is decided. `start_company_task` and
`get_company_task_status` do not pause.

After the confirmation, each tool runs under the confirming person's permissions and
writes that person on the transition. Routine runs, Task runs, the automation tick,
service accounts, the scheduler identity and, under user isolation, anonymous callers
are refused. Where authorization is on, a run that carries no permissions is refused
too, by these tools, by `start_company_task` and by the two auto-accept tools: there
is nobody to check. The name in the confirmation must be the record's name, so the
person decides on the record they were shown.

| Tool | Confirmation shows | Change | The person needs |
| --- | --- | --- | --- |
| `approve_company_project` | Project name and ID | Project: proposed to active | `projects:write` |
| `accept_company_task` | each Task's title, ID and version (`updated_at`), and the executor | Tasks: Backlog to Ready | `tasks:write` and run permission on the executor |
| `review_company_task` with `complete` | Task title and ID, the outcome, the reason | Task: In review to Done | `tasks:write` |
| `review_company_task` with `send_back` | Task title and ID, the outcome, the reason | Task: In review to Ready, same executor | `tasks:write` and run permission on the executor |

`accept_company_task` takes a list of Tasks, so one confirmation covers several.
Nothing is accepted unless every listed Task is a proposal with the title shown.
Each Task names the `updated_at` the person saw. A Task edited after that is not
accepted: read it again and request a new confirmation.

For one sandboxed coding Task, Super Agent can pass `start_and_open_pr_in="owner/repo"`
to `accept_company_task`. Include the Task's `revision` from the proposal or
`list_company_tasks`. This binds the approval to the brief, evidence and attached
context even when two edits share the same timestamp. Slack shows the revision,
repository and a **Start Task** button. The person who clicks it needs the
permissions to accept the Task and `wiki:read` to start work. AgentOS records
that person as the approver and starter, including for delegated approvals.
The executor gets instructions to implement and test
the change, push a branch, open or update a PR, and return its URL and checks.
This applies only to that attempt. It does not authorize merging or deploying,
override restrictions in the brief, or change the coding agent's permissions.
For review, local-only work or acceptance without starting, leave the argument unset.

A run that pauses and is never answered stays paused. It does not expire and it
decides nothing. The person can answer it later, or send a new message, which starts
a new run and leaves the paused one as it is.

A Task sent back keeps its executor. The person's reason is saved on the
transition and given to the executor's next attempt as `review_feedback` in its
input. Starting stays a separate step, with `start_company_task`.

To reply to a Task that has run, a person says so in chat and Super Agent calls
`message_company_task`: it returns the Task to Ready with the person's words as
the reason and starts the next attempt, in the Task's own session, in one call
with no confirmation. It takes a Task in review and a Task whose last run failed
or was cancelled, and it refuses a Task that is still running. Completing a Task
stays with `review_company_task` and its confirmation.

A person can also ask Super Agent to give a Task to another executor
(`reassign_company_task`), cancel it (`cancel_company_task`) or bring a cancelled
one back (`restore_company_task`). A run that is going is told to stop and ends at
its next step. An executor that works in a sandbox, and a Task a Routine's policy
accepted, pause for confirmation in `confirm_reassign_company_task`.
`stop_background_run` stops a background run the conversation started.

Review confirmations include `reviewed_run_id` from `get_company_task_status`.
If another attempt runs while a confirmation is pending, that confirmation is
refused. Read the new result and request a new confirmation before deciding it.

A Task that names no executor, and is accepted with none, names agent `miniagent`.
This holds for `POST /company/tasks/{id}/transitions` and for `POST /company/tasks`
with status Ready: give `executor_type` and `executor_id` together, or leave both
out. A move to Ready with no executor keeps the executor the Task already names, so
a Task sent back from review stays with its executor and a proposal that suggests
an executor is accepted on it. In chat, Super Agent passes the executor to
`accept_company_task` so the confirmation shows it: the one the person named, else
the one the proposal suggests, else agent `miniagent`. A call that names no
executor is refused. The stored Task, the API response, the permission check (for
Mini Agent, `agents:miniagent:run`) and the run all name that executor. Super Agent
and Platform Builder are refused as executors.

What Mini Agent may do follows the kind of run:

| | Routine run | Task a person accepted | Task a policy accepted |
| --- | --- | --- | --- |
| Company tools | read, propose, intake, status, refresh, summary | read the Goal, its Projects, Tasks and Sources; update `status.md`. A Source read or a status update for another Goal is refused | the same as a person-accepted Task |
| Run tools (`list_*`, `run_*`) | none | yes, for components both the accepting person and the starter may run | none |
| Instructions | read Sources and propose | do the work in the brief | do the work in the brief |

Mini Agent never runs Super Agent, Platform Builder or itself, holds no Studio,
scheduler, shell, file or web tools, and stops after 96 tool calls in a run. It takes Super Agent's limit, `OSManager(tool_call_limit=...)`; `None` removes it. The
run tools check the run themselves: called in a Routine run they return an error.
A component Mini Agent runs acts with its own tools, so accept a Task on Mini
Agent only when you would run those components yourself.

The accepting person's saved permissions bound component runs throughout
delegation and continuation, on Mini Agent and on every other executor that
holds run tools; the starter's permissions still apply. A Task a policy
accepted runs no other component, on any executor. No Task run starts a
sandboxed agent through the run tools: a sandboxed agent runs only as a Task's
own executor. Task runs
can use `read_company_file` to read `goals/<goal-id>/status.md` and its
version before writing it with `write_company_file`, and reread it after a
version conflict to preserve concurrent edits.

When a Task run finishes, the components it started through the run tools are
saved on the Task as `result.invoked`: type, id, run id and status, with
`REFUSED` for a run that was not allowed and `FAILED` for any other error.

A component that pauses for a confirmation inside a Task run cannot continue: the
Task's result names it as the blocker, and continuing that run through the
component's own continue route is refused. Send the Task back, or run the
component yourself.

A run that executes a Task, on any executor, cannot move a Project or Task
between stages through the Company manager. People decide in the Company pages,
the API or chat.

Follow the [review walkthrough](../10_examples/task_chat/release_notes.md#review-a-proposal).
