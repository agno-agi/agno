# xAI

Confirm access to `grok-3-mini-fast` with the `high` reasoning effort setting. Install `openai` and `yfinance` and set `XAI_API_KEY`. This example requests data from Yahoo Finance. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/xai/reasoning_effort.py
```

Check for dates and comparable figures for NVDA and TSLA. Change the reasoning effort to `low` and compare coverage.

## Examples

- [reasoning_effort.py](reasoning_effort.py) — Set high reasoning effort on Grok for a market comparison.
