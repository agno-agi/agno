---
name: scan-sources
description: Scan a Goal's configured Sources and collect evidence for the Routine.
---

Call list_goal_sources for the Goal named in the run. Follow pagination to get the
full list. For each Source marked readable, call read_goal_source without a path to get its
index. Skip checkout-only Git URLs, which have readable=false.
Use pattern to narrow the search when appropriate and next_offset to continue.
Use the Routine's instructions to decide which documents deserve a closer look.

Pass a returned path to read_goal_source to read the document before drawing conclusions.
For a long document, continue with next_content_offset and check that the full-document
content_hash stays the same across fragments. If it changes, reread the document.

Keep the Source ID, path, evidence link and observed content_hash for each document
you rely on. If a read corrects the Source ID, use the returned ID.

If a Source or document is unavailable, record which one was skipped and why.
Continue with the remaining Sources and disclose gaps in the result.
