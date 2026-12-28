# suite test log

## 28 December 2026

### math_tutor.py, suite_metrics.py, suite_session.py and suite_team_scoring.py

**Status:** PASS (offline)

**Description:** Listed six suites without keys, then used scripted model responses and checked JSON results.

**Result:** Both math cases, both team cases and three appointment cases passed. The team recorded member tool calls. The session retained the chosen slot. No remote image was fetched.

---

## 2026-12-25 · [math_tutor.py](math_tutor.py)

**Status:** PASS offline in both development and demo environments.

**Description:** Listed both cases and ran the smoke selection and full suite
with scripted OpenAI replies and real calculator tools in temporary storage.

**Result:** JSON showed one sampled case or two full cases. Omitting the
calculator, receiving a negative verdict, failing the answer request and
losing the judge response each produced a failed case and exit code 1.
No live model requests were made.

---

## 2026-12-24 · Guide examples

**Status:** PASS offline in both development and demo environments.

**Description:** Ran with empty working directories and network access blocked.
The examples imported without output, files in those directories, environment
changes or model calls. All state was temporary.

**Result:** Listed seven text cases across [math_tutor.py](math_tutor.py),
[suite_session.py](suite_session.py) and [suite_team_scoring.py](suite_team_scoring.py).
All seven passed with fixture model and judge replies. The calculator ran real
arithmetic, the booking case used the previous turn and the team report included
the delegated multiplication and a passing score of seven. The optional image
case appeared only when enabled. No image was read and no provider was called.

## 2026-12-24 · Offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [compare_agents.py](compare_agents.py)

**PASS** Listed both cases and compared the two agents with four simulated responses.

### [mock_tools.py](mock_tools.py)

**PASS** Listed both cases and exercised the successful and unavailable ticket paths.

### [suite_agent_os.py](suite_agent_os.py)

**PASS** Started the app in process. Listing, a full suite run, a smoke run and SQLite readback returned HTTP 200. No listening port.

### [math_tutor.py](math_tutor.py)

**PASS** Listed both math cases and exercised factorial plus judge scoring with fixtures.

### [suite_session.py](suite_session.py)

**PASS** Listed three cases or four with the image opt-in. The three text cases ran through setup, appointment booking and teardown. No image request.

### [suite_team_scoring.py](suite_team_scoring.py)

**PASS** Both cases ran. Delegation and member multiplication were recorded before numeric grading.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

### math_tutor.py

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

**Description:** Ran `python cookbook/20_evals/06_suites/mock_tools.py --list` offline.

**Result:** Both cases listed with a shared agent and separate ticket responses. Local model tests cover the tool loop. No hosted model was called.

---

### compare_agents.py

**Status:** PASS

**Description:** Ran `python cookbook/20_evals/06_suites/compare_agents.py --list` and exercised the full example offline with fixed responses from a stubbed `Agent.arun`.

**Result:** Both cases listed. Repeated after the runner cleanup. Both answers improved and the link score increased by one in each case. No hosted model was called.

---

### math_tutor.py

**Status:** PASS (local, 2026-12-25)

**Description:** List, select and run cases with scripted replies and JSON reports.

**Result:** The smoke and complete suite passed. An omitted tool, negative grade, failed answer and missing grade each returned a failure code. Verified with the development and demo interpreters with external connections blocked.

---

## 25 December 2026 · Tutorial checks

### suite_metrics.py

**Status:** PASS (offline)

**Description:** Listed both cases without requests. Selected the smoke case in development and demo Python with a real calculator and simulated OpenAI responses for the tutor and judge.

**Result:** The tool returned 3628800. The temporary JSON report contained one case, two FirstText percentiles, tool usage and the cost measurement. The timing and cost of live requests were not tested.
