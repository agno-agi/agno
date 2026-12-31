# Neosantara

Install `agno openai` and set `NEOSANTARA_API_KEY`. Check the model IDs against your account. Model calls can incur charges. Run each example from the repository root.

## Ask a question

[Basic example](basic.py) asks for a two-sentence ghost story set in a library. Run it once for a complete answer. Add `--stream` to watch the response arrive, `--async` to use the async client, or both.

```bash
python cookbook/90_models/neosantara/basic.py
```

## Search the web

Install `ddgs` for [web search](tool_use.py). This sends the query to an external search service. Check that the link goes to the official Python tutorial. The same two flags work here.

```bash
python cookbook/90_models/neosantara/tool_use.py --async --stream
```

## Get structured output

The [movie script](structured_output.py) example requests JSON and validates it against a Pydantic schema. Look for a mystery set in New York.

```bash
python cookbook/90_models/neosantara/structured_output.py
```
