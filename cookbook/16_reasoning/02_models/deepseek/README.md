# DeepSeek

Install `openai` and set `DEEPSEEK_API_KEY` and `OPENAI_API_KEY`. The problem goes to DeepSeek V4 Flash and its response can reach OpenAI with the original prompt. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/deepseek/plan_itinerary.py
```

Check that the proposed stops keep driving stretches below two hours. Try adding a fixed arrival time.

For the [ethics example](ethical_dilemma.py), check how changing the assumptions changes the choice. GPT-6.1 Terra writes the final answer. Look for warnings because a failed first stage can still produce a final answer.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/deepseek/ethical_dilemma.py
```

## Examples

- [ethical_dilemma.py](ethical_dilemma.py) — Weigh two options when the brakes fail.
- [plan_itinerary.py](plan_itinerary.py) — Build a road trip around driving and rest constraints.
