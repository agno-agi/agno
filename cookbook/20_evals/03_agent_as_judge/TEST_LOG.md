# agent_as_judge test log

## 28 December 2026

### grade_answer.py and batch, binary, hook and team examples

**Status:** PASS (offline)

**Description:** Replayed all ten scripts using scripted provider responses, including low scores and missing grades.

**Result:** The checks distinguished valid low scores from missing verdicts. The incomplete batch did not report a pass rate.

---

## 2026-12-24 · Judge outcomes

Each command below ran with high and low grades in both the development and demo environments. The checks blocked network access, simulated provider replies and used isolated temporary storage. Imports made no model calls or files. The 35 focused accuracy and judge tests passed in both environments. Live provider behavior and evaluation quality remain unverified.

### grade_answer.py

**Status:** PASS (offline)

**Description:** Apply a threshold and a revision callback.

`python cookbook/20_evals/03_agent_as_judge/grade_answer.py`

`python cookbook/20_evals/03_agent_as_judge/grade_answer.py --async`

**Result:** A score of eight met the sync target of seven and triggered the callback for the async target of ten. Lower grades also triggered the callback.

---

### agent_as_judge_batch.py

**Status:** PASS (offline)

**Description:** Review three replies as a batch.

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_batch.py`

**Result:** Two of three passed for 66.7%. An all-negative batch returned 0.0%. A missing grade stopped the example without a pass rate.

---

### agent_as_judge_binary.py

**Status:** PASS (offline)

**Description:** Ask for a binary tone verdict.

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_binary.py`

**Result:** Both yes and no appeared with the judge's reasons. A rejected answer skipped the judge and a failed judge produced no verdict.

---

### agent_as_judge_custom_evaluator.py

**Status:** PASS (offline)

**Description:** Give a custom evaluator its own rubric.

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_custom_evaluator.py`

**Result:** The evaluator passed an eight and declined a three against the target of eight.

---

### agent_as_judge_post_hook.py

**Status:** PASS (offline)

**Description:** Read the agent's post-hook evaluation.

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_post_hook.py`

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_post_hook.py --async`

**Result:** Both execution modes stored scores of eight and three under separate agent IDs. After a judge failure, the previous verdict was never shown.

---

### agent_as_judge_team.py

**Status:** PASS (offline)

**Description:** Evaluate a team's final answer directly.

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_team.py`

**Result:** Two member calls preceded a binary grade. The saved evaluation matched the returned ID.

---

### agent_as_judge_team_post_hook.py

**Status:** PASS (offline)

**Description:** Read a team post-hook evaluation.

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_team_post_hook.py`

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_team_post_hook.py --async`

**Result:** After two member calls, both execution modes stored the current score by team ID. A failed judge stopped the example despite older rows.

---

### agent_as_judge_with_guidelines.py

**Status:** PASS (offline)

**Description:** Evaluate a reply against sample product specifications.

`python cookbook/20_evals/03_agent_as_judge/agent_as_judge_with_guidelines.py`

**Result:** Both numeric outcomes displayed the target and reason. The stored evaluation was found by its ID.

---

## 2026-12-24 · Guide examples

**Status:** PASS offline in both development and demo environments.

**Description:** Ran with empty working directories and network access blocked.
The examples imported without output, files in those directories, environment
changes or model calls. All state was temporary.

**Result:** [agent_as_judge_binary.py](agent_as_judge_binary.py) printed pass
and fail verdicts and wrote separate runs to temporary SQLite.
[agent_as_judge_custom_evaluator.py](agent_as_judge_custom_evaluator.py) included
its own rubric and passed a score of eight while rejecting seven. Both examples
reported a missing verdict and stopped before grading an unsuccessful reply.
All model and judge replies were fixtures.

## 2026-12-24 · Offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [grade_answer.py](grade_answer.py)

**PASS** Both SQLite stores received results. An eight triggered the failure callback for the higher threshold.

### [agent_as_judge_batch.py](agent_as_judge_batch.py)

**PASS** All three grades were counted. A separate missing grade produced an incomplete batch warning at two of three.

### [agent_as_judge_binary.py](agent_as_judge_binary.py)

**PASS** A binary verdict printed. A separate missing verdict printed a notice.

### [agent_as_judge_custom_evaluator.py](agent_as_judge_custom_evaluator.py)

**PASS** The custom rubric received a numeric score. An absent grade produced a notice.

### [agent_as_judge_eval_metrics.py](agent_as_judge_eval_metrics.py)

**PASS** The hook and agent each contributed 25 fixture tokens to a combined 50.

### [agent_as_judge_post_hook.py](agent_as_judge_post_hook.py)

**PASS** Two executions persisted two grades in each of the sync and async databases.

### [agent_as_judge_team.py](agent_as_judge_team.py)

**PASS** The team answer and binary verdict reached SQLite.

### [agent_as_judge_team_post_hook.py](agent_as_judge_team_post_hook.py)

**PASS** Two team runs each produced a stored numeric score.

### [agent_as_judge_with_guidelines.py](agent_as_judge_with_guidelines.py)

**PASS** The agent and judge received the same product question and the script reported three guidelines.

### [agent_as_judge_with_tools.py](agent_as_judge_with_tools.py)

**PASS** The explanation reached the numeric judge. Tool selection was not evaluated in this fixture.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

> Tests not yet run. Run each file and update this log.

### grade_answer.py

**Status:** PENDING

**Description:** Runs sync and async agent-as-judge evaluations.

---

### agent_as_judge_post_hook.py

**Status:** PENDING

**Description:** Runs sync and async post-hook quality evaluation flows.

---

### agent_as_judge_batch.py

**Status:** PENDING

**Description:** Evaluates multiple customer-service cases in one batch run.

---

### agent_as_judge_binary.py

**Status:** PENDING

**Description:** Executes binary pass/fail tone evaluation.

---

### agent_as_judge_custom_evaluator.py

**Status:** PENDING

**Description:** Evaluates a response using a custom evaluator agent.

---

### agent_as_judge_team.py

**Status:** PENDING

**Description:** Scores a research team response for quality.

---

### agent_as_judge_team_post_hook.py

**Status:** PENDING

**Description:** Runs post-hook team evaluation and prints stored score details.

---

### agent_as_judge_with_guidelines.py

**Status:** PENDING

**Description:** Evaluates output quality with explicit additional guidelines.

---

### agent_as_judge_with_tools.py

**Status:** PENDING

**Description:** Scores a tool-assisted math response for quality.

---

### agent_as_judge_eval_metrics.py

**Status:** PASS

**Description:** Eval model metrics tracked under "eval_model" detail key via post-hook, with sync and async variants.

**Result:** Shows agent "model" and "eval_model" tokens in metrics.details. Async variant confirms eval_model present.

---

### grade_answer.py

**Status:** PASS (local, 2026-12-25)

**Description:** Exercise both CLI modes with simulated writer and judge replies.

**Result:** The threshold path ran for a low score. Failed writers stopped before grading and failed judges did not leave stale results. Verified with the development and demo interpreters with external connections blocked.

---
