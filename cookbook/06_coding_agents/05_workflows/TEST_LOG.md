# Test log: harness agents as workflow steps

## 28 December 2026 · Offline checks

**Status:** PASS (offline)

**Description:** Checked `claude_step.py`, `loop_until_green.py`, `parallel_review.py`, `router_step.py`, `sandboxed_step.py`, `workflow_agentos.py`.

**Result:** Exercised step routing, parallel review and sandboxed steps with simulated turns. Checked the loop stop condition and temporary project without a provider.

---

### loop_until_green.py · 2026-12-24

**PASS offline** — Exercised `python cookbook/06_coding_agents/05_workflows/loop_until_green.py` with temporary projects, real workflow and SQLite, and scripted Claude turns in development and demo. A first-turn success stopped after one step. A second-turn success resumed the original conversation. Three negative reports exhausted the loop. The script imported without creating files. The live agent and its tool commands were not run.

### claude_step.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/05_workflows/claude_step.py` in both development and demo with temporary SQLite storage and scripted model and SDK responses. Ran the Claude and writer steps twice in one session.

**Result:** The second step sequence resumed the first Claude conversation. The project and SQLite file were removed on exit. Live provider behavior remains unverified.

---

### router_step.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/05_workflows/router_step.py` in both development and demo with temporary SQLite storage and scripted model and SDK responses. Exercised both routes against a temporary project.

**Result:** The router sent the fee question to Codex and the proposed docstring change to Claude. Both runs completed. Live provider behavior remains unverified.

---

### workflow_agentos.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/05_workflows/workflow_agentos.py` in both development and demo with temporary SQLite storage and scripted model and SDK responses. Used the in-process app to fetch `/config` and post non-streaming runs for `build-and-review` and both coding agents.

**Result:** The workflow and standalone runs completed. Shutdown removed temporary state. Live provider behavior remains unverified.

---

### sandboxed_step.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/05_workflows/sandboxed_step.py` in both development and demo through configuration only. Docker, database connections and provider calls were disabled. Captured both Docker workflow requests and checked the Claude settings.

**Result:** The step used Read and Write and kept the same session ID across both prompts. Checkpoint restore was not exercised. Live provider behavior remains unverified.

---

### parallel_review.py · 2026-12-24

**Status:** PASS (offline)

**Description:** Ran `cookbook/06_coding_agents/05_workflows/parallel_review.py` in both development and demo with temporary SQLite storage and scripted model and SDK responses. Ran two independent review branches and the editor step.

**Result:** Both scripted providers received a review request. The workflow reached the merge step and completed. Live provider behavior remains unverified.

## Earlier runs

The following entries describe previous versions of these examples.

### claude_step.py

**Status:** PASS (claude-sonnet-4-6 step, gpt-5.6-luna summary)

**Description:** A two-step workflow on a temporary copy of the sample project: Claude Code writes and runs a pytest test for the 100 dollar boundary, then an Agno writer summarises. A second run of the same session asks which test file was added and which subtotals it checks.

**Result:** Run 1: Claude created `test_shipping.py` with six cases, ran it (all passed), and the writer summarised in three lines. Run 2: Claude answered from its resumed conversation, naming `test_shipping.py` and the subtotals it checks, and the writer summarised that answer.

---

### parallel_review.py

**Status:** PASS (claude-sonnet-4-6 and gpt-5.6-luna reviewers, gpt-5.6-luna editor)

**Description:** Claude Code (read-only tools) and Codex (read-only sandbox) review `shipping.py` in a `Parallel`, listed directly as agents, then an Agno editor merges the reviews.

**Result:** Both reviewers completed in the parallel step, each with its own findings: fractional subtotals, booleans accepted as integers, non-numeric input and the zero-subtotal fee. The editor merged them into four findings attributed to Codex, Claude or both. No files were edited.

---

### loop_until_green.py

**Status:** PASS (claude-sonnet-4-6)

**Description:** A `Loop` with up to three iterations runs a Claude Code step on a workspace with a failing test (`shipping_fee(50) == 0`), ending once the step reports ALL TESTS PASS.

**Result:** Claude identified that the test contradicted the 100 dollar threshold, fixed the test (not `shipping.py`), re-ran pytest and reported ALL TESTS PASS, so the loop ended after one of three iterations. Resuming the conversation across iterations is covered by the unit tests.

---

## Offline verification, 2026-12-24

Used a disposable copy of the examples, local SQLite and intercepted responses. No SDK calls, HTTP listeners or containers.

### claude_step.py, loop_until_green.py, parallel_review.py, router_step.py, sandboxed_step.py

**Status:** PASS (offline)

**Description:** Constructed the examples and captured the prompts before dispatch.

**Result:** Checked session IDs and confirmed that the router chose the write and read steps for the two request types.

---

### workflow_agentos.py

**Status:** PASS (offline)

**Description:** Checked imports, invoked the factory twice and intercepted the serve call.

**Result:** Import created no workspace. Each app used its own copy of shipping.py. The server requested loopback.

---
