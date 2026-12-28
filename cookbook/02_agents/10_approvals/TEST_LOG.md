# Test Log -- 10_approvals

## 28 December 2026 · One decision per tool call

**PASS** A single pending record containing two lookups previously showed only the first call before prompting. Both [sync](approval_basic.py) and [async](approval_async.py) regression tests reproduced the issue. They now verify that the script stops before asking for a decision.

Both interpreters ran all 13 examples twice with local SQLite, scripted model replies and HTTP fixtures. Thirty cases per environment included approving and declining both headline requests, edited arguments, team delegation, external results and stale reviewer decisions. No live provider or headline requests.

### approval_basic.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review a Hacker News lookup before it runs. Run `python cookbook/02_agents/10_approvals/approval_basic.py`.

**Result:** Approval fetched two sample stories. Pressing Enter rejected the lookup without an HTTP request. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### approval_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review a Hacker News lookup before an async request. Run `python cookbook/02_agents/10_approvals/approval_async.py`.

**Result:** The async database and HTTP client returned the approved fixture headlines. Rejection skipped the lookup. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### approval_edit_args.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Edit a draft before approving a simulated delivery. Run `python cookbook/02_agents/10_approvals/approval_edit_args.py`.

**Result:** The tool received the edited body and original recipient. The record kept the initial draft. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### approval_external_execution.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Resume an approval with a result from a simulated deployment. Run `python cookbook/02_agents/10_approvals/approval_external_execution.py`.

**Result:** The supplied R-17 receipt reached the model. The local deployment function did not run. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### approval_user_input.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Supply the missing recipient when reviewing a simulated payment. Run `python cookbook/02_agents/10_approvals/approval_user_input.py`.

**Result:** The initial call omitted the recipient. The simulated tool received Maya from the database decision. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### approval_post_hook.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Show who approved a draft when a paused run resumes. Run `python cookbook/02_agents/10_approvals/approval_post_hook.py`.

**Result:** The post-hook printed the resolver from the stored decision. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### approval_team.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review a deployment proposed by a team member. Run `python cookbook/02_agents/10_approvals/approval_team.py`.

**Result:** The member paused the team. The stored approval resumed the release preview and the leader relayed the result. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### approval_list_and_resolve.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Review two pending drafts and prevent a second decision. Run `python cookbook/02_agents/10_approvals/approval_list_and_resolve.py`.

**Result:** Both requests appeared in the queue. The two decisions stayed separate and neither late update succeeded. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### audit_approval_async.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Inspect an audit record after async confirmation. Run `python cookbook/02_agents/10_approvals/audit_approval_async.py`.

**Result:** The async audit count rose from zero to one approved publication. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### audit_approval_confirmation.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Compare audit records for an approved draft and a rejected draft. Run `python cookbook/02_agents/10_approvals/audit_approval_confirmation.py`.

**Result:** The first draft was approved and the second was rejected. Only the first tool ran. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### audit_approval_external.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Record the result of a simulated external print job. Run `python cookbook/02_agents/10_approvals/audit_approval_external.py`.

**Result:** The P-42 receipt reached the model and the approved audit record appeared after continuation. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### audit_approval_user_input.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Record a reviewer’s choice of account in an audit flow. Run `python cookbook/02_agents/10_approvals/audit_approval_user_input.py`.

**Result:** The simulated transfer used the supplied account and an approved audit record was created. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

### audit_approval_overview.py · 24 December 2026

**Status:** PASS (offline)

**Description:** Compare a blocking approval with an audit record. Run `python cookbook/02_agents/10_approvals/audit_approval_overview.py`.

**Result:** The publication started pending. The export had zero audit records before review. Both final records were approved. Two runs in each development and demo environment used real SQLite and simulated model and network responses.

---

## Prior runs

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
