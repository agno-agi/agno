# Test Log: 05_human_in_the_loop

## 28 December 2026 · Review a release and handle failed runs

**PASS** Confirmed the workflow finished with COMPLETED or CANCELLED without a model key. Reproduced four clients returning successfully for an ERROR response, plus unhandled ERROR and PAUSED responses after a confirmation. All eight regression cases passed after the change. Replayed all seven examples with temporary storage, scripted replies and loopback HTTP in both interpreters. Checked tool owners, rejected mismatches, external receipts, repeated questions and audit decisions. No real services or approvals involved.

### basic.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/05_human_in_the_loop/basic.py`. Start the server, then run with `--demo` and with `--demo --approve`.

**Result:** The loopback server paused in both environments. Only approval returned the simulated billing restart to the model. Three unexpected requests were refused. All model responses in this batch were simulated.

---

### user_input.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/05_human_in_the_loop/user_input.py`. Run with `--demo`, then add `--destination Osaka`.

**Result:** Both environments handled the two survey pauses and returned the answers to the team. The second pause included the completed first question, which the client skipped. Unknown, repeated and empty fields stopped before another submission.

---

### external_execution.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/05_human_in_the_loop/external_execution.py`. Run the server and use `--demo` twice.

**Result:** Both environments previewed a sample message and returned the local receipt to the member. Two unsupported tool requests stopped before continuation. No email was sent.

---

### team_approval.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/05_human_in_the_loop/team_approval.py`. Start the server and run with `--demo`, trying both decisions for the leader and the member.

**Result:** Four distinct SQLite sessions per environment. Rejection returned a rejected tool result. Approval returned the matching simulation. The member's approval belonged to the member run. Two mismatched release requests remained pending.

---

Offline recheck on 24 December 2026 passed in both environments. Both workflow decisions passed with the dictionary input schema. Both deployment decisions passed with an explicit required approval.

### with_approval_record.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/05_human_in_the_loop/with_approval_record.py`. Start the local server. Use `--demo` in another terminal to reject the simulated deployment or `--approve` to approve.

**Result:** In both environments the loopback server persisted each decision and continued the matching run. Only approval ran the simulated billing 2.4.1 tool. A different service and a different version stayed pending. Six model responses were intercepted per environment. No live model or deployment calls.

---

### audit_record.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/05_human_in_the_loop/audit_record.py`. Use `--demo` from a second terminal to decline the simulated key rotation or `--approve` to allow it.

**Result:** Both environments recorded rejected and approved decisions over loopback using temporary SQLite and scripted model responses. Only approval ran the simulated tool. Unexpected operations, arguments, missing confirmation, missing tools and multiple calls stopped before continuation. No external model or credential change.

---

### workflow_hitl.py

**Status:** PASS (offline, 24 December 2026)

**Description:** Run `python cookbook/05_agent_os/05_human_in_the_loop/workflow_hitl.py`. Run `--demo` against the local server to accept the staging change record. Try `--decline` to cancel it.

**Result:** Development and demo showed the actual staged draft and returned COMPLETED or CANCELLED. An unknown step stopped before continuation. A repeated pause stopped after three decisions. No model required.

---

## Earlier versions

Tested on 2026-07-24 against Agno source commit
`37496c5ccd3be632cdbb97a9111a4a09999850fb`.

### basic.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the checked-in server and `--demo` client with OpenAI
Responses `gpt-5.5`.

**Result:** The agent returned `PAUSED` with `restart_service`; the client set
`confirmed=true`, posted the serialized tools to `/continue`, and observed
`COMPLETED` with `Restarted the billing service.` The server smoke returned
200 from `/health` and `/config`, which listed `confirmation-agent`.

---

### user_input.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the team server and its checked-in multi-round input
client with OpenAI Responses `gpt-5.5`.

**Result:** Round one collected `name`; round two collected `name`,
`destination`, and `budget` from the propagated requirement shapes. The final
team result returned Ada, Kyoto, and 2500 USD with `COMPLETED`. `/health` and
`/config` returned 200; config listed `trip-survey-agent` and
`trip-planning-team`.

---

### external_execution.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran the team until its member requested external email
execution, then used the checked-in client to attach the provider result.

**Result:** The client observed the exact recipient and subject, attached
`demo-message-001`, continued the run, and received `COMPLETED`. `/health` and
`/config` returned 200; config listed `email-agent` and
`communications-team`.

---

### with_approval_record.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Created a required approval, listed it through
`GET /approvals`, resolved it through the approval REST API, and continued the
agent.

**Result:** The row moved from `pending` to `approved` with
`resolved_by=cookbook-admin`; the deployment tool ran and the agent returned
`COMPLETED`. `/health` and `/config` returned 200; config listed
`approval-record-agent`.

---

### audit_record.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Confirmed an audit-decorated ephemeral tool pause and queried
the approvals API after continuation.

**Result:** The run completed and AgentOS returned exactly one `audit` row for
the run with status `approved` and tool name `rotate_api_key`. `/health` and
`/config` returned 200; config listed `audit-record-agent`.

---

### team_approval.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Ran both persistent approval placements with `gpt-5.5`,
resolved each approval record, applied the approved team requirement, and
continued it.

**Result:** `leader-approval-team` produced a `source_type=team` record for
`approve_release`; `member-approval-team` produced a `source_type=agent` record
for `approve_database_change`. Both returned `COMPLETED`. `/health` and
`/config` returned 200; config listed both teams and
`database-specialist`.

---

### workflow_hitl.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Booted the credentials-free workflow server and ran its HTTP
client through every pause.

**Result:** Three continuations resolved step confirmation, user input
(`environment=staging`), and output review in order. The workflow returned
`COMPLETED` with the approved change record. `/health` and `/config` returned
200; config listed `release-review-workflow`.

---

## Validation

- Recursive pattern validation: exactly 7 Python files checked, 0 violations.
- All seven apps imported, built OpenAPI, and exposed `/health`, `/config`, and
  their component-specific run and continuation routes.
- Targeted Ruff format and check passed.
- All seven checked-in server/client flows passed live; no construction-smoke
  substitutions were used.
