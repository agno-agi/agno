# Reasoning guides

Run one example at a time from the repository root in an activated virtual environment. The examples send sample prompts to the selected providers and can incur charges. A separate reasoning stage makes additional calls. Check model and deployment access before running.

## Compare a single model and a separate reviewer

Install `agno` and `openai`, then set `OPENAI_API_KEY`.

```bash
python cookbook/99_docs/reasoning/native_reasoning.py
python cookbook/99_docs/reasoning/native_reasoning.py --stream
python cookbook/99_docs/reasoning/separate_reasoner.py
python cookbook/99_docs/reasoning/separate_reasoner.py --custom
```

The first script asks one model to compare two choices. A provider summary may be absent. In the second, GPT-6.1 Terra reviews the proof and GPT-4.1 explains it. The custom reviewer also checks the first three integers. Verify the formula for four terms.

## Compare DeepSeek and Claude

Install `agno openai` and set `DEEPSEEK_API_KEY` for the decimal comparison. For `--claude`, install `anthropic` and set `ANTHROPIC_API_KEY` as well. This sends the question and first-stage context to Claude.

```bash
python cookbook/99_docs/reasoning/deepseek_thinking.py
python cookbook/99_docs/reasoning/deepseek_thinking.py --claude
```

Compare the explanations after writing 9.9 as 9.90. The two scripts below need only Agno, the Anthropic client and its key.

```bash
python cookbook/99_docs/reasoning/claude_events.py
python cookbook/99_docs/reasoning/claude_events.py --events
```

Check the arithmetic against 925. The event counter measures the text Claude exposes during the first stage. It can be zero.

## Use an Azure deployment

Install `agno openai` and set `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`. Run the dilemma with an o1 deployment. For the market example, switch to an o3 deployment and install `yfinance`. Both use non-streaming output and need a resource with access to the named model.

```bash
python cookbook/99_docs/reasoning/azure_dilemma.py
python cookbook/99_docs/reasoning/azure_market_data.py
```

Check both branches of the diagram. For the market comparison, verify dates and sources. Yahoo Finance quotes can be delayed.

## Delegate a market comparison

Set `OPENAI_API_KEY` and install `agno openai ddgs yfinance`. The agents can query public search providers and Yahoo Finance. Run the script to see the leader's tool calls and compare how it used the two sources.

```bash
python cookbook/99_docs/reasoning/research_team.py
```

Check that the trading dates match. Change the companies in the analyst's role and in the question. For the same task with a Claude leader, see [the finance team](../../16_reasoning/04_teams/README.md).
