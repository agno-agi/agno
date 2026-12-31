# Cerebras with the native SDK

Use the Cerebras SDK to send requests directly to Cerebras. Compare the [OpenAI-compatible examples](../cerebras_openai/README.md) to see the same tasks through another client.

Set `CEREBRAS_API_KEY` for an account with access to `gpt-oss-120b`. Check the [Cerebras catalog](https://inference-docs.cerebras.ai/models/overview) for availability. Requests can incur charges. Run from the Agno repository root with your Python environment active.

## Read a short response

```sh
uv pip install -U agno cerebras-cloud-sdk
python cookbook/90_models/cerebras/basic.py --stream
```

[Basic](basic.py) asks for a two-sentence mystery. Change the setting and try again. Omit `--stream` to wait for the complete answer. Add `--async` to either mode for the asynchronous client.

## Search the web

The public search service receives the query. Sending the results back to the model can incur additional charges.

```sh
uv pip install ddgs
python cookbook/90_models/cerebras/tool_use.py --async --stream
```

[Tool use](tool_use.py) looks for an event in France. Check the date against the organizer's website. It accepts the same flags as the basic example. For a second task, run [oss_gpt.py](oss_gpt.py) to find two recent headlines. Compare their dates and links.

## Add context

[History](db.py) stores two turns in a temporary SQLite database. The second answer should recall the Cedar room at 10 am. Change the meeting details and rerun. Each run starts fresh.

```sh
uv pip install sqlalchemy
python cookbook/90_models/cerebras/db.py
```

[Recipe search](knowledge.py) builds a temporary LanceDB index. Set `OPENAI_API_KEY` for the embedder. OpenAI receives the recipe and question and can charge for embeddings. Cerebras receives the question and retrieved text. Check for 11 minutes and lime zest after the heat is off.

```sh
uv pip install openai lancedb
python cookbook/90_models/cerebras/knowledge.py
```

## Validate a result

[Structured output](structured_output.py) compares two paid requests. The first sends a strict schema. The second sets `strict_output=False` to use the schema as a guide. Pydantic checks both responses. Inspect the characters and storyline.

```sh
python cookbook/90_models/cerebras/structured_output.py
```

[Retry](retry.py) takes a model ID, for example `python cookbook/90_models/cerebras/retry.py gpt-oss-120b`. Native SDK exceptions can bypass Agno's retry handler. This example sets `max_retries=3` on the Cerebras client, allowing up to three extra attempts after a transient error. Add `--no-retries` to limit the client to one attempt.
