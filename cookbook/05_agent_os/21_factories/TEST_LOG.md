## 24 December 2026 · Factory request examples

## 28 December 2026 · Preview and resolve per-request settings

**PASS** Ran agent_factory.py --preview for two names with no model key or SQLite file. Both environments exercised all seven SQLite examples through in-process HTTP with scripted model replies. Checked two tenants, draft handoff, input validation, guest refusal, role-specific tools, tier-specific reasoning and returning versus new users. Confirmed loopback startup and validated the two writing styles in durable_queue.py without PostgreSQL or a live worker.

## 28 December 2026 · Local checks

Used temporary storage, loopback or in-process HTTP and scripted provider responses where needed. No live provider calls.

### agent_factory.py

**Status:** PASS (offline)

**Description:** Run `python cookbook/05_agent_os/21_factories/agent_factory.py` from the repository root.

**Result:** Posted the newsletter prompt as mira to the tenant-assistant route. The per-request agent returned a scripted answer. No live personalization check.

---

All eight entry points ran with the server launcher intercepted and model
responses supplied locally. We exercised the real HTTP routes in process,
with temporary SQLite databases for 01 to 07 and an isolated PostgreSQL 18
container for 08. These checks did not measure model output quality.

### agent_factory.py

**Status:** PASS (offline)

**Description:** Used the caller's name to configure the assistant.

**Result:** Discovery and the run returned HTTP 200. The model received the caller's name.

---

### with_input_schema.py

**Status:** PASS (offline)

**Description:** Submitted a validated skeptic configuration.

**Result:** The model received the selected persona. See the separate live check below for the valid and invalid depth requests.

---

### with_jwt_rbac.py

**Status:** PASS (offline)

**Description:** Used the server's signed tokens for all three roles.

**Result:** Viewer and admin saw the document tool. Only admin saw the invitation preview. Guest returned 403 without invoking a model.

---

### tiered_model.py

**Status:** PASS (offline)

**Description:** Compared requests with the two signed tier tokens.

**Result:** The standard request used low reasoning effort and enterprise used high.

---

### team_factory.py

**Status:** PASS (offline)

**Description:** Ran the registered support team with a caller ID.

**Result:** The team request completed with the caller's name in the instructions. Separate resolution tests checked membership. No live delegation was tested.

---

### workflow_factory.py

**Status:** PASS (offline)

**Description:** Submitted a draft to the content pipeline.

**Result:** The workflow completed with two model invocations and the supplied tenant name in the writer instructions.

---

### async_factory.py

**Status:** PASS (offline)

**Description:** Called the sync and async endpoints in order for one user.

**Result:** The SQLite lookup found the earlier session and the second model request included a returning-user greeting.

---

### durable_queue.py

**Status:** PASS (offline)

**Description:** Submitted a background job to the durable writer and polled its run ID and session ID.

**Result:** HTTP 202 led to COMPLETED. The PostgreSQL-backed worker received the requested limerick style and stopped with the server.

---

## 24 December 2026

### with_input_schema.py

**Status:** PASS

**Description:** Started `python cookbook/05_agent_os/21_factories/with_input_schema.py` on loopback with temporary SQLite. Checked health and schema discovery, then sent two multipart requests.

**Result:** Depth 99 returned HTTP 400 with a validation error. Depth 2 returned HTTP 200 and two numbered points about where to put installation instructions. One live OpenAI request. The separate offline test confirmed that invalid input never invoked the factory.

---

# Test Log: 21_factories

Tested on 2026-07-24 against Agno source commit
`a7ffb023da5f99a1c43fe28a181e379d855831ba`.

Each file was booted as a standalone server on port 7777 with the rewrite
worktree on `PYTHONPATH`. Its `--demo` client then exercised discovery,
resolution, and a live model-backed run or the lesson's documented error path.

### agent_factory.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Resolved the same tenant factory twice, inspected the factory
metadata, and ran the produced Agent through the REST API.

**Result:** `/health` returned `ok`; discovery returned
`tenant-assistant` with `is_factory=true` and database
`basic-factory-db`. Both resolutions produced distinct objects, overrode the
component ID, inherited the factory database, and enabled event storage. Run
`4239b315-a074-4dcd-819b-ccef10aa1e9b` completed and identified tenant `mira`.

---

### with_input_schema.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Discovered the generated input schema, ran valid typed input,
and sent an out-of-range depth that must fail before construction.

**Result:** Discovery exposed exactly `depth` and `persona`. Valid run
`f9a2972f-fc77-4ed6-b460-9288dba5453c` completed with the requested two-point
skeptic configuration. Depth `99` returned HTTP 400 with
`factory_input validation failed`.

---

### with_jwt_rbac.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Signed local JWTs for viewer, admin, and unsupported roles,
then checked both resolved tools and REST authorization behavior.

**Result:** The viewer received only `list_documents`; the admin also received
`invite_member`. Viewer run `34d640da-887c-4c74-b77c-7ed367621ed7` and admin
run `867eb94a-988e-4c05-ba51-f5fc17c60fe1` completed. The unsupported role
raised `FactoryPermissionError` and returned HTTP 403 without reaching a model.

---

### tiered_model.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Resolved model policy from verified tier claims and called
the enterprise configuration through the authenticated run route.

**Result:** Standard resolved to `gpt-5.5` with low reasoning effort;
enterprise resolved to `gpt-5.5` with high effort. Enterprise run
`9052ae8b-140c-4b77-976b-6cb4fbc0b50d` completed.

---

### team_factory.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Resolved and discovered the Team factory, then ran its billing
and technical specialists for one tenant.

**Result:** Discovery returned `tenant-support-team` with
`is_factory=true`. The resolved Team had two members, the factory database, and
event storage. Run `8d29be69-197d-4655-a012-7b69405d1dc7` completed with a
duplicate-invoice diagnosis that retained tenant `acme`.

---

### workflow_factory.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Resolved and discovered the Workflow factory, then executed
its draft-and-edit pipeline for one tenant.

**Result:** Discovery returned `tenant-content-pipeline` with
`is_factory=true`. The resolved Workflow had two steps, the factory database,
and event storage. Run `3ab1f710-0e71-4577-b145-d7fb00ae13ea` completed with an
edited launch update that retained tenant `acme`.

---

### async_factory.py

**Status:** PASS

**Test mode:** LIVE

**Description:** Registered one synchronous and one asynchronous AgentFactory,
verified callable detection, and ran both through the same REST contract.

**Result:** The sync callable was detected as synchronous and the async
callable as asynchronous. Runs `a4aab34a-0b85-4a5c-8ad4-1b319d87b9eb` and
`dc9e896f-4b73-4b09-822f-d0fbebdf12ac` both completed and retained user
`mira`.

---

### durable_queue.py

**Status:** PASS

**Test mode:** IN-PROCESS (SQLite session store, in-memory queue store, scripted model in place of OpenAI; not yet run live against PostgreSQL)

**Description:** Served the cookbook's two factories under `QueueConfig(durable=True)` and ran its `--demo` flow: a background run on the input-only factory, then one on the factory that reads `ctx.request.headers`.

**Result:** The writer run was enqueued, rebuilt on the worker from the ticket context and completed; `/queue/jobs` showed `factory_input` `{"style": "limerick"}` with claims `[redacted]`. The header run ended ERROR with the reason "Factory read ctx.request.headers, but queued runs have no HTTP request. Pass what the factory needs through factory_input or the trusted claims."

---

## Validation

- All 7 standalone servers returned HTTP 200 from `/health`.
- All 7 examples passed a real capability-specific `--demo` flow.
- The focused factory unit module passed all 23 tests.
- Recursive pattern validation checked exactly 7 Python files with 0
  violations.
- Targeted Ruff format and check, Python compilation, inventory parity, and
  `git diff --check` passed.
- The legacy nested `factories/` curriculum was fully consumed or deleted.

### agent_factory.py

**Status:** PASS (local, 2026-12-25)

**Description:** Call the registered agent for two sample users.

**Result:** Each first prompt contained only the current caller's name. The local endpoint returned separate simulated replies. Verified with the development and demo interpreters with external connections blocked.

---

### workflow_factory.py

**Status:** PASS (local, 2026-12-25)

**Description:** Call the two-step factory workflow for two sample users.

**Result:** The two simulated drafts included the respective workspace names. Each editor received the corresponding draft and returned the expected final text. Verified with the development and demo interpreters with external connections blocked.

---
