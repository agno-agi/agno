# Agent guide test log

## 25 December 2026 · Agent guide checks

The development and demo interpreters imported the listed scripts without credentials, stdout or working-directory changes. Tests ran in temporary directories with network access blocked and simulated provider replies. Live model behavior and external data remain unverified.

| Script | Status | Offline result |
| --- | --- | --- |
| [hacker_news.py](hacker_news.py) | PASS (offline) | Streamed a Claude reply after the toolkit fetched three fixture stories. The debug flag exposed the tool call in the local log. |
| [news_events.py](news_events.py) | PASS (offline) | Checked the completed reply and run ID, then streamed the tool name and answer. A rejected model request raised an error. |
| [news_cli.py](news_cli.py) | PASS (offline) | Fed two prompts and an exit command to the actual CLI. The follow-up included the earlier answer and the temporary history file was removed. |
| [tools_by_role.py](tools_by_role.py) | PASS (offline) | Verified that only the price tool was offered first and only the news tool was offered next. Both tool results reached the model. |
| [stock_quote.py](stock_quote.py) | PASS (offline) | Checked the typed ticker and price, a missing quote and a mismatched model price. The script rejected the mismatch. |
| [review.py](review.py) | PASS (offline) | Compared plain text with a validated product summary. The structured request included the product ID. Invalid output failed visibly. |
| [per_run_schema.py](per_run_schema.py) | PASS (offline) | One agent sent two different schemas and printed a sentiment label and two cities. Invalid output failed visibly. |
