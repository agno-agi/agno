# Findings reference

## Report and acknowledge Findings

Super Agent and agents with `CompanyTools` can report a Finding directly.
For a company-wide observation, omit `goal_id`. You can report before any
Goals or Sources exist. Explain the basis of the observation in the Finding.
If you cite Sources, use complete documents read with `read_goal_source` in
the current run. To report on a Goal, pass its `goal_id` and cite at least
one document from its Sources. Source pages stay in the conversation even
when tool results are offloaded. Each read counts toward the tool call limit.
If a page returns `next_content_offset`, continue reading from that offset
before citing the document.

Each key identifies one discovery within a Goal or within company-wide
history. Direct reports record the agent or team and run ID. A Routine
always uses its configured Goal and records its Routine and schedule run IDs.
The three-Finding limit covers a whole run, including reports across scopes.
Members and steps in one Routine share that limit.

Outside a Routine, `list_goal_findings()` and an unfiltered `GET /company/findings` return
only Findings without a Goal. Pass a Goal ID or use
`GET /company/goals/{goal_id}/findings` for one Goal. Shared Attention shows
both. At the database level, `get_findings()` lists both and
`get_findings(company_only=True)` filters to company-wide observations.

To see one Routine's work across all its runs, use its ID from `GET /company/routines`.

- `GET /company/tasks?routine_id={id}` lists Tasks the Routine proposed.
- `GET /company/findings?routine_id={id}` lists Findings the Routine reported.
- `GET /company/goals/{goal_id}/findings?routine_id={id}` restricts those Findings to one Goal.

The filter applies before pagination and combines with `status` for Tasks or
`acknowledged` for Findings. Repeated reports of the same record appear once.
Try both filters with [a bounded release review](../06_routines/#accept-one-task-from-a-release-review).

With `findings:read` and `findings:write`, an agent or Routine can call
`acknowledge_goal_findings(goal_id="pilots", finding_id="...")` for one Finding
or `acknowledge_goal_findings(goal_id="pilots", all_findings=True)` for all.
Routines need the `report-finding` skill and can only acknowledge Findings on their
own Goal. Ask for this explicitly in the Routine instructions.
Acknowledgement clears shared Attention for everyone
and preserves the first acknowledgement, delivery receipts and Goal history.
The corresponding requests are `POST /company/findings/{id}/acknowledge` and
`POST /company/goals/{goal_id}/findings/acknowledge`.
To acknowledge only company-wide Findings, use
`acknowledge_goal_findings(all_findings=True)` outside a Routine or
`POST /company/findings/acknowledge`.

## Share Findings in Slack

With proactive checks enabled, Super Agent can share a pending Finding on
an active Goal. Company-wide Findings without a Goal stay in shared Attention
until acknowledged. Confirmed Slack delivery clears shared Attention for
the posted Finding and keeps it in Goal history without acknowledging it.
Tag the bot in the thread to ask a question or explicitly ask it to acknowledge
that Finding.

The default scheduler role includes `findings:read` and `findings:write`.
On an existing deployment, the scheduler needs `findings:read` to share
Findings. A scheduled job that acknowledges them needs both permissions.

## Enable Findings on an existing deployment

AgentOS preserves saved role permissions on upgrade. Before enabling `report-finding`,
check the role of the user or service account that runs the Routine. It needs
`findings:read`, `findings:write` and `sources:read` alongside its existing Goal access.
The Routine and setup APIs return 403 with the missing permission before saving.
When an administrator selects a service account, AgentOS checks that account.
When the administrator clears the selection, it checks the Routine owner.
Permissions are checked again when the Routine runs.
Readers need `findings:read` to see Findings and their evidence. Grant
`findings:write` to anyone who should also report or acknowledge Findings.
Reporting with citations requires `sources:read`.

As an administrator, inspect `GET /authz/roles/{slug}` first. To add missing
permissions, use `PATCH /authz/roles/{slug}/scopes` with the appropriate role name
and body. An upsert replaces an explicit denial for the same scope, so leave out
any permissions you intend to deny.

| Role | Example request body |
| --- | --- |
| Routine worker or person who can acknowledge Findings | `{"upsert":["findings:read","findings:write"]}` |
| Reader | `{"upsert":["findings:read"]}` |

Super Agent checks the caller’s permissions before creating a Routine with
`report-finding`. Without Findings access, it defaults to scanning Sources
and proposing Tasks. Existing Routines keep their configured skills.

Use `skills=["scan-sources", "report-finding"]` for discoveries only. Include
`"propose-task"` if the Routine should also propose work. Adding `report-finding`
to a template keeps the template’s tools. A Finding can cite several Slack
threads. Each Slack Task proposal must cite one thread so repeat scans can
recognize the same work. If a Routine groups threads by mistake, it can recover
by proposing a Task for each thread separately in the same run.

When a Routine reports a Finding, the run output includes its ID, key and
whether it was newly created under `output.findings`. This also works without
`scan-sources`.
