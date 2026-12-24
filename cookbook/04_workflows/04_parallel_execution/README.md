# Run independent workflow steps in parallel

A `Parallel` block starts independent steps together. Put a step that needs all their results after the block. The order in which the searches finish can vary.

## Run without a model

Use the [demo environment](../../../scripts/demo_setup.sh) from the repository root. These examples use local sample data.

```bash
.venvs/demo/bin/python cookbook/04_workflows/04_parallel_execution/parallel_delivery.py
.venvs/demo/bin/python cookbook/04_workflows/04_parallel_execution/plan_dispatch.py
```

[parallel_delivery.py](parallel_delivery.py)

The two carriers calculate prices independently. The next step reads both prices with `get_step_content("Quotes")` and chooses the cheaper offer. Local wins for 2 kg and Express for 6 kg.

[plan_dispatch.py](plan_dispatch.py)

A loop packs four items at a time while a separate condition checks the label. The router reads the final loop output before choosing pickup or a courier. Compare orders of three, six and ten items. An order of thirteen exceeds the three-box limit and stops before routing.

## Research two sources

From the repository root, use an activated Python environment and set `OPENAI_API_KEY`. These examples make paid model requests and can send searches to external services. Use sample topics.

```bash
uv pip install -U agno fastapi openai ddgs
python cookbook/04_workflows/04_parallel_execution/parallel_basic.py
```

[Research and review an article](parallel_basic.py) uses separate agents for Hacker News and DDGS web search. The writer receives both results, then a reviewer edits the draft. A top Hacker News story may not match the topic. Check whether the article distinguishes announcements from community discussion.

## Skip the entire search

[Choose whether to research](parallel_with_condition.py) also needs `EXA_API_KEY`. Exa requests may incur additional charges.

```bash
uv pip install -U agno fastapi openai ddgs exa-py
python cookbook/04_workflows/04_parallel_execution/parallel_with_condition.py
```

The `Research:` prefix starts both searches. After they finish, Exa looks for supporting evidence. A second condition selects technical analysis for topics containing the word `AI`. Both conditions use `else_steps` to carry the notes forward when a step is skipped.

Try these alternatives in the final call.

| Input | Expected route |
| --- | --- |
| `Research: rail transport` | Both searches and Exa, then writing without AI analysis |
| `Our team tried AI review on two changes.` | Analysis and writing from the supplied notes without search |
| `The train departs at noon.` | Writing from the supplied notes alone |

To select each source separately, put [conditions inside a parallel block](../02_conditional_execution/condition_with_parallel.py).
