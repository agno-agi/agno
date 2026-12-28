# A separate reasoning model

Install `openai` and set both `DEEPSEEK_API_KEY` and `OPENAI_API_KEY`. DeepSeek V4 Flash receives the problem first and GPT-6.1 Terra writes the answer. Both calls can incur charges. The finance example also needs `yfinance` and queries Yahoo Finance.

From the repository root, use the [demo environment](../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/03_agents/strawberry.py
```

The first response comes directly from OpenAI. The second adds DeepSeek before the final answer. Compare both with the count printed by Python. Change `word` to `raspberry` and repeat.

## Examples

- [analyse_treaty_of_versailles.py](analyse_treaty_of_versailles.py) — Weigh competing explanations for the Treaty of Versailles.
- [fibonacci.py](fibonacci.py) — Plan and check a Fibonacci generator.
- [finance_agent.py](finance_agent.py) — Compare two stocks with a separate reasoning model and Yahoo Finance.
- [is_9_11_bigger_than_9_9.py](is_9_11_bigger_than_9_9.py) — Check a decimal comparison using a separate DeepSeek reasoning pass.
- [life_in_500000_years.py](life_in_500000_years.py) — Build a short story around a change to life on Earth.
- [logical_puzzle.py](logical_puzzle.py) — Find a safe river crossing and check each bank after every trip.
- [mathematical_proof.py](mathematical_proof.py) — Prove the sum of the first n odd numbers by induction.
- [python_101_curriculum.py](python_101_curriculum.py) — Fit a Python curriculum around a small final project.
- [scientific_research.py](scientific_research.py) — Assess what a study can conclude from a single group.
- [ship_of_theseus.py](ship_of_theseus.py) — Compare two competing definitions of identity.
- [strawberry.py](strawberry.py) — Compare two async responses against a known letter count.
- [trolley_problem.py](trolley_problem.py) — Contrast two ethical frameworks for the trolley problem.
