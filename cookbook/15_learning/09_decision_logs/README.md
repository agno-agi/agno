# Decision logs

Inspect the recommendation, alternatives and reasoning. The second script records a fixed team decision so the follow-up refers to the same event. The second example searches for an earlier decision before attaching the outcome.

From the repository root, follow the [setup guide](../README.md#setup) and set `OPENAI_API_KEY`. Pick a script to run.

### [log_decision.py](log_decision.py)

Ask the agent to log a recommendation and compare the alternatives.

```bash
.venvs/demo/bin/python cookbook/15_learning/09_decision_logs/log_decision.py
```

### [record_outcomes.py](record_outcomes.py)

Record an engineering decision and attach its outcome in a second session. Look for `log_decision` on the first turn and `search_decisions` followed by `record_outcome` on the second. Each command uses a new agent ID so earlier decisions stay separate.

```bash
.venvs/demo/bin/python cookbook/15_learning/09_decision_logs/record_outcomes.py
```
