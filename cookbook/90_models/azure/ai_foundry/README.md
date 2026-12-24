# Azure AI Foundry

Run one script from the repository root with an activated Python environment. Calls to deployed models, embeddings and external search providers can incur charges.

## Foundry’s OpenAI-compatible API

For new work, start with a deployment that supports Chat Completions. Copy the deployment name and the endpoint for your resource. Set `FOUNDRY_API_KEY` in the environment.

```bash
uv pip install agno openai
export FOUNDRY_BASE_URL="https://<your-resource>.services.ai.azure.com/openai/v1"
export FOUNDRY_DEPLOYMENT="<your-cohere-deployment>"
python cookbook/90_models/azure/ai_foundry/demo_cohere.py
```

Look for the solution to the mystery in the second sentence. To try another model, set `FOUNDRY_DEPLOYMENT` to your Mistral deployment, update the key and endpoint if needed, and run `python cookbook/90_models/azure/ai_foundry/demo_mistral.py`.

### Search for current news

Choose a deployment with tool calling. The [search example](foundry_search.py) uses the OpenAI-compatible endpoint and sends queries to external search providers. Check the rail news sources and change the country.

```bash
uv pip install ddgs
python cookbook/90_models/azure/ai_foundry/foundry_search.py
```

### Read a receipt

Select a deployment that accepts images. This sends the [sample receipt](../../../11_knowledge/testing_resources/restaurant_invoice.jpeg) to Foundry. Review it before running, then compare the line items and total with the image.

```bash
export FOUNDRY_DEPLOYMENT="<your-vision-deployment>"
python cookbook/90_models/azure/ai_foundry/foundry_image.py
```

## Existing classic deployments

Microsoft [retired the Azure AI Inference SDK](https://learn.microsoft.com/en-us/azure/foundry/how-to/navigate-from-classic#sdk-mapping). Use these `AzureAIFoundry` examples only with an existing compatible endpoint. Set `AZURE_API_KEY` and get the endpoint and deployment name from the [Foundry portal](https://ai.azure.com/). If required, set `AZURE_API_VERSION` for that endpoint.

```bash
uv pip install agno azure-ai-inference aiohttp
export AZURE_ENDPOINT="https://<your-resource>.services.ai.azure.com/models"
export AZURE_FOUNDRY_DEPLOYMENT="<your-chat-deployment>"
python cookbook/90_models/azure/ai_foundry/basic.py --stream
```

Look for a two-sentence mystery. Remove `--stream` to wait for the full reply. Add `--async` to use the async client. The [search example](tool_use.py) accepts the same flags.

| Example | What to try |
| --- | --- |
| [tool_use.py](tool_use.py) | Install `ddgs` and choose a deployment with tool calling. Search queries go to external providers. Check the linked reports on rail travel. |
| [structured_output.py](structured_output.py) | Inspect a movie pitch validated locally against a Pydantic schema. |
| [db.py](db.py) | Install `sqlalchemy`. Change the workshop room and check the follow-up. The temporary SQLite database lasts for this run. |
| [knowledge.py](knowledge.py) | Install `lancedb openai`. Azure OpenAI embeds the recipe and question in a temporary LanceDB index. Check the simmer time in the answer. |
| [image_agent.py](image_agent.py) and [image_agent_bytes.py](image_agent_bytes.py) | Use a vision deployment and review the sample receipt before sending it to Azure. Compare path and byte input. |

For `knowledge.py`, set `AZURE_EMBEDDER_OPENAI_API_KEY`, `AZURE_EMBEDDER_OPENAI_ENDPOINT` and `AZURE_EMBEDDER_DEPLOYMENT` for a separate Azure OpenAI deployment of `text-embedding-3-small`.
