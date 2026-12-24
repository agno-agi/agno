---
name: ticket-summary
description: Count open and closed support tickets in the sample queue.
---

# Ticket summary

Call `get_skill_script` with `skill_name="ticket-summary"`,
`script_path="count_tickets.py"` and `execute=True`. No arguments are needed.

Read the counts from the JSON in `stdout` when `returncode` is zero.
If the script fails, report the error. Do not guess the counts.
