# Azure OpenAI

Install `openai` and set `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_ENDPOINT`. For the two-stage examples, deploy GPT-5.2 for reasoning and GPT-4.1 for the answer in the same resource. Change each `azure_deployment` to its actual name and keep the model IDs. The stock example needs only GPT-5.2. Set `AZURE_OPENAI_DEPLOYMENT` for it and install `yfinance` for Yahoo Finance requests. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/models/azure_openai/basic_reasoning_stream.py
```

Check the answer against 925 and inspect the reported character count. Change one factor. GPT-4.1 can write the final answer but Agno does not recognize it as a native reasoning model.

## Examples

- [basic_reasoning_stream.py](basic_reasoning_stream.py) — Stream async events from GPT-4.1 on Azure and check for reasoning content.
- [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) — Give GPT-4.1 a separate reasoning pass on Azure.
- [reasoning_with_tools.py](reasoning_with_tools.py) — Give an Azure GPT-5.2 deployment access to stock data.
