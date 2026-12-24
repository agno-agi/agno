# IBM watsonx.ai

Choose a [model available in your region](https://dataplatform.cloud.ibm.com/docs/content/wsj/analyze-data/fm-models.html?context=wx). Set `IBM_WATSONX_API_KEY` and `IBM_WATSONX_PROJECT_ID`. The adapter uses the Frankfurt endpoint by default. Set `IBM_WATSONX_URL` for another region.

Run one script from the repository root in an activated environment. Hosted model and embedding requests can incur charges. The examples start with `mistralai/mistral-small-3-1-24b-instruct-2503`. Verify access to the features used in your example.

```bash
uv pip install agno ibm-watsonx-ai six
python cookbook/90_models/ibm/watsonx/basic.py --stream
```

Expect a two-sentence mystery. Use `--model` with another text model ID to compare replies. Remove `--stream` to wait for the full response or add `--async` to use the async client.

## Search the web

Search queries go to external providers. Check each source and date in the rail news summary. Try changing the country. Use `--stream` and `--async` separately or together.

```bash
uv pip install ddgs
python cookbook/90_models/ibm/watsonx/tool_use.py --async --stream
```

## More examples

| Script | What to look for |
| --- | --- |
| [structured_output.py](structured_output.py) | Agno validates a movie pitch locally. Find the setting in the printed JSON. |
| [db.py](db.py) | Install `sqlalchemy`. Change the workshop room and check the follow-up. The temporary SQLite database is removed on exit. |
| [knowledge.py](knowledge.py) | Install `lancedb openai` and set `OPENAI_API_KEY`. OpenAI embeds a recipe and the question. Check the cooking time retrieved from the temporary LanceDB index. |
| [image_agent_bytes.py](image_agent_bytes.py) | Check vision access and review the [sample receipt](../../../11_knowledge/testing_resources/restaurant_invoice.jpeg) before sending its bytes to IBM. Compare the extracted line items and total. |
