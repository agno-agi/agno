# Routine controls and on-demand work

[Company OS](../) · [Examples in this section](./)

`GET /company/routines/{id}` returns the same Routine shape as the list.
Create, read, update, pause, and resume responses include `schedule_type`
(`scheduled` or `on_demand`) and `last_run`. The latter is null before the first
run, then contains `status`, `triggered_at`, `completed_at`, `run_id`,
`session_id`, `error` and the execution principal (`user_id`). List pages fetch the latest runs together in one
query. Run history remains at `GET /company/routines/{id}/runs`.

Omit `cron` (or use null) to create an on-demand Routine in code, YAML,
setup, or `POST /company/routines`. It stays enabled with `next_run_at: null`
and is never claimed by the poller. `PATCH /company/routines/{id}` with a cron
makes it scheduled; `{"cron": null}` removes the schedule and keeps history.
On-demand Routines cannot be paused, and resume returns 409 while one is enabled;
a disabled on-demand Routine resumes.

`POST /company/routines/{id}/archive` archives a Routine: it is paused, records
`deleted_at`, keeps its run history, leaves the Goal's Routine list, and is hidden
from reads, lists and attention counts unless `include_deleted=true`.
`POST /company/routines/{id}/restore` relinks it under an active Goal; a
scheduled Routine comes back paused, an on-demand one comes back enabled.
`DELETE /company/routines/{id}`
removes the Routine, active or archived, with its run history and its Goal
link. Archive and delete return 409 while a run is executing; cancel it first.
Archive and restore need `routines:delete` and `schedules:delete`; delete needs
`agent_os:admin`, set in the scope mapping. A Routine declared in code is created again on the next
startup unless its declaration is removed.

On-demand execution is a scheduler rule for all schedules. The generic schedule
API accepts an empty or omitted cron on creation and an empty cron on update;
omitting it from a PATCH preserves the current cron. Schedule responses expose
an empty stored cron as null. These schedules run only through trigger, with
`next_run_at` remaining null across polling, restart, and pause/resume.

With the scheduler enabled, `POST /company/routines/{id}/trigger` starts one
execution and returns its schedule-run record when it finishes. It uses the
same owner and executor permission checks as the other Routine controls;
paused Routines return 409. Automation and non-Company schedule IDs return 404.
A concurrent GET exposes the live `last_run.run_id` and `session_id` while
execution is running. `POST /company/routines/{id}/cancel` stops that run through
the executor's cancel route, with the same Routine scopes as pause and resume plus
the caller's run permission on the executor. It returns 409 when no run is running.
The schedule run then records `cancelled` with the error `Run was cancelled`; a
cancelled run is not retried and does not count as a failed Routine.
