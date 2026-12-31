# Y-API test log

## 2026-12-28 · Offline provider checks

**PASS** — Ran both scripts in the development and demo environments with synthetic credentials and intercepted SDK requests. Each passed in sync and async modes, with and without streaming. No live model or search requests.

- [basic.py](basic.py) sent one prompt to the Y-API endpoint with `deepseek/deepseek-v4-flash` and printed the scripted reply.
- [tool_use.py](tool_use.py) called web search once and included the fixture result in the second model request.

## Offline checks on 25 December 2026

Imported each example below without credentials from an empty directory. Checked the provider requests and replies using intercepted SDK traffic in both development and demo environments. Network access was blocked. Live availability, billing and model output quality remain unverified.

| Example | Status | Model | Observation |
| --- | --- | --- | --- |
| [basic.py](basic.py) | PASS | `deepseek/deepseek-v4-flash` | Verified the endpoint and a single prompt for each sync, async and streaming combination. |
| [tool_use.py](tool_use.py) | PASS | `deepseek/deepseek-v4-flash` | The web search function was declared in all four modes. No external search ran. |
