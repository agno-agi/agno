# TEST_LOG

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [basic.py](basic.py) | PASS | `deepseek/deepseek-v4-flash` | Verified the endpoint and a single prompt for each sync, async and streaming combination. |
| [tool_use.py](tool_use.py) | PASS | `deepseek/deepseek-v4-flash` | The web search function was declared in all four modes. No external search ran. |

---

No cookbook tests have been recorded for this directory yet.
