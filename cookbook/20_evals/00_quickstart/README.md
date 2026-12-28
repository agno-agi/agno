# Check a return policy answer

A customer wants to return a lamp. Every reply should include the return
window and a link to the policy. Check both requirements with
[score_answer.py](score_answer.py). With `agno` installed, run this from
the repository root. No model, database or API key is needed.

```bash
python cookbook/20_evals/00_quickstart/score_answer.py
```

The first answer prints `FAIL: missing /returns`. The second includes both
phrases and prints `PASS`. Change `30 days` to `two weeks` in the second
answer and run it again.

`OutputScorer` checks the literal text. A reply can include both phrases
and still give bad advice. Use a [judge](../03_agent_as_judge/) to evaluate
the explanation, or [compare two agents](../06_suites/compare_agents.py)
against the same two requirements.
