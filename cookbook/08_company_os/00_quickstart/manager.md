# Manager method arguments

[Company OS](../) · [Examples in this section](./)

The long `CompanyManager` and `AsyncCompanyManager` mutation methods require
keyword arguments: `create`, `create_project`, `create_task`, `transition_project`,
`transition_task`, `write_wiki`, `log_decision`, `create_source`, `add_source`,
`intake`, and `summarize`. Name the fields explicitly, for example
`manager.create_project(goal_id=goal["id"], name="Release")`. The sync and
async signatures match; short lookup and update methods retain their existing
calling convention.


Routine `last_run` uses creation-ordered scheduler history identifiers to resolve
executions started within the same second. History IDs are opaque strings; they
are distinct from the executor `run_id` used to cancel a live run. Existing history
is retained, although the order of old UUID-only records with identical timestamps
cannot be reconstructed. Pause and resume return the same Routine resource shape
as a single read, including `last_run`.

Python `ScheduleManager.update(enabled=True)` and `aupdate(enabled=True)` re-arm
recurring schedules using their current cron and timezone. On-demand schedules
remain enabled with a null deadline. Clearing a cron during execution also keeps
the deadline null after release on SQL and MongoDB storage.

See [the sandboxed task walkthrough](../03_tasks/#inspect-a-repository-in-docker) for the queue, checkout and runtime requirements.

See [Attention](../07_attention/) for proposals, personal and shared views, and requests for input.
