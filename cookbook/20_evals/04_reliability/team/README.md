# Check a team’s tool calls

A team can delegate a request even when its member skips the lookup. Inspect the summary for both `delegate_task_to_member` and the member’s tool.

Use the [demo environment](../../README.md#try-it-offline) from the repository root. Both examples make paid model requests and need `OPENAI_API_KEY`. The member tools read local sample data.

```bash
.venvs/demo/bin/python cookbook/20_evals/04_reliability/team/ai_news.py
.venvs/demo/bin/python cookbook/20_evals/04_reliability/team/stock_quote.py
```

- [News search](ai_news.py) checks whether the leader delegated and the member ran `search_news`. Compare the answer with the two headlines containing AI.
- [Stock quote](stock_quote.py) also checks the ticker passed to `get_stock_price`. The prices are fictional. Change only the expected ticker to `ACME` and look for a failed argument check when the member looks up `NOVA`.
