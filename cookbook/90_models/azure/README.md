# Azure

Choose the guide that matches your deployment. Each example runs from the repository root in an active Python environment. Calls to deployed models can incur charges.

- [Azure OpenAI](openai/) uses a Chat Completions deployment.
- [Azure AI Foundry](ai_foundry/) covers the OpenAI-compatible endpoint for Cohere and Mistral, plus older deployments using the Azure AI Inference SDK.
- [Claude on Azure Foundry](claude/) uses the Anthropic SDK and a separate Foundry key.

## Stream a story with Azure OpenAI

Set `AZURE_OPENAI_ENDPOINT` to the resource URL, `AZURE_OPENAI_API_KEY` to its key and `AZURE_OPENAI_DEPLOYMENT` to the name you assigned to the deployment.

```bash
uv pip install agno openai
python cookbook/90_models/azure/openai/basic.py --stream
```

Look for a two-sentence mystery set in a greenhouse. Remove `--stream` to wait for the full story or add `--async` to try the asynchronous client.

For an existing [classic Foundry deployment](ai_foundry/README.md#existing-classic-deployments), pass its deployment name to [retry.py](retry.py) to compare the [retry settings](../README.md#compare-retry-settings). This example uses the classic Azure AI Inference SDK.
