# Memory optimization checks

## 2026-12-24

Use `.venvs/demo/bin/python cookbook/14_memory/optimize_memories/<file>`. The demo interpreter ran with local tokenizer data, temporary databases and blocked network connections.

| File | Offline status | Observed result |
| --- | --- | --- |
| `01_memory_summarize_strategy.py` | PASS with fixture | The strategy read four facts, accepted a synthetic summary and printed both token counts. Summary quality remains unverified |
| `02_custom_memory_strategy.py` | PASS twice | Sync and async returned the same two recent facts. The preview used 11 tokens versus 15 and left three originals in the database |

No live model requests were made.
