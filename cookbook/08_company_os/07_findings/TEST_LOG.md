# Findings checks

## 24 December 2026

### agent_findings.py

**Status** PASS offline

**Description** Ran the script twice with a scripted model and real Company tools.

**Result** Sam acknowledged only the Goal Finding. A regression test also
checks distinct scopes with an identical key and verifies author and run IDs.

### pilot_review.py

**Status** PASS offline

**Description** Started a loopback server with temporary SQLite and a scripted
Mini Agent. Triggered the Routine twice through the scheduler.

**Result** One Finding cited both files. Its record ID opened the detail
page. Acknowledgement cleared shared Attention. Repeating the key left one
acknowledged record and no tasks. Live model decisions remain untested.

### slack_findings.py

**Status** PASS offline setup

**Description** Started the Slack server twice with local Slack substitutes.
Switched from the Markdown files to two channels. The active schedule and
channel bindings were checked using the development environment.

**Result** The second server saw only the two Slack Sources. With a reused
database it had also seen the original files, so each launch now has its
own database. The framework's two-source test verified one simulated post
and no repeat. No messages were sent to Slack.
