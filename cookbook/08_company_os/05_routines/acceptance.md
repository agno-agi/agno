# Automatic acceptance and its limits

[Company OS](../) · [Examples in this section](./)

```python
Routine(name="maintenance", instructions=MAINTENANCE, auto_accept=True)

# With a named worker
Routine(..., auto_accept=AutoAccept(default_executor="codex-engineer"))

# With a named worker, and a list of the executors a proposal may suggest
Routine(..., auto_accept=AutoAccept(default_executor="codex-engineer", executors=["writer"]))
```

**Findings-only Routines default to off.** They cannot propose Tasks, so they
need no personal grant. Any member with permission to run the Routine can
trigger it. Existing Routines keep their saved setting.

**Routines that propose work default to on.** A Routine gets `AutoAccept()` when a
person omits `auto_accept` in `POST /company/routines`,
`POST /company/setup`, or Super Agent's `create_goal_routine` and `create_company_goal`.
The policy is authorized as that person and stored with their grant, exactly as when
they turn it on afterwards, so the Routine's accepted work runs under their permissions
and only they or an admin can trigger it manually. Where the deployment has neither
authorization nor user isolation, requests carry no identity and anyone may trigger it. Send `"auto_accept": false`, or ask
Super Agent to create it with auto-accept off (`leave_auto_accept_off`), to leave it
off. The create response carries `auto_accept_note`, and the chat tools' results carry
`auto_accept` (`routines_auto_accept` for a Goal's Routines), saying whether it is on,
its limits and how to change it. The synchronous chat tools create the Routine with
auto-accept off and say so: the policy is authorized through the Routine API, which
needs an asynchronous run. A caller who may not authorize the
policy (a service account, or a person without `tasks:write`, `projects:write`,
`wiki:read` or run permission on Mini Agent) still creates the Routine, with
auto-accept off and the reason in the note. A Routine declared in code or YAML is not
changed by this: it keeps what its declaration says, and stored Routines keep their
setting.

`auto_accept=True` means: a Project this Routine proposed is approved, its Tasks
are accepted and run, and finished work waits In review for a person. Nothing
completes a Task but a person. Every step runs in the automation tick; no run
approves or accepts anything.

`auto_accept` takes `True`, `False` or an `AutoAccept`. `True` is `AutoAccept()`.
Every field has a default:

| Field | Default | Meaning |
| --- | --- | --- |
| `default_executor` | `miniagent` | ID of the agent, team or workflow that runs a Task whose proposal suggests no executor. |
| `executors` | none | IDs of the executors a proposal may suggest. Left out, any registered executor is accepted. Set, a proposal that names another waits for a person. Mini Agent and `default_executor` are always allowed and need not be listed. |
| `approve_projects` | `true` | Approve a Project this Routine proposed, when one of its Tasks is accepted. With `false`, a person approves each Project and the policy accepts and runs its Tasks. |
| `max_open` | `5` | At most this many of the Routine's Tasks are Ready, In progress or In review at once. Applies when `limits` is not set. |
| `limits` | none | Optional lifetime count and expiry, as before. A policy without it has no expiry: you turn it off. |
| `source_ids`, `work_scope`, `required_checks`, `complete_projects` | as before | Unchanged. |

- **The bound.** The review queue is the brake. When five of the Routine's Tasks
  are open, the next proposal waits in Backlog until a person completes or
  cancels one. A Task whose run failed waits In review, so it still counts
  until a person completes it, returns it to Backlog or cancels it. Retrying it does not free
  its place: the Task is In progress again.
  `get_company_goal` and a Backlog or unfiltered listing from `list_company_tasks` return
  `auto_accept_at_limit` for a Routine that is waiting this way.
- **Projects.** A Routine's Project takes its ID from the Goal, the Routine
  and the name. Only such a Project is approved, and only at the moment one of
  its Tasks is accepted. A Project a person or another Routine proposed, or one
  renamed since, waits for a person.
- **Executors.** A Task runs on the executor its proposal suggests, or on
  `default_executor` when it suggests none. The Task's acceptance records which:
  `executor_chosen_by` is `proposal` or `default`. With no `executors` list, any
  registered component a proposal names can be chosen, so a Source that a
  Routine reads can influence where its Tasks run; set `executors` to limit
  that. Every executor a policy names must be registered and pass the executor
  checks, and the person who sets the policy must be allowed to run each one.
  Super Agent and Platform Builder are refused.
- **IDs only.** A policy names executors by ID, and the kind (agent, team or
  workflow) is read from the registry. Studio components cannot share an ID
  across kinds. Components defined in code can; a policy that names such an ID
  is refused, never guessed. Give each component its own ID.
- **A Task on Mini Agent** that a policy accepted holds no run tools, and on an
  executor with its own run tools those tools refuse. Work that needs a real
  worker names it as the executor, in the policy or on the proposal.
- **A policy saved with `executor_type` and `executor_id`** keeps working. It
  allows that one executor and uses it by default, approves no Project, and keeps
  its version and its acceptance count. The API still reads those two fields, and
  a policy sent in that shape means the same: `default_executor`, a list of that
  one ID, and `approve_projects` false unless the request says otherwise. A
  stored policy read from the API and sent back unchanged is not rewritten.
- **Where it is set.** In a Routine declaration in code or YAML, through
  `POST` or `PATCH /company/routines` (`"auto_accept": true` or an object), from
  the UI, or from chat. A declaration applies when the Routine is first
  created. After that the stored Routine is the record: removing `auto_accept`
  from the code does not turn it off on a Routine that already exists, and
  adding it does not turn it on.

**What a declared policy runs as.** A policy a person sets through the API, the
UI or chat runs under that person's saved permissions, as before. A policy
declared in code has no person behind it, so the two kinds of deployment differ:

| | Authorization off | Authorization on |
| --- | --- | --- |
| What you write | `Routine(..., auto_accept=True)` | The same |
| At startup | The Routine runs on its schedule and its policy acts | The Routine and its policy wait. Code cannot give a Routine a person's grant, so its runs are refused and the tick accepts nothing |
| What a person does | Nothing | One action, once: turn auto-accept on for the Routine. In chat that is "turn on auto-accept for the feedback-intake Routine" and one confirmation. Through the API it is `PATCH /company/routines/{id}` with `auto_accept` |
| After that | | The Routine runs on its schedule and its declared policy acts, both under that person's saved permissions |
| While it waits | | `get_company_goal` and a Backlog or unfiltered listing from `list_company_tasks` return `auto_accept_waiting_for_a_person` with the Routine, so Super Agent says it is waiting when asked for the Goal's status or for what needs a decision |
| Who each decision is recorded as | The Routine and the policy version, with `declared` | The Routine, the policy version and that person |

- **Turning it on from chat keeps the Routine's policy.** A Routine that has a
  policy keeps it: one its code declares, or one a person set. Naming an
  executor in the request changes its `default_executor` only, and a policy that
  did not change keeps its version. The defaults are for a Routine with no
  policy. Through the API, `"auto_accept": true` writes the default policy, so
  send the fields to keep them.
- **With authorization off**, every caller is a trusted operator. The tick
  checks that the Routine is enabled and its policy unchanged, that the proposal
  is this Routine's own and in its Goal, that the executor is registered and
  passes the executor checks, the bound, and the policy's server checks. The
  Task run has no person's permissions to check against. It still cannot change
  schedules, approve, accept, review or complete work, turn auto-accept on,
  create Goals or Routines, or edit company details. A Task run on any
  executor is bound to its Task's Goal for Company writes. On Mini Agent it
  holds the Company read tools and can update the status page of its own
  Goal. With a named executor, that executor's other tools are its own.
- **The declared marker** is written only when the deployment's own declaration
  first creates the Routine, in the same write as the Routine. A Routine that
  already exists under the name keeps its grant. The Routine API and the chat
  tools write the person's grant instead, so a person who changes a declared
  Routine's instructions, executor or policy makes it theirs. The generic schedule routes
  refuse a Company Routine and drop the key from any other schedule, the
  ScheduleManager drops it from every write, and Platform Builder's schedule
  tools take no payload.

**From chat.** `turn_on_routine_auto_accept` pauses and shows the Routine's name,
its Goal's name and the default executor when the person named one; it
refuses when a name is not the stored one. For a Routine that already has a
policy a person set, the confirmation also shows that policy on one line in
`kept_policy`. A call without it changes nothing and replies with the line, so
Super Agent asks again with the policy shown. `turn_off_routine_auto_accept` does
not pause. Both go through the Routine API's PATCH handler as the chatting
person, so they need what PATCH needs: `routines:write`, `schedules:write`,
`tasks:write`, `wiki:read`, `projects:write` and run permission on the Routine's
executor and on each executor the policy names.

**The Routine API response.** A policy is returned with every field and the
value in force, including for a policy stored in the earlier shape. For one
release it also carries `executor_type` and `executor_id`,
set from `default_executor` and marked deprecated in the schema, so a client
that reads them keeps working.

**On the record.** Each automatic approval and acceptance carries `auto_accept`
with the Routine ID and the policy version, `declared` for a declared policy,
and on an acceptance whether the executor came from the proposal or the default.
`get_company_goal` returns the latest 20 as `automatic_decisions`, read from
the Goal's 100 most recently changed Projects and Tasks. It reads them only
for a Goal that has a Routine with a policy.

```bash
.venvs/demo/bin/python cookbook/08_company_os/09_examples/automatic_feedback/automatic_feedback.py
```

## Bounded Project completion

`auto_accept.complete_projects` defaults to `false`, preserving existing Task-only
policy fingerprints and budgets. Set it to `true` on a
Refresh Routine to allow the automation tick to accept its persisted completion
proposals. The human author must also hold `projects:write`. Refresh itself only
proposes completion and archives eligible terminal work; it never accepts Tasks
or transitions a Project to Done.

Completion uses the same executor/run permission, Source and Goal/Project
scope, required checks, expiry and count as Task acceptance. The proposed
Project must still be active, its Tasks (including archived Tasks) must all be
terminal, and its stored Refresh proposal must still match those facts. Checks
receive the Project as the work record, with `project_id` set to its ID and
`evidence` collected from its Tasks. The policy supplies the executor fields and
its executor still requires registry validation and the human's run permission.
`has_source_evidence` re-reads that evidence;
a Project without evidence fails Source bounds and that check. `project_active`
and `executor_registered` work without application registration.

Each distinct Project completion spends one slot in the same per-policy budget
as distinct Task acceptances. Archived records still count. The completion
permission is part of the policy fingerprint; changing it creates a new policy
version. Project completion creates no executor run. Existing Task completion
still requires human review.
