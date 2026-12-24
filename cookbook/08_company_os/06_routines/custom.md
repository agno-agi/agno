# Custom Routines and discovered websites

[Company OS](../) · [Examples in this section](./)

Website Sources use public HTTP(S) addresses on standard ports. Each read checks
all DNS answers and pins the connection to an allowed public address; redirects
must stay on the configured origin. Private, loopback, link-local and reserved
local hosts are refused. Downloads use a 4 MiB byte limit and a 30-second deadline
covering resolution, redirects and streaming. Compressed responses are refused
to keep the byte bound meaningful. These restrictions apply to human-added and
agent-added website Sources; local files remain human-configured Sources.

Team executors record the team's injected id in `config.metadata.agent_id`.
Routine authority is bound to its Goal even with isolation disabled. Ordinary
schedule mutation routes refuse Company-managed rows; use `/company/routines`.
The scheduler also checks the Goal before dispatching a Routine left enabled on an archived Goal by an older deployment.

Repeated Routine Project proposals reuse an identity derived from Goal,
Routine and proposal name, preserving human edits and archives. Intake's Task
dedupe survives completion and archive; a returned row with `deleted_at` set is
an archived existing proposal, not newly created work.

When YAML declares the Goals, you can still pass `goals=GoalsConfig(model=model)`
to select a model in Python. AgentOS raises an error if you supply declarations
in both places.

Summary serializes delivery per Goal with a versioned lease. A live overlapping
delivery is refused; retry after it finishes. A lost worker's lease expires after
ten minutes. Transport is bounded to one minute. Delivery remains at least once
across a crash after sending but before recording its receipt; interfaces do not
provide a common transactional delivery guarantee.

[Review a release](../06_routines/) with the
`scan-sources` and `propose-task` skills. The reviewer reads local release
notes and proposes an installation guide update for a human to review.

A Routine can supply instructions, skills, a template, or a combination. Agno copies
the selected skills into the scheduled message in list order, followed by the
Routine's instructions. `scan-sources` enables the same per-Source coverage report
as `template="intake"`. A successful skill-based scan keeps the executor's answer
in `output.content`, with coverage and proposals in `output.sources` and `output.tasks`.
Use `propose-task` alone for work based on known documents.
The existing `template=` supplies default instructions when explicit instructions
are omitted. Name, instructions, executor type/id, cron expression and timezone can
be edited with PATCH. Executor edits reuse scheduler authorization and target
checks. If a policy is present, executor edits also recheck the human's permission
to run the policy executor and re-stamp the grant. Editing instructions preserves
the policy fingerprint and its spent acceptance budget. Each run uses the saved
message. Editing instructions on a Routine with `skills` reapplies those skills
to the new text. On skills Routines, `payload.metadata.instructions` holds the
authored text and is empty when the skills supply all instructions.
A Routine with `template: null` never completes Projects automatically, even
when its policy sets `complete_projects: true`.
A custom Routine does maintenance only when it calls the Refresh tool, and
Summary bookkeeping only when it calls the Summary tool.

Super Agent and executors can call `add_goal_source(goal_id, reference, config=None)`
when granted `sources:write` and permitted to write the Goal. Repository and
path Sources remain human-added. Source storage has a single existing JSON
field, `config`: server-stamped `config.metadata.agent_id` or
`config.metadata.team_id`, plus `config.metadata.run_id`, identify the first discovery.
The tool adds website Sources only; there is no `type` argument. These fields are not
reader options or model-supplied identities. Matching additions reuse the same
Source; conflicting settings or archived references are refused with the existing
Source id. Policies may name these website Sources in `source_ids`;
`has_source_evidence` reads and verifies them like human-added Sources.
A human can inspect provenance in GET `/company/sources` and archive
through DELETE `/company/sources/{id}`. AgentOS applies its isolation setting to
custom Company toolkits. Non-admin scoped tokens missing a subject are rejected
under isolation on Company reads as well as writes; the existing administrator
exemption is unchanged.

Summary's unresolved failures match attention: only Tasks `in_review`, or still `in_progress`,
with an ERROR or CANCELLED execution result appear under Failed Tasks. Moving
work on or archiving it removes that unresolved failure without deleting its
execution history.
