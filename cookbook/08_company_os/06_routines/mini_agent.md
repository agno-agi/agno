# Weekly Mini Agent review

[Company OS](../) · [Examples in this section](./)

[The weekly review](../06_routines/weekly_review.py) declares a Company Routine with no executor, so
it runs on Mini Agent. Naming `executor_type="agent"`, `executor_id="miniagent"` does
the same. It reads Sources and existing work, proposes only evidence-backed
Backlog Tasks, and updates status without accepting work. Mini Agent is a
restricted agent for unattended work. In a Routine run it holds Company tools
and the Routine skills only, no Platform Builder, no run or platform tools, and
proposal-only authority. In a Task run it does the accepted work; see
[chat decisions](../04_tasks/execution.md#decisions-from-chat-and-mini-agent-tasks). It works with or without `manager=OSManager(...)`. Its
model is `GoalsConfig(model=...)`, else Super Agent's model when `manager=OSManager(model=...)` is set,
else the first registry model. The stored schedule, the
Routine API and the run and session records all name it: endpoint
`/agents/miniagent/runs`, `target_type` `agent`, `target_id` `miniagent`.
Mini Agent is hidden from `GET /agents`, `GET /config`, MCP and A2A, and a
person cannot chat with it: it refuses every run that is not a Company Routine
or a Company Task. Super Agent refuses a run with Routine authority,
and a Routine that names Super Agent or any other framework ID is refused.

Use the [weekly review instructions](../06_routines/#review-a-goal-on-a-schedule)
to start the local server, inspect the paused Routine and enable Monday
reviews at 09:00 Europe/London. The saved schedule survives restarts.
The lesson also shows how to use a different source or serve Super Agent.
Scheduled model calls require credentials and may incur charges.

The example uses SQLite and no authentication for local development. For an
authorized deployment, use PostgreSQL. [Declare a service account](../02_goals/reference.md#running-a-routine-under-sign-in) or
configure a caller-owned Routine through the authenticated Routine API, setup API
or human Company chat to save the caller's grant.
A code/YAML declaration's `user_id` is attribution, not a grant. An authorized
execution-changing PATCH (for example, updating `instructions`) can authorize an
existing declared Routine. A timing-only edit does not replace its authority.
For direct Python bootstrap or `CompanyManager.create_routine`, pass the owning
`AgentOS` as `agent_os=agent_os` when the Routine runs on Mini Agent.

The caller needs Routine/schedule configuration permissions and the target's
agent/team run permission; scheduled result polling also needs the target's read
permission. For a Routine on Mini Agent these are `agents:miniagent:run` and
`agents:miniagent:read`. A grant on Super Agent is not a grant on Mini Agent. Grant only the Company tools the review uses: Sources and existing
work reads, proposal writes and wiki reads/writes. Delegation
retains those grants and Routine restrictions. Company-wide collaborative reads
keep their existing visibility; Source contents and mutations retain Goal
checks, and private sessions retain the deployment's ownership isolation.

A caller with `routines:write`, `schedules:write` and the executor's run
permission can trigger, pause or resume a Routine, including one created by another
user or seeded without an owner. Changing the work of a service-account Routine
also requires an administrator. For a Routine without a service account, manual runs use the caller's
authority and record that caller in the run's `user_id`. The scheduler follows
the run with that authority, so the caller also needs the executor's read
permission for the run to be recorded as successful. The saved Routine creator
and authorization remain unchanged for scheduled runs; only edits to the
executor, instructions or acceptance policy save the editor's authorization. A
Routine with automatic acceptance accepts proposals with the saved grant of the
user who authorized it, so only that user or an admin can trigger it manually. A
policy declared in code has no author: where authorization is off, whoever may
run the Routine can trigger it.
