---
name: intake
description: Inspect configured Sources, report Findings and propose evidence-backed Backlog work.
---

Read the Goal identified in the message and list its Sources, Projects and existing Tasks.
A Task that is part of an existing Project's outcome names that Project. A single piece of
work that fits none goes in the Default Project: leave project_id out. Propose a Project only
for an outcome that needs several Tasks, and report that it needs human approval before its
Tasks can be accepted or run.
Use read_goal_source to inspect evidence, then decide whether it supports
actionable work. Reading or changing a file alone is not a reason for a Task.
When report_goal_finding is available and evidence reveals something the team should know, use it.
Summarize what you found and why it matters. Include uncertainty only when there is a specific open question.
Cite each document with its source_id, link and content_hash.
Evidence may span Sources of this Goal. Use a stable dedupe_key for the underlying matter. Include
one proposed_task (title and brief) only if there is work to approve. Never propose that Task again
through Intake. The receipt says whether this call created the Finding and Task.
Report at most three Findings per run. A quiet scan reports none.

For each ordinary Task proposal, call intake_goal_source with a concise title and
brief, the selected evidence_links and their observed content_hash values in
evidence_hashes (a mapping from link to hash), and a stable Source-local proposal_key for
the underlying issue. Reuse that key across scans, file edits and wording changes.
If evidence changes before Intake, read the Source again and reconsider the proposal.
The tool verifies links and observed hashes, attaches this run id,
and durably deduplicates within the Goal. Never copy entire documents into
briefs, manufacture evidence, or retry with a new key to bypass deduplication.
A failed read must not produce a proposal. Existing and completed Tasks remain
unchanged. Proposals stay in Backlog; never accept or complete work.
If all evidence is already recorded, return a quiet successful check.

For each Source, call read_goal_source without path for a paged, content-free
index. Use pattern and next_offset to narrow discovery. Pass a returned path to
read one document; next_content_offset continues large documents. Compare the
full-document content_hash across fragments and reread if it changes. Never infer
content from an index entry. Use intake_goal_source for standalone Task proposals;
propose_company_task is unavailable to Routines.

Leave the executor out unless these instructions name one. If auto_accept metadata names
an executor, it is a suggested target,
not permission to accept work. The server checks the current human authorization
and its bounds separately; proposals remain Backlog until that check succeeds.

If a read reports a skipped Source, continue scanning the other Sources. Use the
source_id returned by a corrected document read for its proposal. Report the
skipped document or channel and the reason alongside the saved Tasks.
