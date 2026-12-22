# Eval Suite Cookbooks

Start with [suite_basic.py](suite_basic.py). Give each `Case` a question and
the criteria for a good answer. Set the agent once on the `EvalSuite`.

```python
from agno.eval import Case, EvalSuite, run_cases

cases = [
    Case("overview", "What is Agno?", criteria="Explain what developers can build with Agno."),
    Case("first-agent", "How do I build an agent?", criteria="Give a working Python example."),
]
suite = EvalSuite(id="docs", agent=docs_agent, cases=cases)
result = run_cases(suite)
```

Reuse `cases` with another agent or team to compare results. You can also
put `criteria` or `scorers` on the suite to check every answer. Suite scorers
run before case scorers. Set `inherit_scorers=False` on a case to skip the
shared scorers. To run a case on its own, give it a target and a check.

## Files

- `suite_basic.py` - Two cases (judge + reliability checks) run through the built-in `cli()`.
- `suite_team_scoring.py` - A Team run through the suite (the leader delegates to a calculator member and a writer member); reliability sees the members' tool calls, and every answer is graded by a numeric 1-10 judge.
- `suite_session.py` - Cases that pass `session_state` and `user_id` to the run, and a case that continues a session (`session_id`) whose earlier turn runs in its `setup` hook, to check a two-turn booking conversation; the last case sends an image with its turn by giving a `Message` as the input.
- `suite_agent_os.py` - An `EvalSuite` registered on AgentOS: list it with `GET /eval-suites`, run it with `POST /eval-suites/{id}/runs`, and read the pass rate back from `GET /eval-runs?eval_types=suite`.

## Usage

```bash
python cookbook/09_evals/suite/suite_basic.py                 # run all cases
python cookbook/09_evals/suite/suite_basic.py --list          # list cases without running
python cookbook/09_evals/suite/suite_basic.py --tag smoke     # run a tagged subset
python cookbook/09_evals/suite/suite_basic.py --name factorial_uses_calculator
python cookbook/09_evals/suite/suite_basic.py --json-output tmp/evals.json
python cookbook/09_evals/suite/suite_basic.py -v              # full run panels per case
python cookbook/09_evals/suite/suite_agent_os.py              # serve the suite on AgentOS
```

Pin a case's `session_id` only to share one conversation across cases. On AgentOS a pinned session belongs to the first user who writes to it, as on the run routes; leave it unset for a fresh session per run.

For programmatic use (CI workflows, embedding), call `run_cases(suite)` or `await arun_cases(suite)` instead and read `SuiteResult.to_dict()` - the runner does no console I/O.
