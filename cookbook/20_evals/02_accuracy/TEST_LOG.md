# accuracy test log

## 28 December 2026

### check_answer.py, accuracy_team.py and db_logging.py

**Status:** PASS (offline)

**Description:** Replayed a provider failure that previously reached the judge. Checked all seven agent and team grading paths for failed and blank output.

**Result:** The examples stopped before grading. Successful runs produced scores, incomplete trials skipped the average, and two saved scores could be read by ID. This supersedes the earlier failure reports for these examples. The underlying AccuracyEval implementation was unchanged.

---

## 2026-12-25 · Checked answers and saved grades

### [serve_accuracy.py](serve_accuracy.py)

**Status:** PASS offline in both development and demo environments.

**Description:** Ran the calculator with scripted OpenAI responses, wrote two
grades to temporary SQLite and read them via the in-process AgentOS API.

**Result:** Listing without a token returned 401. Authenticated filtering and
both detail requests found the right IDs. The server requested no new grades.
A failed or blank answer stopped before grading. A judge error left an empty
evaluation and the script reported no grade. Missing readback also stopped the
script. PostgreSQL selection used a SQLite stand-in. No live service was used.

### [evaluator_agent.py](evaluator_agent.py)

**Status:** PASS offline in both environments.

**Description:** Checked that the custom rubric reached the judge.

**Result:** High and low scores showed different verdicts. A rejected judge
request printed no grade. The failed-answer issue below remains reproducible
in the basic and team examples.

---

## 2026-12-24 · Failed answer generation

**Status:** FAIL (offline, framework behavior)

**Description:** Simulate a provider rejection for the answering agent or team
in [check_answer.py](check_answer.py), [accuracy_team.py](accuracy_team.py)
and [db_logging.py](db_logging.py). Keep the simulated evaluator available.

**Result:** In both Python environments, the evaluator received the error
message as the answer. The basic example received one sync and three async
grades. The team example met its target and the logging example saved a grade
for the error text. The test judge always returned eight for this scenario.
Inspect the original status and answer before using any grade. A judge that
returns no grade is a separate failure case covered below.

---

## 2026-12-24 · Judge outcomes

Each command below ran with high and low grades in both the development and demo environments. The checks blocked network access, simulated provider replies and used isolated temporary storage. Imports made no model calls or files. The 35 focused accuracy and judge tests passed in both environments. Live provider behavior and evaluation quality remain unverified.

### compare_decimals.py

**Status:** PASS (offline)

**Description:** Allow a correct explanation of a decimal comparison.

`python cookbook/20_evals/02_accuracy/compare_decimals.py`

**Result:** A subtraction call preceded grading. Scores above and below the target produced different outcomes.

---

### check_answer.py

**Status:** PASS (offline)

**Description:** Compare one synchronous trial and three asynchronous trials.

`python cookbook/20_evals/02_accuracy/check_answer.py`

**Result:** Each trial used multiplication and exponentiation. Complete trials showed the mean. A missing async grade reported two of three and stopped without an average.

---

### accuracy_team.py

**Status:** PASS (offline)

**Description:** Grade a language router's fallback.

`python cookbook/20_evals/02_accuracy/accuracy_team.py`

**Result:** The team returned the English and Spanish fallback. The target check reflected both the high and low grade.

---

### accuracy_with_given_answer.py

**Status:** PASS (offline)

**Description:** Evaluate a supplied answer.

`python cookbook/20_evals/02_accuracy/accuracy_with_given_answer.py`

**Result:** Only the evaluator made a model request. The command printed the supplied steps, grade and reason. A missing grade raised an error.

---

### accuracy_with_tools.py

**Status:** PASS (offline)

**Description:** Evaluate a factorial answer.

`python cookbook/20_evals/02_accuracy/accuracy_with_tools.py`

**Result:** The agent used the factorial tool before the answer was graded. Both above-target and below-target scores were visible.

---

### db_logging.py

**Status:** PASS (offline)

**Description:** Save and retrieve an accuracy evaluation.

`python cookbook/20_evals/02_accuracy/db_logging.py`

**Result:** Two runs read their own scores from SQLite using the evaluation ID. A later failure printed no previous score.

---

## 2026-12-24 · Offline checks

Used the demo environment with a temporary working directory, network access blocked and provider keys unset. Paid paths used simulated model responses. Database writes stayed in temporary SQLite files.

### [compare_decimals.py](compare_decimals.py)

**PASS** The fixture used subtraction and returned a grade of nine.

### [check_answer.py](check_answer.py)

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

### check_answer.py

**Status:** PENDING

**Description:** Runs sync and async calculator accuracy evaluations.

---

### compare_decimals.py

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

### check_answer.py

**Status:** PASS (local, 2026-12-25)

**Description:** Replay the calculator grading example with controlled answers and evaluations.

**Result:** The normal and low grades were reported. An unavailable judge or incomplete trial set did not produce a misleading average. Verified with the development and demo interpreters with external connections blocked.

---
