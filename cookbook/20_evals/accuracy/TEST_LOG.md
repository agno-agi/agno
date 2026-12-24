# accuracy test log

## 2026-12-24 · Offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [accuracy_9_11_bigger_or_9_99.py](accuracy_9_11_bigger_or_9_99.py)

**PASS** The fixture used subtraction and returned a grade of nine.

### [accuracy_basic.py](accuracy_basic.py)

**PASS** The synchronous trial returned a grade and all three asynchronous grades were present.

### [accuracy_eval_metrics.py](accuracy_eval_metrics.py)

**PASS** The response and evaluator each contributed 25 tokens to a combined total of 50.

### [accuracy_team.py](accuracy_team.py)

**PASS** The team response reached the evaluator and the result met the target.

### [accuracy_with_given_answer.py](accuracy_with_given_answer.py)

**PASS** Only the evaluator ran for the supplied answer.

### [accuracy_with_tools.py](accuracy_with_tools.py)

**PASS** The agent ran the factorial tool and passed its answer to the judge.

### [db_logging.py](db_logging.py)

**PASS** Two runs created two accuracy records in temporary SQLite.

### [evaluator_agent.py](evaluator_agent.py)

**PASS** The custom evaluator returned its typed grade and reason.

---

## Earlier results

These results predate the current examples. Paths have been updated to the current layout.

> Tests not yet run. Run each file and update this log.

### accuracy_basic.py

**Status:** PENDING

**Description:** Runs sync and async calculator accuracy evaluations.

---

### accuracy_9_11_bigger_or_9_99.py

**Status:** PENDING

**Description:** Checks comparison accuracy for decimal values.

---

### accuracy_team.py

**Status:** PENDING

**Description:** Evaluates team routing accuracy for language handling.

---

### accuracy_with_given_answer.py

**Status:** PENDING

**Description:** Scores a manually provided answer against expected output.

---

### accuracy_with_tools.py

**Status:** PENDING

**Description:** Evaluates accuracy for factorial tool usage.

---

### db_logging.py

**Status:** PENDING

**Description:** Runs accuracy evaluation and stores results in PostgreSQL.

---

### evaluator_agent.py

**Status:** PENDING

**Description:** Uses a custom evaluator agent for accuracy scoring.

---

### accuracy_eval_metrics.py

**Status:** PASS

**Description:** Eval model metrics accumulated into agent run_output under "eval_model" detail key.

**Result:** Shows agent "model" tokens and "eval_model" tokens separately in metrics.details with full breakdown.

---
