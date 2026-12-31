# CometAPI

Install `agno openai` and set `COMETAPI_KEY`. Check the model IDs against your account. Model calls can incur charges. Run each example from the repository root.

## Ask a question

[Basic example](basic.py) asks for a two-sentence explanation of a qubit. Run it once for a complete answer. Add `--stream` to watch the response arrive, `--async` to use the async client, or both.

```bash
python cookbook/90_models/cometapi/basic.py
```

## Search the web

Install `ddgs` for [web search](tool_use.py). This sends the query to an external search service. Check that the link goes to the official Python tutorial. The same two flags work here.

```bash
python cookbook/90_models/cometapi/tool_use.py --async --stream
```

## Get structured output

The [movie script](structured_output.py) example requests JSON and validates it against a Pydantic schema. Look for a mystery set in New York.

```bash
python cookbook/90_models/cometapi/structured_output.py
```

## Look up model IDs

[Print the catalog](list_models.py) returned by the adapter. If it reports an empty list, check the key, connection and response format before assuming there are no models.

```bash
python cookbook/90_models/cometapi/list_models.py
```

## Compare two models

Choose two different [model IDs](https://www.cometapi.com/pricing/) available to your account. [Compare their answers](multi_model.py) to the same question about the sky. Which explanation is easier for a child to understand?

```bash
python cookbook/90_models/cometapi/multi_model.py gpt-5-mini gpt-5.2
```

## Set a retry limit

[Ask for a workshop title](retry.py) with a model ID. The script disables SDK retries. Use `--no-retries` to disable Agno's retries.

```bash
python cookbook/90_models/cometapi/retry.py gpt-5-mini
```

## Read a receipt

Both examples send a sample receipt to a vision model. [Read the line items](image_agent.py) or [ask a follow-up](image_agent_with_memory.py) about the most expensive item. Install `sqlalchemy` for the second script. The temporary chat database closes and is removed when it finishes.

```bash
python cookbook/90_models/cometapi/image_agent.py
python cookbook/90_models/cometapi/image_agent_with_memory.py
```
