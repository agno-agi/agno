# Test Log — workspace_tools

Tracks ad-hoc runs of the cookbooks in this folder. Update after each test
session. See the parent `cookbook/91_tools/TEST_LOG.md` for the format
convention.

---

## 25 December 2026 · Allow one sample file

### allow_one_file.py

**Status:** PASS (offline)

**Description:** `python cookbook/91_tools/workspace_tools/allow_one_file.py` — Read one fictional profile from a temporary directory using an explicit file exception.

**Result:** Two runs per interpreter showed an initial refusal, the workshop profile and another refusal for the same filename at the root. No real credentials or model calls were involved.

---

### basic_usage.py

**Status:** PASS

**Date:** 2026-04-25

**Description:** Agent reads a tmp README.md, writes NOTES.md with a 2-line
summary, then lists files. Uses `confirm=[]` so all tool calls auto-pass.

**Result:** Agent called `read_file`, `write_file`, and `list_files` in the
expected order. `write_file` returned `Wrote 95 chars to NOTES.md`. Final
message confirmed both files exist. Tool call rendering in the run timeline
showed readable args (e.g. `path=README.md, start_line=1, end_line=200`).

---

### with_confirmation.py

**Status:** PASS

**Date:** 2026-04-25

**Description:** Agent reads a tmp draft.md and edits a typo. Uses default
partitions, so `read_file` auto-passes but `edit_file` pauses for approval.
Smoke-tested with `yes y | python …` to drain confirmation prompts.

**Result:** `read_file` ran silently. `edit_file` paused, surfaced
`tool_name=edit_file` and the proposed `tool_args` (path, old_str, new_str)
through the `active_requirements` API. After confirm, the edit applied:
`taht` → `that`. `requirement.confirm()` and `agent.continue_run(...)`
flow worked as expected.

---

## 2026-12-24 · Temporary workspaces

**Offline** · Ran the [workspace examples](README.md#run-the-examples) with simulated OpenAI replies, real file operations and a temporary SQLite database for confirmation. Imports had no file or network effects. Both scripts cleaned up after success and simulated HTTP 400s. No live model was tested.

| Script | Status | Observed offline |
| --- | --- | --- |
| `basic_usage.py` | PASS | Two runs read the README, wrote NOTES.md and listed both files. The printed summary matched the file contents. |
| `workspace_tools_with_confirmation.py` | PASS | The draft was unchanged at the prompt. Approving the edit corrected the typo. Rejecting it or pressing Enter preserved the original text. The database stayed outside the agent's directory. |
