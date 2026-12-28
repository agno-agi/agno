# Evaluations

Can a customer find the return window and the policy link in an answer?
Start with two replies, then use the same checks to compare agents.

## Try it offline

With `agno` installed, run the [quickstart](00_quickstart/) from the repository root.
The first reply omits the link. The second passes both checks.

```bash
python cookbook/20_evals/00_quickstart/score_answer.py
```

For these next examples use the [demo environment](../../scripts/demo_setup.sh).
Check a tool result against its JSON replay, measure retrieval, then list
the return policy cases. All three commands work without an API key.

```bash
.venvs/demo/bin/python cookbook/20_evals/01_scorers/tool_results.py
.venvs/demo/bin/python cookbook/20_evals/05_knowledge/search.py
.venvs/demo/bin/python cookbook/20_evals/06_suites/compare_agents.py --list
```

## Pick a question

| Question | Examples |
| --- | --- |
| Can I validate a structured result after reloading it? | [Scorers](01_scorers/) |
| Does an answer match a reference? | [Accuracy](02_accuracy/) |
| How does an answer score against a rubric? | [Agent as judge](03_agent_as_judge/) |
| Did the agent use the expected tools and arguments? | [Reliability](04_reliability/) |
| Did search surface the evidence behind an answer? | [Knowledge](05_knowledge/) |
| What changed across multiple cases? | [Suites](06_suites/) |
| How much time and memory does a call use? | [Performance](07_performance/) |
| What does agent construction cost across frameworks? | [Framework comparisons](07_performance/comparison/) |

## Before a live run

Model examples use `OPENAI_API_KEY` and can incur charges for answering, grading, delegation, embeddings and memory extraction. A supplied answer can still require a paid judge. Use sample data. Check how many grades were returned before relying on averages or pass rates.

SQLite examples keep results under `tmp/evals/`. A rerun adds records. The knowledge index examples require existing data and additional configuration. Review those prerequisites before connecting to a database.

See the [verification notes](TEST_LOG.md) for offline coverage and limits.
