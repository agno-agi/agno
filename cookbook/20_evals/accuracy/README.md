# Accuracy

Compare an answer to a known reference. For a single paid judge request, start with `accuracy_with_given_answer.py`. Change the supplied answer and compare the score and reason. In the basic example, check how many grades came back before comparing averages.

Use the [demo environment](../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. SQLite examples keep their records under `tmp/evals/`.

```bash
.venvs/demo/bin/python cookbook/20_evals/accuracy/accuracy_with_given_answer.py
```

Next, run the same question through an agent or look up a saved evaluation.

```bash
.venvs/demo/bin/python cookbook/20_evals/accuracy/accuracy_basic.py
.venvs/demo/bin/python cookbook/20_evals/accuracy/db_logging.py
```

The first command generates and grades four answers. It prints the average
only if all three async trials returned a grade. The second command saves one
evaluation in `tmp/evals/accuracy.db` and reads it by ID. Run it twice to see
two distinct IDs. A low score is still a valid result. A missing grade stops
these examples.

### Check the answer before using a score

Check the agent or team's run status and actual answer alongside the grade.
`AccuracyEval.run()` and `arun()` can pass a failed run's error message to the
judge when the message contains text. A complete set of grades alone cannot
establish that generation succeeded. If generation failed, discard that score
and address the error before retrying.

To control what reaches the judge, run the agent first. Call
`response.raise_for_status()`, inspect `response.content` and then pass the
reviewed answer to `run_with_output()` as in
[the supplied answer example](accuracy_with_given_answer.py).

## Examples

- [accuracy_9_11_bigger_or_9_99.py](accuracy_9_11_bigger_or_9_99.py) · Score a decimal comparison and allow the answer to include an explanation.
- [accuracy_basic.py](accuracy_basic.py) · Compare one synchronous grade with the average from three asynchronous trials.
- [accuracy_eval_metrics.py](accuracy_eval_metrics.py) · Compare the token counts for answering and grading one question.
- [accuracy_team.py](accuracy_team.py) · Grade the fallback response when a team receives an unsupported language.
- [accuracy_with_given_answer.py](accuracy_with_given_answer.py) · Grade a supplied answer without asking a second agent to generate one.
- [accuracy_with_tools.py](accuracy_with_tools.py) · Compare a calculator-assisted answer with the expected factorial.
- [db_logging.py](db_logging.py) · Save an accuracy score to SQLite and look up the saved evaluation.
- [evaluator_agent.py](evaluator_agent.py) · Use a custom evaluator that grades the steps as well as the final answer.
