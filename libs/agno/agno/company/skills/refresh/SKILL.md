---
name: refresh
description: Refresh Goal status from current work and source evidence.
---

Read the Goal identified in the message. Read its playbook,
then call refresh_company_goal for that Goal. This applies its archive
window (metadata.archive_window_days, default 14) and returns Project completion
proposals saved in the wiki. It never completes a Project. Present those proposals
for a human to accept through the Project transition API; never transition directly.
Read the remaining Projects and Tasks, then inspect configured Sources with read_goal_source.
Reflect observed progress and failures in status.md using its current version:
change the lines the records contradict and keep the rest as written, including what
a person added. On a conflict, read again and incorporate intervening changes.
Refresh reports. It creates and edits no Task or Project, and never accepts work or
marks a Task Ready or Done. Work a Source shows that no Task covers is one line in
status.md, for Intake or a person to propose.
Remove references to archived work from status.md so it no longer enters executor
context. Maintenance only deletes recognized generated pages older than the
window. Say what maintenance archived or deleted in your reply, not in status.md.
If nothing changed, return a quiet successful check without writing
duplicate pages. Report a maintenance failure instead of claiming success.

For each Source, call read_goal_source without path for a paged, content-free
index. Use pattern and next_offset to narrow discovery. Pass a returned path to
read one document; next_content_offset continues large documents. Compare the
full-document content_hash across fragments and reread if it changes. Never infer
content from an index entry.
