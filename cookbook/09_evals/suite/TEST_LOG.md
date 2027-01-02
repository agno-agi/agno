# Test Log: suite

### compare_versions.py

**Status:** PASS

**Description:** Ran the same returns policy case against published v1 and draft v2 with an offline model. Tested SQLite and PostgreSQL.

**Result:** The comparison marked the answer improved after v2 called `lookup_policy`. Both targets retained their version and stage, and v1 remained published.

---

### suite_basic.py

**Status:** PASS

**Description:** Runs two cases (judge + reliability on a calculator agent, judge-only on a prose answer) through the built-in suite CLI. Tested `--list`, a full run with `--json-output`, and an unknown `--tag` selector.

**Result:** 2/2 cases passed with exit code 0. JSON payload written with the expected summary/cases shape. Unknown tag exited with code 2 and listed the available case names.

**Re-test (2026-07-05, after the external-review fix round):** full run with `--json-output` passed 2/2 with exit code 0 and the expected payload (`tools_called: ["factorial"]`, `status: "PASS"`); the `python -m agno.eval` module entry is removed.

**Shared agent re-test:** PASS. `--list` showed both cases with the suite’s math-tutor agent without running a model.

---

### suite_team_scoring.py

**Status:** PASS

**Description:** Runs two cases against one Team whose leader delegates to a calculator member and a writer member. The first case grades a numeric-scored arithmetic answer and checks the member's `multiply` tool; the second grades a numeric-scored explanation the leader delegates to the writer member. Exercised `--list`, `--list --json-output`, `--tag smoke`, `--name`, and a full run with `--json-output`, plus the programmatic `run_cases` and `arun_cases` entry points.

**Result:** 2/2 cases passed with exit code 0. Both cases carry `team_id: "assistant-team"` and `agent_id: null`. The arithmetic case's reliability saw the member's real tool (`tools_called: ["delegate_task_to_member", "multiply"]`) via `team_response=`, and both cases reported `judge_score: 10` in the payload.

---

### suite_session.py

**Status:** PASS

**Description:** Runs four cases against a booking agent whose tools read `session_state`. The first passes `session_state` and `user_id` on the case and asks for open slots. The second sets `session_id` and `user_id`, runs the first turn of the conversation in its `setup` hook, picks a slot, and deletes the session in `teardown`. The third passes no run arguments. The fourth gives a `Message` with an image (by URL) as the input, with `session_state` and `user_id`. Exercised a full run with `--json-output` and `--name books_the_chosen_slot`.

**Result:** 4/4 cases passed with exit code 0 (1/1 with `--name books_the_chosen_slot`). The first case reported `tools_called: ["get_open_slots"]` in a generated `eval-offers_open_slots-<hex>` session; the second reported `session_id: "booking-1"` with `tools_called: ["create_appointment"]`; the third offered no slots; the fourth named the Golden Gate Bridge and offered both slots with `tools_called: ["get_open_slots"]`.

---

### suite_agent_os.py

**Status:** PASS

**Description:** Serves an AgentOS with one `EvalSuite` over HTTP. Exercised `GET /eval-suites`, `GET /eval-suites/{id}` (404 for an unknown id), `POST /eval-suites/{id}/runs` with `{"tag": "smoke"}`, `{}` and a tag that matches nothing (400), then `GET /eval-runs?agent_id=math-tutor&eval_types=suite`.

**Result:** The list shows the suite with both cases. The tag run reported `summary: {"total": 1, "passed": 1}` with `tools_called: ["factorial"]`; the full run `{"total": 2, "passed": 2}`. Each run is one eval run of type `suite` stamped `agent_id: "math-tutor"`, with no per-case rows beside it.

Re-run with `?background=true` on `POST /eval-suites/math-tutor-quality/runs`: it answered 202 with `summary: {"total": 2, "passed": 0, "failed": 0, "status": "RUNNING"}`, and polling `GET /eval-runs/{id}` returned `{"total": 2, "passed": 2, "status": "PASS"}` with both cases once they finished.

---

### mock_tools.py

**Status:** PASS

**Description:** Ran `python cookbook/09_evals/suite/mock_tools.py --list` offline.

**Result:** Both cases listed with a shared agent and separate ticket responses. Local model tests cover the tool loop. No hosted model was called.

---

### compare_agents.py

**Status:** PASS

**Description:** Ran `python cookbook/09_evals/suite/compare_agents.py --list` and exercised the full example offline with fixed responses from a stubbed `Agent.arun`.

**Result:** Both cases listed. Repeated after the runner cleanup. Both answers improved and the link score increased by one in each case. No hosted model was called.

---

### saved_suite.py

**Status:** PASS

**Description:** Ran `python cookbook/09_evals/suite/saved_suite.py` offline with a temporary SQLite database and a local model.

**Result:** The agent called the order lookup tool and passed. Replacing the definition created revision 2. The saved run retained revision 1 and the original question.

---

### suite_session.py

**Status:** PASS

**Description:** Ran `--list --repeat 3 --name books_the_chosen_slot` offline.

**Result:** One matching turn was listed. Setup, the agent and the judge did not run. The session handoff to setup and teardown is covered by the offline unit tests.

---
