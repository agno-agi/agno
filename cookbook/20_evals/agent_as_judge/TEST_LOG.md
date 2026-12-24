# agent_as_judge test log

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

### [agent_as_judge_basic.py](agent_as_judge_basic.py)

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

### agent_as_judge_basic.py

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
