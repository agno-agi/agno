# Accuracy

Compare an answer to a known reference. For a single paid judge request, start with `accuracy_with_given_answer.py`. Change the supplied answer and compare the score and reason. In the basic example, check how many grades came back before comparing averages.

Use the [demo environment](../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. SQLite examples keep their records under `tmp/evals/`.

```bash
.venvs/demo/bin/python cookbook/20_evals/02_accuracy/accuracy_with_given_answer.py
```

Next, run the same question through an agent or look up a saved evaluation.

```bash
.venvs/demo/bin/python cookbook/20_evals/02_accuracy/check_answer.py
.venvs/demo/bin/python cookbook/20_evals/02_accuracy/db_logging.py
```

The first command generates and grades four answers. It prints the average
only if all three async trials returned a grade. The second command saves one
evaluation in `tmp/evals/accuracy.db` and reads it by ID. Run it twice to see
two distinct IDs. A low score is still a valid result. A missing grade stops
these examples.

### Check the answer before using a score

The examples run the agent or team first, call `raise_for_status()` and
check for a nonempty answer. Only then do they pass the answer to
`run_with_output()` or `arun_with_output()`. This keeps provider errors out of
the judge's input and prevents a failed request from earning a score.

For a saved answer, go straight to [grading the supplied text](accuracy_with_given_answer.py).

## Inspect a saved grade in AgentOS

[serve_accuracy.py](serve_accuracy.py) checks the calculator response before
grading it. Run it once to save a result, then start the API in the same
directory. Use an activated demo environment with `agno[os]`, `sqlalchemy` and
`openai`. Keep `OPENAI_API_KEY` in the environment.

```bash
python cookbook/20_evals/02_accuracy/serve_accuracy.py
export OS_SECURITY_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python cookbook/20_evals/02_accuracy/serve_accuracy.py --serve
```

The first command prints the path of the saved evaluation. The server listens
on `127.0.0.1:7777` without running another evaluation. Use an API client with
the same private key as a bearer token to read `GET /eval-runs?agent_id=calculator`
or the printed path. Protect the key because it also permits paid agent runs.
A failed judge can leave an evaluation with no grades. Check its results before
using the score.

The default database is `tmp/evals/calculator.db`. For PostgreSQL, install
`psycopg` and set `EVALS_POSTGRES_URL` to a dedicated demo database for both
commands. Agno can create tables and store inputs, answers and grades.

## Examples

- [compare_decimals.py](compare_decimals.py) · Score a decimal comparison and allow the answer to include an explanation.
- [check_answer.py](check_answer.py) · Compare one synchronous grade with the average from three asynchronous trials.
- [accuracy_eval_metrics.py](accuracy_eval_metrics.py) · Compare the token counts for answering and grading one question.
- [accuracy_team.py](accuracy_team.py) · Grade the fallback response when a team receives an unsupported language.
- [accuracy_with_given_answer.py](accuracy_with_given_answer.py) · Grade a supplied answer without asking a second agent to generate one.
- [accuracy_with_tools.py](accuracy_with_tools.py) · Compare a calculator-assisted answer with the expected factorial.
- [db_logging.py](db_logging.py) · Save an accuracy score to SQLite and look up the saved evaluation.
- [evaluator_agent.py](evaluator_agent.py) · Use a custom evaluator that grades the steps as well as the final answer.
