# Choose workflow steps with a condition

A `Condition` can inspect the request or the previous step's output. Use the sample inputs first, then change one to see which steps run.

## Run without a model

Use the [demo environment](../../../scripts/demo_setup.sh) from the repository root. These examples use local sample data.

```bash
.venvs/demo/bin/python cookbook/04_workflows/02_conditional_execution/conditional_delivery.py
```

[conditional_delivery.py](conditional_delivery.py)

The first condition adds a signature requirement for orders worth at least 100. The second selects pickup or delivery. Compare the two orders, then change the second order to `150 delivery`.

## Choose one branch

Run from the repository root in an activated Python environment. Set `OPENAI_API_KEY`. These examples make paid model requests, so use sample data.

```bash
uv pip install -U agno fastapi openai
python cookbook/04_workflows/02_conditional_execution/condition_with_else.py
```

[Route a support request](condition_with_else.py) sends a timeout report through diagnosis and troubleshooting. A shipping question takes the shorter `else_steps` path. Both end with the same follow-up question. Replace the shipping question with a bug report to change its route.

## Check an earlier result

[Check a numerical claim](condition_basic.py) searches the web with DDGS and summarizes an announcement. The condition reads `previous_step_content`. A percentage or qubit count triggers a second search. Otherwise a Python step passes the summary to the writer unchanged. This check looks for quantity patterns and can miss other factual claims.

```bash
uv pip install -U agno fastapi openai ddgs
python cookbook/04_workflows/02_conditional_execution/condition_basic.py
```

## Run independent conditions together

The next examples send research queries to external services. Set `EXA_API_KEY` as well as `OPENAI_API_KEY`. Exa searches may incur additional charges.

```bash
uv pip install -U agno fastapi openai exa-py ddgs
python cookbook/04_workflows/02_conditional_execution/condition_with_list.py
python cookbook/04_workflows/02_conditional_execution/condition_with_parallel.py
```

| Example | What to change |
| --- | --- |
| [Run a list of steps](condition_with_list.py) | Remove the `Deep dive:` prefix. The Exa search, comparison and review all disappear. The word `AI` still selects the Hacker News branch. |
| [Choose sources independently](condition_with_parallel.py) | Remove `research` to skip Exa. Keep `AI` for Hacker News and `news` for web search. The editor combines the selected sources before the writer produces a digest. |

Hacker News supplies top stories, which may have no match for a particular topic. Look for the step names to see which sources ran. To enable or skip an entire group of searches with one decision, try [a condition around parallel steps](../04_parallel_execution/parallel_with_condition.py).
