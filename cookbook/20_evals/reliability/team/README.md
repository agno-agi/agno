# Check a team’s tool calls

The leader delegates the request to the news agent. Look for both the delegation and the member’s news search. Try a different topic and compare the tools listed. This example sends search queries to external news services.

Use the [demo environment](../../README.md#try-it-offline) from the repository root. Set `OPENAI_API_KEY` for paid calls. SQLite examples keep their records under `tmp/evals/`.

```bash
.venvs/demo/bin/python cookbook/20_evals/reliability/team/ai_news.py
```
