---
name: propose-task
description: Propose a Backlog Task from verified Source evidence when the Routine calls for one.
---

Use the Routine's instructions to decide whether a Task is warranted. Check existing
Tasks, including completed ones, for the same underlying work. A new or changed
document alone is insufficient.

Read the supporting documents with read_goal_source. Reuse evidence already read in
this run. A failed read supplies no evidence for a proposal.

Call intake_goal_source with one source_id, a concise title and brief,
evidence_links, evidence_hashes and a stable proposal_key. Map each evidence link to
the content_hash observed when it was read. All evidence_links and evidence_hashes must
belong to that Source. Include corroborating links from other Sources in the brief.
For Slack, cite one thread per Task. Use the source_id returned by a corrected read.

Use the proposal key specified by the Routine. Otherwise choose a Source-local key for
the underlying work and reuse it across scans, edits and title changes. If the tool
reports changed evidence, reread it and reconsider the proposal. If it matches an
existing Task, reuse the returned Task link and key.

Set project_id when the work belongs to an existing Project. Omit it to use the Default
Project. Include enough evidence in the brief for someone to act and link to the supporting
documents. Specify an executor only when the Routine names one.

Leave acceptance to the configured approval policy. Report which Tasks were newly
proposed and which matched existing work.
