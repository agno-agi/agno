# Cerebras with the OpenAI client

The OpenAI client sends requests to `https://api.cerebras.ai/v1` using your Cerebras key. Install both SDKs because Agno imports the [native Cerebras client](../cerebras/README.md) when loading the package.

Set `CEREBRAS_API_KEY` for an account with access to `gpt-oss-120b`. Check the [Cerebras catalog](https://inference-docs.cerebras.ai/models/overview) for availability. Requests can incur charges. Run from the Agno repository root with your Python environment active.

## Read a short response

```sh
uv pip install -U agno cerebras-cloud-sdk openai
python cookbook/90_models/cerebras_openai/basic.py --stream
```

[Basic](basic.py) asks for a two-sentence mystery. Change the setting and try again. Omit `--stream` to wait for the complete answer. Add `--async` to either mode for the asynchronous client.

## Search the web

The public search service receives the query. Sending the results back to the model can incur additional charges.

```sh
uv pip install ddgs
python cookbook/90_models/cerebras_openai/tool_use.py --async --stream
```

[Tool use](tool_use.py) looks for an event in France. Check the date against the organizer's website. It accepts the same flags as the basic example. For a second task, run [oss_gpt.py](oss_gpt.py) to find two recent headlines. Compare their dates and links.

## Add context

[History](db.py) stores two turns in a temporary SQLite database. The second answer should recall the Cedar room at 10 am. Change the meeting details and rerun. Each run starts fresh.

```sh
uv pip install sqlalchemy
python cookbook/90_models/cerebras_openai/db.py
```

[Recipe search](knowledge.py) builds a temporary LanceDB index. Set `OPENAI_API_KEY` for the embedder. OpenAI receives the recipe and question and can charge for embeddings. Cerebras receives the question and retrieved text. Check for 11 minutes and lime zest after the heat is off.

```sh
uv pip install openai lancedb
python cookbook/90_models/cerebras_openai/knowledge.py
```

## Validate a result

[Structured output](structured_output.py) asks for a movie pitch with JSON Schema and checks the result with Pydantic. Inspect the characters and storyline.

```sh
python cookbook/90_models/cerebras_openai/structured_output.py
```
