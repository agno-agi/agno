# Evaluations

Start by checking one answer or tool call. Use a suite to run several cases together and compare changes to your agent.

## Try it offline

From the repository root, use the [demo environment](../../scripts/demo_setup.sh). These commands need no API key. The first measures retrieval, the second compares live and recorded tool results with a scripted model, and the third lists a suite without running the cases.

```bash
.venvs/demo/bin/python cookbook/20_evals/knowledge/search.py
.venvs/demo/bin/python cookbook/20_evals/scorers/01_tool_results.py
.venvs/demo/bin/python cookbook/20_evals/suite/suite_basic.py --list
```

Try changing the list of expected product IDs in `search.py`. Compare hit rate with recall for the lighting query.

## Pick a question

| Question | Examples |
| --- | --- |
| Does an answer match a reference? | [Accuracy](accuracy/) |
| How does an answer score against a rubric? | [Agent as judge](agent_as_judge/) |
| Did the agent use the expected tools and arguments? | [Reliability](reliability/) |
| Can I validate a structured result after reloading it? | [Scorers](scorers/) |
| Did search surface the evidence behind an answer? | [Knowledge](knowledge/) |
| What changed across multiple cases? | [Suites](suite/) |
| How much time and memory does a call use? | [Performance](performance/) |
| What does agent construction cost across frameworks? | [Framework comparisons](performance/comparison/) |

## Before a live run

Model examples use `OPENAI_API_KEY` and can incur charges for answering, grading, delegation, embeddings and memory extraction. A supplied answer can still require a paid judge. Use sample data. Check how many grades were returned before relying on averages or pass rates.

SQLite examples keep results under `tmp/evals/`. A rerun adds records. The knowledge index examples require existing data and additional configuration. Review those prerequisites before connecting to a database.

See the [verification notes](TEST_LOG.md) for offline coverage and limits.
