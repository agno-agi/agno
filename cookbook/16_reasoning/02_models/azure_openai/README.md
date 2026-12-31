# Azure OpenAI

Install `openai` and set `AZURE_OPENAI_API_KEY` and `AZURE_OPENAI_ENDPOINT`. For the two-stage examples, deploy GPT-5.2 for reasoning and GPT-4.1 for the answer in the same resource. The [two-stage dilemma](reasoning_model_gpt_4_1.py) reads `AZURE_REASONING_DEPLOYMENT` and `AZURE_RESPONSE_DEPLOYMENT`, defaulting to the model IDs. The async example uses the model IDs as deployment names in the script. The stock example needs only GPT-5.2. Set `AZURE_OPENAI_DEPLOYMENT` for it and install `yfinance` for Yahoo Finance requests. Model calls can incur charges.

From the repository root, use the [demo environment](../../README.md).

```bash
.venvs/demo/bin/python cookbook/16_reasoning/02_models/azure_openai/basic_reasoning_stream.py
```

Check the answer against 925 and inspect the reported character count. Change one factor. GPT-4.1 can write the final answer but Agno does not recognize it as a native reasoning model.

## Use Foundry with the Responses API

The [proof comparison](foundry_responses.py) needs a GPT-5.2 deployment with medium reasoning effort and summaries enabled. Use the resource's OpenAI v1 base URL and set `AZURE_API_KEY` in your environment. This script sends the deployment name as the model. It uses separate settings from the Azure Chat Completions examples above.

```bash
export AZURE_OPENAI_BASE_URL="https://YOUR-RESOURCE.openai.azure.com/openai/v1/"
export AZURE_MODEL_DEPLOYMENT="your-gpt-5-2-deployment"
.venvs/demo/bin/python cookbook/16_reasoning/02_models/azure_openai/foundry_responses.py
```

The first five odd numbers add up to 25. Try a different number and compare the two proofs. A provider summary may be absent.

## Examples

- [basic_reasoning_stream.py](basic_reasoning_stream.py) — Stream async events from GPT-4.1 on Azure and check for reasoning content.
- [reasoning_model_gpt_4_1.py](reasoning_model_gpt_4_1.py) — Give GPT-4.1 a separate reasoning pass on Azure.
- [reasoning_with_tools.py](reasoning_with_tools.py) — Give an Azure GPT-5.2 deployment access to stock data.
