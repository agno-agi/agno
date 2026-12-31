# Test Log -- 11_approvals

**Tested:** 2026-02-13
**Environment:** .venvs/demo/bin/python, pgvector: running

---

### approval_async.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates approval async. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### approval_basic.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates approval basic. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### approval_external_execution.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates approval external execution. Ran successfully and produced expected output.
**Result:** Completed successfully in 4s.

---

### approval_list_and_resolve.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates approval list and resolve. Ran successfully and produced expected output.
**Result:** Completed successfully in 12s.

---

### approval_post_hook.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates a post-hook reading the resolved approval record from run_output.metadata["approval"] after the admin/API resolution path (db.update_approval -> continue_run without requirements).
**Result:** Completed successfully. Audit hook fires with approval_id, status, resolved_by, resolved_at populated from the DB record.

---

### approval_team.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates approval team. Assertion failed: AssertionError: Expected paused, got RunStatus.completed
**Result:** Code bug: AssertionError: Expected paused, got RunStatus.completed

---

### approval_user_input.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates approval user input. Ran successfully and produced expected output.
**Result:** Completed successfully in 6s.

---

### audit_approval_async.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates audit approval async. Ran successfully and produced expected output.
**Result:** Completed successfully in 4s.

---

### audit_approval_confirmation.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates audit approval confirmation. Ran successfully and produced expected output.
**Result:** Completed successfully in 11s.

---

### audit_approval_external.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates audit approval external. Assertion failed: AssertionError: Expected paused, got RunStatus.completed
**Result:** Code bug: AssertionError: Expected paused, got RunStatus.completed

---

### audit_approval_overview.py

**Status:** FAIL
**Tier:** untagged
**Description:** Demonstrates audit approval overview. Assertion failed: AssertionError: Expected paused, got RunStatus.completed
**Result:** Code bug: AssertionError: Expected paused, got RunStatus.completed

---

### audit_approval_user_input.py

**Status:** PASS
**Tier:** untagged
**Description:** Demonstrates audit approval user input. Ran successfully and produced expected output.
**Result:** Completed successfully in 5s.

---

### approval_edit_args.py

**Status:** PASS

**Description:** The agent drafts an email and pauses on `@approval`. The approval is resolved through `db.update_approval` with an edited `body` in `resolution_data["tool_args"]`, and the run is continued. Ran against `gpt-5.6-luna`.

**Result:** The tool ran with the edited body and the drafted recipient and subject. The approval record kept the original draft beside the edit and the approver.

---
