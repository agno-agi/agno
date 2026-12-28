# OpenAI

Install `openai` and set `OPENAI_API_KEY` with access to the model in your chosen example. The bridge puzzle uses GPT-6 Astra. The stock comparisons also use `ddgs` for external web searches. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/openai/gpt_6.py
```

Check that the flashlight returns after every outbound trip except the last. The shortest schedule takes 17 minutes. Change the slowest crossing time and compare. A reasoning summary depends on the model and account.

## Compare effort with GPT-5 mini

[Start with a business comparison](gpt_5_mini.py). This call has no live market data. Check which company filings the answer suggests reading.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/openai/gpt_5_mini.py
```

[Ask for five Hacker News stories](gpt_5_mini_with_tools.py). The tool sends requests to Hacker News, then shares the returned stories with OpenAI. Add `--high-effort` to request more reasoning. Check the links and topics. Top stories can change between runs.

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/openai/gpt_5_mini_with_tools.py --high-effort
```

## Examples

- [gpt_5_6_sol.py](gpt_5_6_sol.py) — Ask GPT-5.6 Sol to analyze a trolley problem.
- [gpt_5_6_sol_with_tools.py](gpt_5_6_sol_with_tools.py) — Use web search with GPT-5.6 Sol.
- [gpt_6.py](gpt_6.py) — Stream a GPT-6 Astra solution to the bridge puzzle.
- [reasoning_effort.py](reasoning_effort.py) — Request high reasoning effort for a web comparison.
- [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) — Ask GPT-4.1 to compare ethical arguments after a GPT-6.1 reasoning pass.
- [reasoning_stream.py](reasoning_stream.py) — Stream events from GPT-5.6 Sol and check for reasoning content.
- [reasoning_summary.py](reasoning_summary.py) — Request a reasoning summary alongside a web comparison.
